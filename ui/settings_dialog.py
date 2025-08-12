
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton, QFileDialog,
    QMessageBox, QHBoxLayout, QComboBox
)
import os

from utils.config import (
    get_root_folder, set_root_folder,
    load_app_config, save_app_config
)

class SettingsDialog(QDialog):
    def __init__(self, root_folder=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(500)
        
        self.root_folder = root_folder or get_root_folder() or os.path.expanduser("~")
        self.selected_folder = self.root_folder
       
        self.app_config = load_app_config() or {}
        self.current_sync_interval = str(self.app_config.get("sync_interval", 15))

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("<b>Root Folder:</b>"))
        self.root_label = QLabel(f"{self.root_folder}")
        self.root_label.setTextInteractionFlags(self.root_label.textInteractionFlags() | 1)
        layout.addWidget(self.root_label)

        btn_layout = QHBoxLayout()
        self.change_button = QPushButton("Change...")
        self.change_button.clicked.connect(self.choose_new_folder)
        btn_layout.addWidget(self.change_button)
        btn_layout.addStretch(1)
        layout.addLayout(btn_layout)
        
        layout.addSpacing(18)
        layout.addWidget(QLabel("<b>Sync Interval (minutes):</b>"))
        self.interval_dropdown = QComboBox()
        self.interval_dropdown.addItems(["15", "30", "60"])
        if self.current_sync_interval in ["15", "30", "60"]:
            self.interval_dropdown.setCurrentText(self.current_sync_interval)
        else:
            self.interval_dropdown.setCurrentText("15")
        layout.addWidget(self.interval_dropdown)
        
        btns = QHBoxLayout()
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.save_and_close)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        btns.addStretch(1)
        btns.addWidget(self.save_btn)
        btns.addWidget(self.cancel_btn)
        layout.addLayout(btns)

        self.setLayout(layout)

    def choose_new_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Select New Root Folder", self.selected_folder or os.path.expanduser("~")
        )
        if folder:
            if not os.path.isdir(folder):
                QMessageBox.warning(self, "Invalid Folder", "The selected folder does not exist.")
                return
            self.selected_folder = folder
            self.root_label.setText(folder)

    def save_and_close(self):
        folder = self.root_label.text().strip()
        if not folder or not os.path.isdir(folder):
            QMessageBox.warning(self, "Invalid Folder", "Please select a valid existing folder as Root Folder.")
            return
        
        if folder != get_root_folder():
            set_root_folder(folder)
            QMessageBox.information(
                self, "Saved", "Root folder updated.\nPlease restart the app for changes to take effect everywhere."
            )
        
        interval = int(self.interval_dropdown.currentText())
        config = load_app_config() or {}
        config["sync_interval"] = interval
        save_app_config(config)

        self.accept()
