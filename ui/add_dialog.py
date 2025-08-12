from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit, QPushButton, QMessageBox,
    QFrame, QLayout, QApplication
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFontMetrics, QScreen
from core.folder_manager import create_bahi_folder_structure
from utils.mysql_db import get_locations_and_pandits, fetch_bahi_by_pandit_location
from utils.config import get_root_folder, get_s3_subfolder
import os

class AddDialog(QDialog):
    def __init__(self, root_folder, parent=None):
        super().__init__(parent)
        self.root_folder = root_folder
        self.setWindowTitle("Add New Bahi")
        # Calculate safe minimum size based on screen DPI and content
        self._calculate_safe_geometry()

        # Fetch locations and pandits from MySQL database
        # Extract user ID from S3 subfolder path (format: user_id/location/pandit)
        s3_subfolder = get_s3_subfolder()
        if s3_subfolder:
            self.user_id = s3_subfolder.split('/')[0]  # First part is the user ID
        else:
            # Fallback to extracting from root folder if needed
            self.user_id = os.path.basename(self.root_folder)
        
        self.locations_and_pandits = get_locations_and_pandits(self.user_id)
        self.location_list = list(self.locations_and_pandits.keys())
        
        self.layout = QVBoxLayout()
        self.setLayout(self.layout)
        
        self.location_row = QHBoxLayout()
        self.location_label = QLabel("Location:")
        self.location_combo = QComboBox()
        self.location_combo.addItem('-- Select Location --')
        self.location_combo.addItems(self.location_list)
        self.location_combo.setCurrentIndex(0)
        self.location_combo.currentIndexChanged.connect(self.on_location_change)
        self.location_row.addWidget(self.location_label)
        self.location_row.addWidget(self.location_combo)
        self.layout.addLayout(self.location_row)
        
        # Removed manual location addition functionality
        
        self.pandit_row = QHBoxLayout()
        self.pandit_label = QLabel("Pandit:")
        self.pandit_combo = QComboBox()
        self.pandit_combo.addItem('-- Select Pandit --')
        self.update_pandit_combo()
        self.pandit_row.addWidget(self.pandit_label)
        self.pandit_row.addWidget(self.pandit_combo)
        self.layout.addLayout(self.pandit_row)

        # Warning label (hidden by default)
        self.warning_label = QLabel()
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet('color: #d32f2f; font-weight: normal;')
        self.warning_label.hide()
        self.layout.addWidget(self.warning_label)
        
        # Removed manual pandit addition functionality
        
        # --- Previous Bahi Dropdown ---
        self.prev_bahi_row = QHBoxLayout()
        self.prev_bahi_label = QLabel("Previous Bahi:")
        self.prev_bahi_combo = QComboBox()
        # Auto-size the combo to its content
        self.prev_bahi_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.prev_bahi_combo.addItem("-- Select Previous Bahi --")
        self.prev_bahi_combo.currentIndexChanged.connect(self.on_prev_bahi_selected)
        self.prev_bahi_row.addWidget(self.prev_bahi_label)
        self.prev_bahi_row.addWidget(self.prev_bahi_combo)
        
        # Add New button
        self.add_new_btn = QPushButton("Add New")
        self.add_new_btn.setFixedWidth(80)
        # Make the button text smaller
        _f = self.add_new_btn.font()
        _f.setPointSize(max(8, _f.pointSize() - 2))
        self.add_new_btn.setFont(_f)
        self.add_new_btn.setMinimumHeight(22)
        self.add_new_btn.clicked.connect(self.on_add_new_clicked)
        self.prev_bahi_row.addWidget(self.add_new_btn)
        
        self.layout.addLayout(self.prev_bahi_row)
        self.update_prev_bahi_combo()

        # Bahi input row
        self.bahi_row = QHBoxLayout()
        self.bahi_label = QLabel("Bahi Name:")
        self.bahi_input = QLineEdit()
        self.bahi_input.setPlaceholderText("Enter Bahi Name")
        self.bahi_row.addWidget(self.bahi_label)
        self.bahi_row.addWidget(self.bahi_input)
        self.layout.addLayout(self.bahi_row)
        
        # Disable by default, enabled when Add New is clicked
        self.bahi_input.setEnabled(False)
        
        self.button_row = QHBoxLayout()
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.save)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        self.button_row.addStretch(1)
        self.button_row.addWidget(self.save_btn)
        self.button_row.addWidget(self.cancel_btn)
        self.layout.addLayout(self.button_row)
        # Ensure safe geometry and prevent Qt warnings
        self._finalize_geometry()

    def _calculate_safe_geometry(self):
        """Calculate safe dialog geometry to prevent Qt warnings"""
        try:
            # Get screen geometry and DPI info
            screen = QApplication.primaryScreen()
            screen_geom = screen.availableGeometry()
            dpi_ratio = screen.devicePixelRatio()
            
            # Base minimum size adjusted for DPI
            base_width = int(420 * dpi_ratio)
            base_height = int(300 * dpi_ratio)
            
            # Ensure we don't exceed 80% of screen size
            max_width = int(screen_geom.width() * 0.8)
            max_height = int(screen_geom.height() * 0.8)
            
            self.min_width = min(base_width, max_width)
            self.min_height = min(base_height, max_height)
            
            # Set initial size constraints
            self.setMinimumSize(self.min_width, self.min_height)
            
        except Exception as e:
            # Fallback to safe defaults
            self.min_width = 420
            self.min_height = 300
            self.setMinimumSize(self.min_width, self.min_height)
    
    def _finalize_geometry(self):
        """Finalize dialog geometry safely"""
        try:
            # Let layout calculate its preferred size
            self.layout.setSizeConstraint(QLayout.SetMinimumSize)
            
            # Get the layout's size hint
            size_hint = self.sizeHint()
            
            # Use the larger of minimum size or size hint
            final_width = max(self.min_width, size_hint.width())
            final_height = max(self.min_height, size_hint.height())
            
            # Ensure we stay within screen bounds
            screen = QApplication.primaryScreen()
            screen_geom = screen.availableGeometry()
            final_width = min(final_width, int(screen_geom.width() * 0.9))
            final_height = min(final_height, int(screen_geom.height() * 0.9))
            
            # Set the final size
            self.resize(final_width, final_height)
            
            # Center on screen
            self.move(
                (screen_geom.width() - final_width) // 2,
                (screen_geom.height() - final_height) // 2
            )
            
        except Exception as e:
            # Fallback: just adjust size normally
            self.adjustSize()

    # Removed manual location addition functionality
    
    # Removed manual pandit addition functionality

    def update_prev_bahi_combo(self):
        # Called whenever location or pandit changes
        location = self.location_combo.currentText()
        pandit = self.pandit_combo.currentText()
        self.prev_bahi_combo.blockSignals(True)
        self.prev_bahi_combo.clear()
        self.prev_bahi_combo.addItem("-- Select Previous Bahi --")
        if location and pandit:
            bahi_list = fetch_bahi_by_pandit_location(pandit, location)
            for bahi_name, record_type in bahi_list:
                display = f"{bahi_name} - {record_type}" if record_type else bahi_name
                self.prev_bahi_combo.addItem(display, bahi_name)
        self.prev_bahi_combo.setEnabled(True)
        self.add_new_btn.setEnabled(True)
        # Auto-size combo box width based on longest item
        try:
            fm = QFontMetrics(self.prev_bahi_combo.font())
            max_text = ""
            for i in range(self.prev_bahi_combo.count()):
                t = self.prev_bahi_combo.itemText(i)
                if len(t) > len(max_text):
                    max_text = t
            width = fm.horizontalAdvance(max_text) + 32  # padding + arrow space
            # Set both the widget minimum width and the popup view width
            self.prev_bahi_combo.setMinimumWidth(width)
            view = self.prev_bahi_combo.view()
            if view is not None:
                view.setMinimumWidth(width + 24)
        except Exception:
            pass
        self.prev_bahi_combo.blockSignals(False)

    def on_prev_bahi_selected(self, idx):
        # If a valid previous bahi is selected, autofill the Bahi Name field
        if self.prev_bahi_combo.isEnabled():
            if idx > 0:
                bahi = self.prev_bahi_combo.itemData(idx)
                self.bahi_input.setEnabled(False)
                self.bahi_input.setText(bahi)
            else:
                self.bahi_input.clear()
                self.bahi_input.setEnabled(False)

    def on_pandit_change(self, idx):
        self.update_prev_bahi_combo()
        self.prev_bahi_combo.setEnabled(True)
        self.add_new_btn.setEnabled(True)
        # Show warning
        self.warning_label.setText(
            '<b>Notice:</b> To add a new Bahi, click "Add New" and enter the name.<br>'
            'For re-uploads, select the Bahi name from the "Previous Bahi" list.<br><br>'
            '<b>सूचना:</b> नई बही जोड़ने के लिए "Add New" पर क्लिक करें और नाम दर्ज करें।<br>'
            'री-अपलोड के लिए, "Previous Bahi" सूची से बही का नाम चुनें।'
        )
        self.warning_label.show()

    def update_pandit_combo(self, reset=False, selected=None):
        current_location = self.location_combo.currentText()
        self.pandit_combo.clear()
        self.pandit_combo.addItem('-- Select Pandit --')
        pandits = self.locations_and_pandits.get(current_location, [])
        self.pandit_combo.addItems(pandits)
        self.pandit_combo.currentIndexChanged.connect(self.on_pandit_change)
        if selected:
            idx = self.pandit_combo.findText(selected)
            if idx != -1:
                self.pandit_combo.setCurrentIndex(idx)
        elif reset and pandits:
            self.pandit_combo.setCurrentIndex(0)

    def on_location_change(self, idx):
        self.update_pandit_combo(reset=True)
        self.update_prev_bahi_combo()
    
    def on_add_new_clicked(self):
        self.prev_bahi_combo.setEnabled(False)
        self.add_new_btn.setEnabled(False)
        self.add_new_mode = True
        self.bahi_input.clear()
        self.bahi_input.setEnabled(True)
        self.bahi_input.setFocus()

    def save(self):
        location = self.location_combo.currentText()
        pandit = self.pandit_combo.currentText()
        bahi = self.bahi_input.text().strip().upper()
        if not location or not pandit or not bahi:
            QMessageBox.warning(self, "Missing Data", "Please select or enter all fields.")
            return
        try:
            # If in add new mode, always create all subfolders
            if getattr(self, 'add_new_mode', False):
                create_bahi_folder_structure(self.root_folder, location, pandit, bahi)
            else:
                # Check if a previous bahi with record_type is selected
                prev_idx = self.prev_bahi_combo.currentIndex()
                record_type = None
                if prev_idx > 0:
                    # Get record_type from display text (format: BahiName - RecordType)
                    text = self.prev_bahi_combo.currentText()
                    if ' - ' in text:
                        record_type = text.split(' - ', 1)[1].strip().upper()
                if record_type:
                    # Only create the selected record_type folder
                    import os
                    bahi_path = os.path.join(self.root_folder, location, pandit, bahi)
                    os.makedirs(os.path.join(bahi_path, record_type), exist_ok=True)
                else:
                    # Create all subfolders as usual
                    create_bahi_folder_structure(self.root_folder, location, pandit, bahi)
            QMessageBox.information(self, "Success", f"Bahi '{bahi}' created under Pandit '{pandit}' at Location '{location}'.")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create folders: {e}")

