import os
from PyQt5.QtWidgets import QDialog, QVBoxLayout, QTextEdit

class LogDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sync Logs")
        self.setMinimumSize(700, 500)
        
        layout = QVBoxLayout()
        self.log_viewer = QTextEdit()
        self.log_viewer.setReadOnly(True)
        self.log_viewer.setLineWrapMode(QTextEdit.NoWrap)
        
        self.load_log_file()
        
        layout.addWidget(self.log_viewer)
        self.setLayout(layout)

    def load_log_file(self):
        # Same path used by utils.logger.get_logger()
        log_path = os.path.join(os.path.expanduser("~"), ".s3sync_Purvaj", "app.log")
        if os.path.exists(log_path):
            try:
                with open(log_path, "r", encoding="utf-8") as file:
                    log_content = file.read()
                    self.log_viewer.setText(log_content)
            except Exception as e:
                self.log_viewer.setText(f"⚠️ Error reading log file:\n{str(e)}")
        else:
            self.log_viewer.setText("🚫 No log file found.")
