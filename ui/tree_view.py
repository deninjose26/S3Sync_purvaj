from PyQt5.QtWidgets import QTreeView, QHeaderView, QPushButton, QWidget, QHBoxLayout, QSizePolicy, QMenu, QAction, QFileSystemModel, QMessageBox, QProxyStyle, QStyle, QStyleOption
from PyQt5.QtCore import QDir, Qt, QPoint, QModelIndex, QTimer, QThread, pyqtSignal
from PyQt5.QtGui import QPixmap, QPainter, QFontMetrics, QBrush, QColor, QPen, QPalette
from utils.mysql_db import (
    get_qc_counts_by_batch_prefix,
    get_vendor_id_by_user_id,
    get_qc_counts_flexible_with_bahi,
    get_qc_counts_flexible,
)
from ui.qc_status_dialog import QCStatusDialog
from core.settings_manager import SettingsManager
import subprocess
import sys
import os
import threading
from functools import lru_cache

class CustomFileModel(QFileSystemModel):
    """File system model with an extra column at the end that shows sync status."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.sync_status = {}
        # Determine how many columns the base model provides (typically 4: Name, Size, Type, Date)
        self._base_column_count = super().columnCount(QModelIndex())
        # Extra columns appended to the base ones
        self.COLUMN_UPLOAD_STATUS = self._base_column_count          # Upload Status
        self.COLUMN_QC_TEXT = self._base_column_count + 1            # QC Status (Completed/Pending)
        self.COLUMN_QC_DETAILS = self._base_column_count + 2         # QC Details button
        # Cache to store computed file counts for folders to avoid expensive recomputation
        self._folder_counts = {}

    def columnCount(self, parent=QModelIndex()):
        # Add three extra columns: Upload Status, QC Status, QC Details
        if parent is None:
            parent = QModelIndex()
        return super().columnCount(parent) + 3

    def data(self, index, role):
        base_columns = self._base_column_count

        if index.column() == self.COLUMN_UPLOAD_STATUS:
            path = os.path.normcase(os.path.normpath(self.filePath(index.sibling(index.row(), 0))))
            status = self.sync_status.get(path)
            if role == Qt.DisplayRole:
                if status is not None:
                    return status
                return ""
            elif role == Qt.ForegroundRole and status is not None:
                if status == "Synced":
                    return QBrush(QColor("green"))
                elif status == "Not Synced":
                    return QBrush(QColor("red"))

        if index.column() == self.COLUMN_QC_TEXT:
            # Textual QC status (Completed/Pending)
            path = os.path.normcase(os.path.normpath(self.filePath(index.sibling(index.row(), 0))))
            qc_stat = getattr(self, 'qc_text_status', {}).get(path)
            if role == Qt.DisplayRole:
                return qc_stat if qc_stat is not None else "-"
            elif role == Qt.TextAlignmentRole:
                return Qt.AlignCenter
            elif role == Qt.ForegroundRole and qc_stat is not None:
                if str(qc_stat).lower().startswith('qc completed'):
                    return QBrush(QColor("green"))
                if str(qc_stat).lower().startswith('qc pending'):
                    return QBrush(QColor("red"))

        # Replace the default "Size" column (section 1) with a live count of files contained in a folder.
        # For regular files we fall back to the default behaviour (size in bytes).
        if index.column() == 1:
            if role == Qt.TextAlignmentRole:
                return Qt.AlignCenter
            if role == Qt.DisplayRole:
                # Column 1 is the old "Size" column -> repurposed to "Image Count".
                try:
                    # Need to test the directory status using the *Name* column (0),
                    # otherwise `isDir` returns False for the Count column cell.
                    name_index = index.sibling(index.row(), 0)
                    if self.isDir(name_index):
                        path = os.path.normcase(os.path.normpath(self.filePath(name_index)))
                        # Use cached value if available
                        count = self._folder_counts.get(path)
                        if count is None:
                            count = self._compute_file_count(path)
                            self._folder_counts[path] = count
                        return str(count)
                    else:
                        # It's a file, so return a dash as a placeholder
                        return "—"
                except Exception as e:
                    # In case of any unexpected error fallback to default implementation
                    print(f"Error computing file count for {self.filePath(index.sibling(index.row(), 0))}: {e}")
                    pass

        # For the original columns, defer to the base implementation
        if index.column() < base_columns:
            return super().data(index, role)

        return None

    def _compute_file_count(self, folder_path: str) -> int:
        """Return total number of files (recursively) inside *folder_path*."""
        total = 0
        for _root, _dirs, files in os.walk(folder_path):
            total += len(files)
        return total

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            # Rename column 1 header from "Size" to "Image Count"
            if section == 1:
                return "Image Count"
            if section == self.COLUMN_UPLOAD_STATUS:
                return "Upload Status"
            if section == self.COLUMN_QC_TEXT:
                return "QC Status"
            if section == self.COLUMN_QC_DETAILS:
                return "QC Details"
        return super().headerData(section, orientation, role)

    def set_sync_status(self, status_dict):
        """Store a copy of *status_dict* with all keys normalised for reliable look-up.
        ``QFileSystemModel`` may return forward-slash paths even on Windows, so we
        convert both stored keys and the lookup path to a canonical form (using
        os.path.normcase + os.path.normpath)."""
        self.sync_status = {
            os.path.normcase(os.path.normpath(k)): v for k, v in (status_dict or {}).items()
        }
        self.dataChanged.emit(
            self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1)
        )

    def set_qc_text_status(self, status_dict):
        """Store QC text statuses keyed by normalized absolute path of the Name column."""
        self.qc_text_status = {
            os.path.normcase(os.path.normpath(k)): v for k, v in (status_dict or {}).items()
        }
        self.dataChanged.emit(
            self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1)
        )

    # Limit expand indicators to BAHI level (Location / Pandit / Bahi)
    def hasChildren(self, parent=QModelIndex()):
        try:
            # Root always expandable to show first level
            if not parent.isValid():
                return True
            idx = parent if parent.column() == 0 else parent.sibling(parent.row(), 0)
            if not self.isDir(idx):
                return False
            path = os.path.normpath(self.filePath(idx))
            root = os.path.normpath(getattr(self, 'root_path', self.rootPath()))
            try:
                rel = os.path.relpath(path, root)
            except ValueError:
                # Different drive etc.
                return super().hasChildren(parent)
            # Compute depth relative to root
            parts = [p for p in rel.split(os.sep) if p]
            depth = len(parts)
            # Levels: 1=Location, 2=Pandit, 3=Bahi, 4=Subfolders (COVER/RECORD/SUCHI)
            if depth >= 4:
                return False  # do not show expanders for COVER/RECORD/SUCHI level
            # For performance, assume expandable up to Bahi
            return True
        except Exception:
            return super().hasChildren(parent)

class PlusMinusBranchStyle(QProxyStyle):
    """Custom, stylish branch indicator: rounded box with subtle gradient and crisp +/-.
    Closed => '+' in box. Open => '−' in box.
    """
    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PE_IndicatorBranch:
            has_children = bool(option.state & QStyle.State_Children)
            is_open = bool(option.state & QStyle.State_Open)
            if not has_children:
                return

            r = option.rect
            # Scale size with available rect, capped for balance
            base = min(r.width(), r.height())
            box = max(12, min(16, base))
            x = r.x() + (r.width() - box) // 2
            y = r.y() + (r.height() - box) // 2

            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)

            # Colors
            text_col = option.palette.color(QPalette.Text)
            base_col = option.palette.color(QPalette.Base)
            highlight = option.palette.color(QPalette.Highlight)
            hovered = bool(option.state & QStyle.State_MouseOver)

            # Subtle shadow
            shadow = QPen(QColor(0, 0, 0, 35))
            shadow.setWidth(1)
            painter.setPen(shadow)
            painter.drawRoundedRect(x + 1, y + 1, box, box, 3, 3)

            # Border
            border = QPen(QColor(180, 180, 180) if not hovered else QColor(140, 140, 140))
            border.setWidth(1)
            painter.setPen(border)

            # Fill with subtle vertical gradient
            from PyQt5.QtGui import QLinearGradient
            grad = QLinearGradient(x, y, x, y + box)
            c1 = base_col.lighter(104)
            c2 = base_col.darker(102)
            if hovered:
                # Slightly bluer on hover using highlight tint
                c1 = highlight.lighter(180)
                c2 = highlight.lighter(200)
                c1.setAlpha(25)
                c2.setAlpha(20)
            else:
                c1.setAlpha(30)
                c2.setAlpha(20)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)

            painter.setBrush(grad)
            painter.drawRoundedRect(x, y, box, box, 3, 3)

            # Draw +/- with thicker stroke for clarity
            mark = QPen(text_col)
            mark.setWidth(2)
            painter.setPen(mark)
            cx = x + box // 2
            cy = y + box // 2
            pad = 3
            painter.drawLine(x + pad, cy, x + box - pad, cy)  # horizontal
            if not is_open:
                painter.drawLine(cx, y + pad, cx, y + box - pad)  # vertical for '+'

            painter.restore()
            return
        return super().drawPrimitive(element, option, painter, widget)

class FolderTreeView(QTreeView):
   
    def __init__(self, root_path: str, parent=None):
        super().__init__(parent)
        self.root_path = root_path
        
        # Load watermark pixmap
        logo_path = os.path.join(os.path.dirname(__file__), "..", "assets", "logo.png")
        self._watermark = QPixmap(logo_path) if os.path.exists(logo_path) else None

        self.model = CustomFileModel(self)
        self.model.setRootPath(root_path)
        # Share root for depth calculations in CustomFileModel.hasChildren
        self.model.root_path = root_path
        self.model.setFilter(QDir.AllDirs | QDir.NoDotAndDotDot)

        self.setModel(self.model)
        self.setRootIndex(self.model.index(root_path))

        # Apply custom expand/collapse indicator style
        try:
            self.setStyle(PlusMinusBranchStyle(self.style()))
        except Exception:
            # Fail silently if style application is not supported in some environments
            pass

        self.insert_qc_status_buttons()

        # --- Column Resize Policies (User-adjustable) ---
        header = self.header()
        # Make all visible columns manually resizable by the user
        header.setSectionResizeMode(0, QHeaderView.Interactive)  # Name manual width
        header.setSectionResizeMode(1, QHeaderView.Interactive)  # Image Count
        header.setSectionResizeMode(2, QHeaderView.Interactive)  # Type (hidden)
        header.setSectionResizeMode(3, QHeaderView.Interactive)  # Date Modified
        header.setSectionResizeMode(self.model.COLUMN_UPLOAD_STATUS, QHeaderView.Interactive)  # Upload Status
        header.setSectionResizeMode(self.model.COLUMN_QC_TEXT, QHeaderView.Interactive)  # QC Status
        header.setSectionResizeMode(self.model.COLUMN_QC_DETAILS, QHeaderView.Stretch)  # QC Details takes leftover
        header.setStretchLastSection(True)

        # --- Set Default Column Widths for a Spacious Look ---
        header.resizeSection(0, 430)  # Name default width per user preference
        header.resizeSection(1, 160)  # Image Count
        header.resizeSection(2, 0)    # Type (hidden)
        header.resizeSection(3, 250)  # Date Modified
        header.resizeSection(self.model.COLUMN_UPLOAD_STATUS, 160)  # Upload Status
        header.resizeSection(self.model.COLUMN_QC_TEXT, 160)  # QC Status
        header.resizeSection(self.model.COLUMN_QC_DETAILS, 250)  # QC Details initial (stretches)
        # Hide the 'Type' column completely
        header.hideSection(2)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.open_context_menu)
        self.setAnimated(True)
        self.setEditTriggers(QTreeView.NoEditTriggers)
        self.setHeaderHidden(False)
        # Small left gutter so the '+' indicator isn't flush with the edge
        try:
            self.setViewportMargins(8, 0, 0, 0)
        except Exception:
            pass
        # Ellipsis for long names instead of overflowing
        self.setTextElideMode(Qt.ElideRight)
        self.setUniformRowHeights(True)
        self.setIndentation(20)
        self.setAlternatingRowColors(True)
        # Trigger repaint to show watermark
        self.viewport().update()

        # --- Column Separators (narrow vertical lines) ---
        # Use a stylesheet to draw subtle separators between columns in header and cells.
        # Keep selection colors intact by only adding right borders.
        self.setStyleSheet(
            """
            QTreeView {
                padding-left: 6px; /* small gutter left of branch indicators */
            }
            QHeaderView::section {
                border-right: 1px solid #dcdcdc;
                padding: 2px 6px 2px 12px; /* add left padding to align with gutter */
            }
            QTreeView::item {
                border-right: 1px solid #ededed;
                padding: 2px 6px; /* cleaner spacing */
            }
            QTreeView::item:selected {
                /* strong contrast for selection */
                background-color: #e8f2ff; /* light azure */
                color: #000000;            /* readable blue text */
                border-right: 1px solid #d0d0d0;
            }
            QTreeView::item:selected:active {
                background-color: #d9e8ff; /* slightly stronger when focused */
            }
            QTreeView::item:hover:!selected {
                background-color: #f5f9ff; /* subtle hover */
            }
            QTreeView::branch:has-children {
                /* extra space so indicator and folder icon don't collide */
                padding-left: 2px;
            }
            """
        )

        # Ensure QC buttons are added when nodes are expanded (delay to allow model to populate children)
        self.expanded.connect(lambda _: QTimer.singleShot(200, self.insert_qc_status_buttons))
        
        # Initial QC button insertion (delay to allow model to populate)
        QTimer.singleShot(800, self.insert_qc_status_buttons)

    # ---------------- Watermark Paint -----------------
    def paintEvent(self, event):
        # Draw watermark under items
        if self._watermark and not self._watermark.isNull():
            painter = QPainter(self.viewport())
            painter.setOpacity(0.35)
            target_width = int(self.viewport().width() * 0.35)
            scaled = self._watermark.scaledToWidth(target_width, Qt.SmoothTransformation)
            x = (self.viewport().width() - scaled.width()) // 2
            y = (self.viewport().height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
            painter.end()
        # Draw tree normally
        super().paintEvent(event)

    def insert_qc_status_buttons(self):
        """Insert QC buttons and status text efficiently with background processing"""
        # Use QTimer to prevent UI blocking during large tree processing
        QTimer.singleShot(50, self._process_qc_buttons_async)
    
    def _process_qc_buttons_async(self):
        """Process QC buttons in batches to maintain UI responsiveness"""
        model = self.model
        root_idx = self.rootIndex()
        
        # Initialize QC status dict if not exists
        if not hasattr(model, 'qc_text_status'):
            model.qc_text_status = {}
        
        # Collect all QC-eligible items first
        qc_items = []
        def collect_items_recursively(parent_index):
            rows = model.rowCount(parent_index)
            for row in range(rows):
                idx_name = model.index(row, 0, parent_index)
                name = model.data(idx_name, Qt.DisplayRole)
                if name and any(key in str(name).strip().upper() for key in ("COVER", "RECORD", "SUCHI", "INDEX")):
                    full_path = self.model.filePath(idx_name)
                    qc_items.append((idx_name, name, full_path))
                if model.hasChildren(idx_name):
                    collect_items_recursively(idx_name)
        
        collect_items_recursively(root_idx)
        
        # Process items in small batches to avoid UI freeze
        self._qc_items_queue = qc_items
        self._qc_items_processed = 0
        self._process_next_qc_batch()
    
    def _process_next_qc_batch(self):
        """Process next batch of QC items"""
        if not hasattr(self, '_qc_items_queue') or not self._qc_items_queue:
            return
        
        # Process up to 10 items at a time
        batch_size = min(10, len(self._qc_items_queue))
        batch = self._qc_items_queue[:batch_size]
        self._qc_items_queue = self._qc_items_queue[batch_size:]
        
        for idx_name, name, full_path in batch:
            self._create_qc_button_for_item(idx_name, name, full_path)
        
        # Schedule next batch if more items remain
        if self._qc_items_queue:
            QTimer.singleShot(10, self._process_next_qc_batch)
        else:
            # All items processed, trigger model update to show QC status
            self.model.dataChanged.emit(
                self.model.index(0, self.model.COLUMN_QC_TEXT),
                self.model.index(self.model.rowCount() - 1, self.model.COLUMN_QC_TEXT)
            )
    
    def _create_qc_button_for_item(self, idx_name, name, full_path):
        """Create QC button and status for a single item"""
        model = self.model
        idx_qc_btn = model.index(idx_name.row(), model.COLUMN_QC_DETAILS, idx_name.parent())
        
        btn = QPushButton("View QC Details", self)
        btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        fm = QFontMetrics(btn.font())
        text_w = fm.horizontalAdvance(btn.text())
        btn_w = text_w + 20
        btn_h = 24
        btn.setFixedSize(btn_w, btn_h)
        font = btn.font()
        font.setPointSize(9)
        font.setBold(True)
        btn.setFont(font)
        btn.setToolTip("Open QC details and download report")
        
        cell = QWidget(self)
        lay = QHBoxLayout(cell)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        lay.addWidget(btn)
        
        # Compute batch prefix and parts from the path
        batch_prefix = self._compute_batch_prefix(full_path, str(name))
        parts = self._compute_qc_parts(full_path, str(name))
        btn.clicked.connect(lambda _, n=name, bp=batch_prefix, p=parts: self.open_qc_status_dialog(n, bp, p))
        self.setIndexWidget(idx_qc_btn, cell)
        
        # Ensure column width
        header = self.header()
        min_col_w = max(150, btn_w + 24)
        if header.sectionSize(model.COLUMN_QC_DETAILS) < min_col_w:
            header.resizeSection(model.COLUMN_QC_DETAILS, min_col_w)
        
        # Determine QC text status (Completed/Pending) - use cached version
        acc, rej = 0, 0
        if batch_prefix:
            a, r = self._get_qc_counts_cached(batch_prefix)
            acc += a or 0; rej += r or 0
        if (acc + rej) == 0:
            uid = parts.get('user_id') or ''
            loc = parts.get('location') or ''
            pand = parts.get('pandit') or ''
            bahi = parts.get('bahi') or ''
            rtype = parts.get('record_type') or ''
            if bahi:
                a, r = get_qc_counts_flexible_with_bahi(uid, loc, pand, bahi, rtype)
                acc += a or 0; rej += r or 0
            if (acc + rej) == 0:
                a, r = get_qc_counts_flexible(uid, loc, pand, rtype)
                acc += a or 0; rej += r or 0
        qc_status = "QC Completed" if (acc + rej) > 0 else "QC Pending"
        # Store in model's qc_text_status dict for display
        norm_path = os.path.normcase(os.path.normpath(full_path))
        if not hasattr(model, 'qc_text_status'):
            model.qc_text_status = {}
        model.qc_text_status[norm_path] = qc_status
        
        # Trigger immediate update for this specific item
        idx_qc_text = model.index(idx_name.row(), model.COLUMN_QC_TEXT, idx_name.parent())
        if idx_qc_text.isValid():
            model.dataChanged.emit(idx_qc_text, idx_qc_text)
    
    @lru_cache(maxsize=512)
    def _get_qc_counts_cached(self, batch_prefix):
        """Cached version of QC counts lookup"""
        return get_qc_counts_by_batch_prefix(batch_prefix)

    def open_qc_status_dialog(self, name, batch_prefix=None, parts=None):
        info = {"name": name, "batch_prefix": batch_prefix}
        if parts:
            info.update(parts)
        dlg = QCStatusDialog(self, file_info=info)
        dlg.exec_()

    def _compute_batch_prefix(self, full_path: str, name: str) -> str:
        """Build batch prefix: {USER_ID}_{LOCATION}_{PANDIT}_{RECORDTYPE}
        full_path is the folder path for the clicked row.
        """
        try:
            # Derive relative parts after root_path
            rel = os.path.relpath(full_path, self.root_path)
            parts = rel.split(os.sep)
            # Expect structure: Location / Pandit / Bahi / Subfolder
            location = parts[0] if len(parts) > 0 else ""
            pandit = parts[1] if len(parts) > 1 else ""
            bahi = parts[2] if len(parts) > 2 else ""
            # Record type from clicked name
            rec = str(name).strip().upper()
            if rec == "INDEX":
                rec = "SUCHI"
            # Get user_id from S3 subfolder setting
            user_id = ""
            vendor_id = ""
            try:
                sm = SettingsManager()
                sub = sm.get_s3_subfolder()
                if sub:
                    user_id = sub.split('/')[0]
                    # Map to vendor_id (e.g., 3001) using user_allocations
                    vendor_id = get_vendor_id_by_user_id(user_id) or ""
            except Exception:
                pass
            # Prefer vendor_id if available, else try base part of user_id before '_' then fallback to full user_id
            uid_for_prefix = vendor_id or (user_id.split('_')[0] if '_' in user_id else user_id)
            prefix = f"{uid_for_prefix}_{location}_{pandit}_{bahi}_{rec}".strip('_')
            return prefix
        except Exception:
            return ""

    def _compute_qc_parts(self, full_path: str, name: str) -> dict:
        """Return dict with user_id, location, pandit, record_type for QC lookup."""
        data = {"user_id": "", "vendor_id": "", "location": "", "pandit": "", "bahi": "", "record_type": ""}
        try:
            rel = os.path.relpath(full_path, self.root_path)
            parts = rel.split(os.sep)
            data["location"] = parts[0] if len(parts) > 0 else ""
            data["pandit"] = parts[1] if len(parts) > 1 else ""
            data["bahi"] = parts[2] if len(parts) > 2 else ""
            rec = str(name).strip().upper()
            data["record_type"] = "SUCHI" if rec == "INDEX" else rec
            try:
                sm = SettingsManager()
                sub = sm.get_s3_subfolder()
                if sub:
                    data["user_id"] = sub.split('/')[0]
                    data["vendor_id"] = get_vendor_id_by_user_id(data["user_id"]) or ""
            except Exception:
                pass
        except Exception:
            pass
        return data

    def set_zoom(self, zoom_level):
        """Adjusts the font size of the tree view based on a zoom percentage."""
        # Using 9pt as the base default font size.
        default_font_size = 9.0
        new_font_size = default_font_size * (zoom_level / 100.0)
        
        font = self.font()  # Get the current font to preserve family
        font.setPointSizeF(new_font_size)
        self.setFont(font)

    def reload_tree(self):
        """Reload the tree model and re-add QC buttons"""
        from ui.loading import show_loading, hide_loading
        loader = show_loading(self, "Refreshing files...")
        try:
            # Clear cache when reloading
            if hasattr(self, '_get_qc_counts_cached'):
                self._get_qc_counts_cached.cache_clear()
            self.model.setRootPath('')
            self.model.setRootPath(self.root_path)
            self.setRootIndex(self.model.index(self.root_path))
            # Repaint to ensure emoji/status are up to date
            self.viewport().update()
            QTimer.singleShot(800, self.insert_qc_status_buttons)
        finally:
            hide_loading(loader)

    def set_root_path(self, new_root_path: str):
        
        self.root_path = new_root_path
        self.reload_tree()
        self.insert_qc_status_buttons()

    def set_sync_status(self, status_dict):
     
        self.model.set_sync_status(status_dict)
        self.viewport().update()

    def open_context_menu(self, position: QPoint):        
        index = self.indexAt(position)
        if not index.isValid():
            return

        menu = QMenu(self)
        open_action = QAction("Open in Explorer", self)
        open_action.triggered.connect(lambda: self.open_in_explorer(index))
        menu.addAction(open_action)
        menu.exec_(self.viewport().mapToGlobal(position))

    def open_in_explorer(self, index):        
        folder_path = self.model.filePath(index)
        try:
            if sys.platform.startswith('win'):
                os.startfile(folder_path)
            elif sys.platform.startswith('darwin'):
                subprocess.Popen(['open', folder_path])
            elif sys.platform.startswith('linux'):
                subprocess.Popen(['xdg-open', folder_path])
            else:
                QMessageBox.warning(self, "Unsupported OS", f"Opening folders is not supported on this OS: {os.name}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not open folder:\n{e}")
