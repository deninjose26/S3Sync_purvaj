from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QFileDialog,
    QMessageBox,
    QLineEdit,
    QComboBox,
)
from cloud.s3_handler import get_s3_folders
from utils.config import set_root_folder, set_s3_subfolder
from utils.mysql_db import verify_user_id, get_locations_and_pandits


class OnboardingWizard(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Welcome to Purvaj S3sync")
        self.setMinimumWidth(400)

        self.selected_path = ""
        self.s3_folder_name = ""

        layout = QVBoxLayout()

        # Input field for user code
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("Enter your user ID (e.g. KAMAL_5001)")
        layout.addWidget(QLabel("Enter your user ID:"))
        layout.addWidget(self.code_input)

        # Location/pandit selection removed as per new workflow

        # Button to verify code and choose folder
        self.verify_button = QPushButton("Verify User and Select Local Root")
        self.verify_button.clicked.connect(self.verify_and_choose_folder)
        layout.addWidget(self.verify_button)

        self.setLayout(layout)

    def verify_and_choose_folder(self):
        user_id = self.code_input.text().strip()

        if not user_id:
            QMessageBox.warning(
                self, "Invalid User ID", "User ID cannot be empty."
            )
            return

        # Verify user ID against MySQL database
        if not verify_user_id(user_id):
            QMessageBox.warning(
                self,
                "User Not Found",
                f"No allocation found for user ID '{user_id}'. Please check your entry.",
            )
            return

        # Enforce S3 folder existence for user ID
        s3_folders = get_s3_folders()
        if user_id not in s3_folders:
            QMessageBox.warning(
                self,
                "S3 Folder Not Found",
                f"No folder in S3 named '{user_id}'. Please check your entry or contact admin."
            )
            return

        # Ask user to choose root folder
        folder_path = QFileDialog.getExistingDirectory(self, "Select Root Folder")
        if folder_path:
            self.selected_path = folder_path
            set_root_folder(folder_path)  # Save to .env
            
            # Set the S3 subfolder to user_id
            s3_subfolder = user_id
            set_s3_subfolder(s3_subfolder)
            self.s3_folder_name = s3_subfolder
            QMessageBox.information(
                self,
                "Setup Complete",
                f"✅ User verified: {user_id}\n📁 Local folder set to:\n{folder_path}",
            )
            self.accept()
        else:
            QMessageBox.warning(
                self, "No Folder Selected", "You must select a folder to proceed."
            )

    def get_selected_root_folder(self):
        return self.selected_path

    def get_s3_folder_name(self):
        return self.s3_folder_name
