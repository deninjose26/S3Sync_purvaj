import sys
import os
from datetime import datetime

from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QLabel,
    QToolBar,
    QToolButton,
    QAction,
    QProgressBar,
    QSystemTrayIcon,
    QMenu,
    QMessageBox,
    QSplitter,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QDialog,
)
from PyQt5.QtWidgets import QCheckBox
from PyQt5.QtGui import QIcon, QPixmap
from PyQt5.QtCore import Qt, QTimer, QFileSystemWatcher

from ui.tree_view import FolderTreeView
from ui.add_dialog import AddDialog
from ui.add_allocation_dialog import AddAllocationDialog
from PyQt5.QtWidgets import QLineEdit
from ui.settings_dialog import SettingsDialog
from ui.log_dialog import LogDialog

from utils.config import get_app_config, save_app_config, get_root_folder
from core.auto_sync import AutoSyncThread
from core.sync_manager import SyncManager, count_pending_files
from utils.network_monitor import NetworkMonitor  
from core.settings_manager import SettingsManager


class MainWindow(QMainWindow):
    def __init__(self, root_folder):
        super().__init__()
        self.root_folder = root_folder
        self.add_allocation_action = None
        self.add_allocation_toolbar = None
        self._setup_secret_shortcut()

        self.auto_sync_thread = None
        self.internet_active = True
        self.sync_paused_due_to_network = False
        self.zoom_level = get_app_config("zoom_level", 150)
        self.pending_expansion = set() # Using a set for efficient lookups
        self.setWindowTitle("Purvaj Scanning Synchronization")
        self.setMinimumSize(1000, 600)
        self.showMaximized()  # Open maximized by default

        # --- Watermark setup ---
        from PyQt5.QtGui import QPixmap
        import os
        logo_path = os.path.join(os.path.dirname(__file__), "..", "assets", "logo.png")
        self._watermark = QPixmap(logo_path) if os.path.exists(logo_path) else None
        # --- Core helpers ---
        self.sync_manager = SyncManager()

        # Watcher to catch live file changes
        self.fs_watcher = QFileSystemWatcher(self)
        self.fs_watcher.directoryChanged.connect(self.on_folder_changed)
        self.fs_watcher.fileChanged.connect(self.on_folder_changed)

        # Fallback polling every 30 s
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(30_000)
        self.poll_timer.timeout.connect(self.refresh_bahi_status)
        self.poll_timer.start()

        self.init_ui()

        # -- Start the Network Monitor --
        self.network_monitor = NetworkMonitor(callback=self.update_internet_status)
        self.network_monitor.start()

        # Guard to avoid overlapping refreshes during startup and FS bursts
        self._refresh_inflight = False

        # Defer the first heavy refresh until after the window paints
        QTimer.singleShot(0, self.refresh_bahi_status)

    # ----------------- Watermark Drawing -----------------
    def paintEvent(self, event):
        super().paintEvent(event)
        if not getattr(self, "_watermark", None):
            return
        from PyQt5.QtGui import QPainter
        painter = QPainter(self)
        painter.setOpacity(0.35)  # Faded
        # Scale watermark to 35% of window width while preserving aspect ratio
        target_width = int(self.width() * 0.35)
        if target_width <= 0:
            return
        scaled = self._watermark.scaledToWidth(target_width, Qt.SmoothTransformation)
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        painter.drawPixmap(x, y, scaled)
        painter.end()

    def init_ui(self):
        toolbar = QToolBar("Main Toolbar")
        self.addToolBar(toolbar)
        self._settings_mgr = SettingsManager()

        auto_sync_enabled = get_app_config("auto_sync_enabled", False)
        auto_sync_action = QAction("Auto-Sync", self)
        auto_sync_action.setCheckable(True)
        auto_sync_action.setChecked(auto_sync_enabled)
        auto_sync_action.triggered.connect(self.toggle_auto_sync)
        toolbar.addAction(auto_sync_action)
        self.auto_sync_action = auto_sync_action

        log_action = QAction("View Logs", self)
        log_action.triggered.connect(self.show_logs)
        toolbar.addAction(log_action)

        self.add_allocation_action = QAction("Add Allocation", self)
        self.add_allocation_action.triggered.connect(self.open_add_allocation_dialog)
        self.add_allocation_action.setVisible(False)  # Hidden by default
        toolbar.addAction(self.add_allocation_action)
        self.add_allocation_toolbar = toolbar

        sync_now_action = QAction("Sync Now", self)
        sync_now_action.triggered.connect(self.manual_sync)
        toolbar.addAction(sync_now_action)

        add_action = QAction(QIcon.fromTheme("list-add"), "Add", self)
        add_action.triggered.connect(self.open_add_dialog)
        toolbar.addAction(add_action)

        settings_action = QAction(
            QIcon.fromTheme("preferences-system"), "Settings", self
        )
        settings_action.triggered.connect(self.open_settings_dialog)
        toolbar.addAction(settings_action)


        exit_action = QAction(QIcon.fromTheme("application-exit"), "Exit", self)
        exit_action.triggered.connect(self.close)
        toolbar.addAction(exit_action)

        self.tree_view = FolderTreeView(self.root_folder)
        # Set sync status for each bahi
        status_dict = self.sync_manager.get_sync_status(self.root_folder)
        self.tree_view.set_sync_status(status_dict)


        central_widget = QWidget()
        main_layout = QVBoxLayout()
        central_widget.setLayout(main_layout)

        main_layout.addWidget(self.tree_view)

        self.full_progress_bar = QProgressBar()
        self.full_progress_bar.setTextVisible(True)
        self.full_progress_bar.setVisible(False)
        self.full_progress_bar.setMinimumHeight(18)
        main_layout.addWidget(self.full_progress_bar)

        self.setCentralWidget(central_widget)

        self.status_bar = self.statusBar()
        self.last_sync_label = QLabel("Last Sync: Not yet synced")
        self.next_sync_label = QLabel("Next Sync: --")
        self.pending_label = QLabel("Pending: --")
        self.status_bar.addPermanentWidget(self.last_sync_label)
        self.status_bar.addPermanentWidget(self.next_sync_label)
        self.status_bar.addPermanentWidget(self.pending_label)

        self.net_status_icon = QLabel()
        self.net_status_icon.setPixmap(QPixmap("assets/red_dot.png").scaled(12, 12))
        self.status_bar.addPermanentWidget(self.net_status_icon)

        # Internet status label
        self.status_label = QLabel("Checking internet...")
        self.status_bar.addPermanentWidget(self.status_label)

        # --- Logo and Copyright ---
        copyright_widget = QWidget()
        copyright_layout = QHBoxLayout()
        copyright_layout.setContentsMargins(8, 0, 8, 0)
        copyright_widget.setLayout(copyright_layout)
        logo_label = QLabel()
        logo_path = os.path.join(os.path.dirname(__file__), "..", "assets", "logo.png")
        logo_path = os.path.abspath(logo_path)
        logo_pixmap = QPixmap(logo_path)
        if not logo_pixmap.isNull():
            logo_pixmap = logo_pixmap.scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            logo_label.setPixmap(logo_pixmap)
        else:
            logo_label.setText("[Logo]")  # fallback if logo not found
        copyright_text = QLabel('<span style="font-size:11px;color:#666;">&copy; Purvaj 2025</span>')
        copyright_layout.addWidget(logo_label)
        copyright_layout.addWidget(copyright_text)
        copyright_layout.addStretch(1)
        self.status_bar.addPermanentWidget(copyright_widget)

        # --- Reupload-only toggle in footer ---
        self.reupload_only_checkbox = QCheckBox("Only QC-Rejected")
        try:
            self.reupload_only_checkbox.setChecked(self._settings_mgr.only_rejected_reupload_mode())
        except Exception:
            self.reupload_only_checkbox.setChecked(False)
        def _on_footer_toggle(checked):
            try:
                self._settings_mgr.set_only_rejected_reupload_mode(bool(checked))
                # Keep toolbar action in sync
                try:
                    if hasattr(self, "reupload_only_action") and self.reupload_only_action:
                        self.reupload_only_action.setChecked(bool(checked))
                except Exception:
                    pass
                self.statusBar().showMessage(
                    "Reupload-only mode ON (only QC-Rejected will upload)" if checked else "Reupload-only mode OFF (all files will upload)",
                    3000,
                )
                # Immediately refresh UI counters and statuses
                try:
                    self.refresh_bahi_status()
                    self.tree_view.reload_tree()
                except Exception:
                    pass
            except Exception as e:
                QMessageBox.warning(self, "Settings", f"Failed to update setting: {e}")
        self.reupload_only_checkbox.toggled.connect(_on_footer_toggle)
        self.status_bar.addPermanentWidget(self.reupload_only_checkbox)

        # --- Zoom Controls ---
        zoom_widget = QWidget()
        zoom_layout = QHBoxLayout()
        zoom_layout.setContentsMargins(5, 0, 5, 0)
        zoom_widget.setLayout(zoom_layout)

        zoom_out_btn = QToolButton()
        zoom_out_btn.setText("-")
        zoom_out_btn.clicked.connect(self.zoom_out)

        self.zoom_label = QLabel(f"{self.zoom_level}%")
        self.zoom_label.setFixedWidth(50)
        self.zoom_label.setAlignment(Qt.AlignCenter)

        zoom_in_btn = QToolButton()
        zoom_in_btn.setText("+")
        zoom_in_btn.clicked.connect(self.zoom_in)

        zoom_layout.addWidget(QLabel("Zoom:"))
        zoom_layout.addWidget(zoom_out_btn)
        zoom_layout.addWidget(self.zoom_label)
        zoom_layout.addWidget(zoom_in_btn)

        self.status_bar.addPermanentWidget(zoom_widget)

        tray_icon_path = os.path.join("assets", "icon.png")
        self.tray_icon = QSystemTrayIcon(QIcon(tray_icon_path), self)
        tray_menu = QMenu()
        tray_menu.addAction("Open App", self.show)
        tray_menu.addAction("Sync Now", self.manual_sync)
        tray_menu.addAction("Exit", self.close)
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()

        if auto_sync_action.isChecked():
            self.toggle_auto_sync(True)

        # Connect the directory loaded signal to expand the tree once ready.
        self.tree_view.model.directoryLoaded.connect(self._expand_tree_on_load)

        # Apply initial zoom level
        self.apply_zoom()

    # --- Zoom Methods ---
    def zoom_in(self):
        if self.zoom_level < 200:
            self.zoom_level += 10
            self.apply_zoom()

    def zoom_out(self):
        if self.zoom_level > 50:
            self.zoom_level -= 10
            self.apply_zoom()

    def apply_zoom(self):
        self.zoom_label.setText(f"{self.zoom_level}%")
        self.tree_view.set_zoom(self.zoom_level)
        save_app_config({"zoom_level": self.zoom_level})

    def _expand_tree_on_load(self, path):
        """Slot to expand the tree after a directory is loaded.
        This works in stages to expand two levels deep.
        """
        path_norm = os.path.normcase(os.path.normpath(path))
        root_norm = os.path.normcase(os.path.normpath(self.root_folder))

        # Stage 1: The root directory has loaded.
        # Expand its children (level 1) and add their paths to a pending list.
        if path_norm == root_norm:
            root_index = self.tree_view.model.index(path)
            if root_index.isValid():
                for i in range(self.tree_view.model.rowCount(root_index)):
                    child_index = self.tree_view.model.index(i, 0, root_index)
                    if child_index.isValid() and self.tree_view.model.isDir(child_index):
                        child_path = self.tree_view.model.filePath(child_index)
                        self.pending_expansion.add(os.path.normcase(os.path.normpath(child_path)))
                        self.tree_view.expand(child_index)
            return

        # Stage 2: A level 1 directory has loaded.
        # Expand its children (level 2) and remove it from the pending list.
        if path_norm in self.pending_expansion:
            path_index = self.tree_view.model.index(path)
            if path_index.isValid():
                for i in range(self.tree_view.model.rowCount(path_index)):
                    grandchild_index = self.tree_view.model.index(i, 0, path_index)
                    if grandchild_index.isValid() and self.tree_view.model.isDir(grandchild_index):
                        self.tree_view.expand(grandchild_index)
            
            self.pending_expansion.remove(path_norm)

        # Stage 3: All pending expansions are done, disconnect the signal.
        if not self.pending_expansion:
            try:
                self.tree_view.model.directoryLoaded.disconnect(self._expand_tree_on_load)
            except TypeError:
                pass

    # --- INTERNET MONITOR & PAUSE/RESUME ---
    def update_internet_status(self, is_online):
        self.internet_active = is_online
        if is_online:
            self.status_label.setText("✅ Internet Active")
            if self.sync_paused_due_to_network:
                self.sync_paused_due_to_network = False
                self.resume_sync()
        else:
            self.status_label.setText("❌ NO INTERNET")
            self.sync_paused_due_to_network = True
            self.pause_sync()

    def pause_sync(self):        
        print("[SYNC] Paused due to no internet.")        
        if self.auto_sync_thread:
            if hasattr(self.auto_sync_thread, "pause_sync"):
                self.auto_sync_thread.pause_sync()

    def resume_sync(self):
        print("[SYNC] Resuming (internet restored).")        
        if self.auto_sync_thread:
            if hasattr(self.auto_sync_thread, "resume_sync"):
                self.auto_sync_thread.resume_sync()

    def toggle_auto_sync(self, checked):
        save_app_config({"auto_sync_enabled": checked})
        if checked:
            if self.auto_sync_thread and self.auto_sync_thread.isRunning():
                return
            self.auto_sync_thread = AutoSyncThread(self.root_folder, self)
            self.auto_sync_thread.error_occurred.connect(self.show_sync_error)
            self.auto_sync_thread.sync_finished.connect(self.on_sync_finished)
            # Unpack emitted dict into keyword args
            self.auto_sync_thread.sync_status.connect(lambda d: self.update_sync_status(**d))
            self.auto_sync_thread.connectivity_changed.connect(
                self.set_connectivity_status
            )
            self.auto_sync_thread.progress_updated.connect(self.update_sync_progress)
            self.auto_sync_thread.start()
        else:
            if self.auto_sync_thread:
                # Non-blocking stop – don’t call wait() to keep UI responsive.
                self.auto_sync_thread.stop()
                self.auto_sync_thread.quit()
                self.auto_sync_thread.finished.connect(lambda: setattr(self, "auto_sync_thread", None))
            # clear next sync display when auto-sync disabled
            self.next_sync_label.setText("Next: --")

    def manual_sync(self):
        """Run a one-off sync. If Auto-Sync is running, pause it first
        so we don’t get the "sync already in progress" dialog."""


        # Remember whether Auto-Sync was active before we start manual sync
        self._auto_was_enabled = hasattr(self, "auto_sync_action") and self.auto_sync_action.isChecked()

        def start_manual():
            # ensure Auto-Sync toggle appears off (we’ll restore later if needed)
            if hasattr(self, "auto_sync_action"):
                self.auto_sync_action.setChecked(False)
            self.update_sync_progress(0, 1, "Starting...")
            self.manual_sync_thread = AutoSyncThread(self.root_folder, self)
            self.manual_sync_thread.sync_finished.connect(self.refresh_bahi_status)
            self.manual_sync_thread.error_occurred.connect(self.show_sync_error)
            self.manual_sync_thread.sync_finished.connect(self.on_manual_sync_finished)
            self.manual_sync_thread.progress_updated.connect(self.update_sync_progress)
            # clear reference when done
            self.manual_sync_thread.finished.connect(lambda: setattr(self, "manual_sync_thread", None))
            self.manual_sync_thread.start()

        # If Auto-Sync thread exists and is active, stop it first then start manual
        if getattr(self, "auto_sync_thread", None) and self.auto_sync_thread.isRunning():
            self.auto_sync_thread.stop()
            # when stopped, clear reference and then run manual
            def _on_auto_stopped():
                self.auto_sync_thread = None
                start_manual()
            self.auto_sync_thread.finished.connect(_on_auto_stopped)
        else:
            start_manual()


    def on_manual_sync_finished(self):
        self.update_last_sync_time()
        self.full_progress_bar.setVisible(False)
        # Restore Auto-Sync if it was enabled before manual run
        if getattr(self, "_auto_was_enabled", False):
            # Avoid creating duplicate thread if somehow already running
            if not (getattr(self, "auto_sync_thread", None) and self.auto_sync_thread.isRunning()):
                if hasattr(self, "auto_sync_action"):
                    self.auto_sync_action.setChecked(True)
                self.toggle_auto_sync(True)
        # Optionally re-enable Sync Now button/menu here

    # ---- Watcher helpers ----
    def setup_folder_watchers(self, bahi_paths):
        """Watch COVER/INDEX/RECORDS inside each Bahi for changes."""
        # remove old paths
        if self.fs_watcher.directories():
            self.fs_watcher.removePaths(self.fs_watcher.directories())
        paths = []
        for bahi in bahi_paths:
            for sub in ("COVER", "SUCHI", "RECORD"):
                p = os.path.join(bahi, sub)
                if os.path.isdir(p):
                    paths.append(p)
        if paths:
            self.fs_watcher.addPaths(paths)

    def on_folder_changed(self, _):
        # Debounce bursts
        QTimer.singleShot(500, self.refresh_bahi_status)

    def refresh_bahi_status(self):
        if getattr(self, "_refresh_inflight", False):
            return
        self._refresh_inflight = True
        try:
            status_dict = self.sync_manager.get_sync_status(self.root_folder)
            self.tree_view.set_sync_status(status_dict)
            # update pending label immediately based on filesystem state
            pending = count_pending_files(self.root_folder)
            self.pending_label.setText(f"Pending: {pending} files")
        finally:
            self._refresh_inflight = False

    def update_sync_progress(self, current, total, label=""):
        self.full_progress_bar.setVisible(True)
        self.full_progress_bar.setMaximum(total)
        self.full_progress_bar.setValue(current)
        self.full_progress_bar.setFormat(f"🔄 {label} — {current}/{total}")
        if current >= total:
            self.full_progress_bar.setFormat("✅ Sync complete")
            QTimer.singleShot(3000, lambda: self.full_progress_bar.setVisible(False))

    def on_sync_finished(self):
        self.update_last_sync_time()
        self.full_progress_bar.setVisible(False)

    def show_logs(self):
        dlg = LogDialog(self)
        dlg.exec_()

    def update_last_sync_time(self):
        timestamp = datetime.now().strftime("%d-%m-%Y %I:%M %p")
        self.last_sync_label.setText(f"Last Sync: {timestamp}")

    def update_sync_status(self, *, last_sync=None, next_sync=None, pending=None):
        if last_sync:
            self.last_sync_label.setText(f"Last Sync: {last_sync}")
        # Show next sync time only if Auto-Sync currently enabled
        if next_sync and getattr(self, "auto_sync_action", None) and self.auto_sync_action.isChecked():
            self.next_sync_label.setText(f"Next: {next_sync}")
        if pending is not None:
            self.pending_label.setText(f"Pending: {pending} files")

    def set_connectivity_status(self, is_connected):
        print(f"🌐 Network status changed: {'Online' if is_connected else 'Offline'}")
        icon = "green_dot.png" if is_connected else "red_dot.png"
        self.net_status_icon.setPixmap(QPixmap(f"assets/{icon}").scaled(12, 12))

    def show_sync_error(self, message):
        QMessageBox.critical(self, "Sync Error", message)

    def open_add_dialog(self):
        dlg = AddDialog(self.root_folder, self)
        if dlg.exec_():
            self.tree_view.reload_tree()

    def open_add_allocation_dialog(self):
        dlg = AddAllocationDialog(self)
        dlg.exec_()

    def _setup_secret_shortcut(self):
        from PyQt5.QtWidgets import QInputDialog
        from PyQt5.QtCore import Qt
        self._secret_sequence = []
        self._password_dialog_active = False
        self._secret_shortcut = (Qt.ALT + Qt.Key_F9)
        self.installEventFilter(self)

    def eventFilter(self, obj, event):
        from PyQt5.QtCore import QEvent, Qt
        if event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_F9 and event.modifiers() & Qt.AltModifier:
                if not self._password_dialog_active:
                    self._password_dialog_active = True
                    from PyQt5.QtWidgets import QInputDialog
                    pwd, ok = QInputDialog.getText(self, "Admin Access", "Enter password:", echo=QLineEdit.Password)
                    if ok and pwd == "PURVAJ@SBL":
                        if self.add_allocation_action:
                            self.add_allocation_action.setVisible(True)
                        QMessageBox.information(self, "Access Granted", "Add Allocation enabled.")
                    elif ok:
                        QMessageBox.warning(self, "Access Denied", "Incorrect password.")
                    self._password_dialog_active = False
                return True
        return super().eventFilter(obj, event)


    def open_settings_dialog(self):
        dlg = SettingsDialog(self.root_folder, self)
        if dlg.exec_() == QDialog.Accepted:
            new_root = dlg.root_folder
            if new_root and new_root != self.root_folder:
                self.root_folder = new_root
                self.tree_view.root_path = new_root
                self.tree_view.reload_tree()

    def closeEvent(self, event):
        # Ask for confirmation before exiting
        reply = QMessageBox.question(
            self,
            "Exit Purvaj S3sync",
            "Are you sure you want to exit?\nAny ongoing sync will be paused.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            event.ignore()
            return

        # Proceed with graceful shutdown
        if hasattr(self, "network_monitor"):
            self.network_monitor.stop()
        if self.auto_sync_thread:
            # Stop request should be non-blocking; avoid wait() which freezes UI.
            self.auto_sync_thread.stop()
            self.auto_sync_thread.quit()
            # Release reference after thread actually finishes
            self.auto_sync_thread.finished.connect(lambda: setattr(self, "auto_sync_thread", None))
        self.tray_icon.hide()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    root_folder = "C:/your/default/folder"
    win = MainWindow(root_folder)
    win.show()
    sys.exit(app.exec_())
