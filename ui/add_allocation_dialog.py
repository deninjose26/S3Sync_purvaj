from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox, QFormLayout
from utils.mysql_db import insert_allocation

class AddAllocationDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add New Allocation")
        self.setMinimumWidth(350)

        layout = QFormLayout()

        self.user_id_input = QLineEdit()
        self.location_input = QLineEdit()
        self.pandit_name_input = QLineEdit()
        self.vendor_id_input = QLineEdit()

        layout.addRow("User ID:", self.user_id_input)
        layout.addRow("Location:", self.location_input)
        layout.addRow("Pandit Name:", self.pandit_name_input)
        layout.addRow("Vendor ID:", self.vendor_id_input)

        self.submit_btn = QPushButton("Add Allocation")
        self.submit_btn.clicked.connect(self.handle_submit)
        layout.addRow(self.submit_btn)

        self.setLayout(layout)

    def handle_submit(self):
        user_id = self.user_id_input.text().strip()
        location = self.location_input.text().strip()
        pandit_name = self.pandit_name_input.text().strip()
        vendor_id = self.vendor_id_input.text().strip()

        if not all([user_id, location, pandit_name, vendor_id]):
            QMessageBox.warning(self, "Input Error", "All fields are required.")
            return

        try:
            insert_allocation(user_id, location, pandit_name, vendor_id)
            QMessageBox.information(self, "Success", "Allocation added successfully.")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to add allocation: {e}")
