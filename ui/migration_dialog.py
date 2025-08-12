import os
import sqlite3
from datetime import datetime
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QProgressBar, QPushButton, QMessageBox)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QObject
from core.sync_db import connect_db, init_db

class MigrationWorker(QThread):
    progress_updated = pyqtSignal(int, int)
    migration_complete = pyqtSignal(int)
    migration_error = pyqtSignal(str)
    
    def __init__(self, root_folder):
        super().__init__()
        self.root_folder = root_folder
        from pathlib import Path
        self.legacy_db_path = str(Path.home() / ".s3sync" / "pandasync.db")
    
    def run(self):
        try:
            if not os.path.exists(self.legacy_db_path):
                self.migration_error.emit("Legacy database not found")
                return
            
            # Connect to legacy database
            legacy_conn = sqlite3.connect(self.legacy_db_path)
            legacy_cursor = legacy_conn.cursor()
            
            # Check if synced_files table exists
            legacy_cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='synced_files'")
            table_exists = legacy_cursor.fetchone()
            
            if not table_exists:
                self.migration_error.emit("No synced_files table found in legacy database")
                legacy_conn.close()
                return
            
            # Get total count
            legacy_cursor.execute("SELECT COUNT(*) FROM synced_files")
            total_count = legacy_cursor.fetchone()[0]
            
            if total_count == 0:
                self.migration_complete.emit(0)
                legacy_conn.close()
                return
            
            # Connect to new database
            new_conn = connect_db(self.root_folder)
            from core.sync_db import init_db
            init_db(new_conn)
            new_cursor = new_conn.cursor()
            
            # Query legacy data
            legacy_cursor.execute("SELECT local_path, file_hash FROM synced_files")
            legacy_data = legacy_cursor.fetchall()
            
            migrated_count = 0
            for i, (local_path, file_hash) in enumerate(legacy_data):
                # Build absolute path
                if os.path.isabs(local_path):
                    abs_path = local_path
                else:
                    abs_path = os.path.join(self.root_folder, local_path)

                if not os.path.isfile(abs_path):
                    # Skip if file no longer exists
                    progress = int((i + 1) / len(legacy_data) * 100)

                    continue

                # Normalised relative key (forward slashes)
                rel_key = os.path.relpath(abs_path, self.root_folder).replace("\\", "/").lower()

                mtime = os.path.getmtime(abs_path)
                synced_at = datetime.now().isoformat()

                from core.sync_db import get_file_hash
                current_hash = get_file_hash(abs_path)

                new_cursor.execute(
                    """
                    INSERT OR REPLACE INTO synced_files (relative_path, hash, mtime, synced_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (rel_key, current_hash, mtime, synced_at),
                )

                if new_cursor.rowcount > 0:
                    migrated_count += 1

                # Emit progress
                progress = int((i + 1) / len(legacy_data) * 100)
                self.progress_updated.emit(progress, migrated_count)
            
            new_conn.commit()
            legacy_conn.close()
            new_conn.close()
            
            # Safely backup legacy DB – try rename first, fallback to copy
            legacy_backup = self.legacy_db_path + ".bak"
            try:
                if os.path.exists(self.legacy_db_path):
                    os.replace(self.legacy_db_path, legacy_backup)
            except PermissionError:
                import shutil
                shutil.copy2(self.legacy_db_path, legacy_backup)
                # leave original in place if rename failed due to lock
            
            self.migration_complete.emit(migrated_count)
            
        except Exception as e:
            self.migration_error.emit(str(e))

class MigrationDialog(QDialog):
    def __init__(self, root_folder, parent=None):
        super().__init__(parent)
        self.root_folder = root_folder
        self.setWindowTitle("Database Migration")
        self.setModal(True)
        self.setFixedSize(400, 200)
        
        self.setup_ui()
        self.check_legacy_database()
    
    def setup_ui(self):
        layout = QVBoxLayout()
        
        # Title
        title = QLabel("Legacy Database Migration")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(title)
        
        # Info label
        self.info_label = QLabel("Checking for legacy database...")
        self.info_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.info_label)
        
        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)
        
        # Status label
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status_label)
        
        # Button layout
        button_layout = QHBoxLayout()

        self.action_button = QPushButton("Continue")  # text will be updated dynamically
        self.action_button.setVisible(False)
        self.action_button.clicked.connect(self.handle_action_button)

        button_layout.addStretch(1)
        button_layout.addWidget(self.action_button)
        button_layout.addStretch(1)

        layout.addLayout(button_layout)
        self.setLayout(layout)
    
    def check_legacy_database(self):
        from pathlib import Path
        legacy_db_path = str(Path.home() / ".s3sync" / "pandasync.db")
        
        if not os.path.exists(legacy_db_path):
            self.info_label.setText("No legacy database found.")
            self.action_button.setVisible(True)
            self.action_button.setText("Continue")
            return
        
        try:
            conn = sqlite3.connect(legacy_db_path)
            cursor = conn.cursor()
            
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='synced_files'")
            table_exists = cursor.fetchone()
            
            cursor.execute("SELECT COUNT(*) FROM synced_files")
            count = cursor.fetchone()[0] if table_exists else 0
            
            conn.close()
            
            if count > 0:
                self.info_label.setText(f"Found {count} records to migrate")
                self.action_button.setVisible(True)
                self.action_button.setText("Start Migration")
            else:
                self.info_label.setText("No records found to migrate")
                self.action_button.setVisible(True)
                self.action_button.setText("Continue")
                
        except Exception as e:
            self.info_label.setText(f"Error checking legacy database: {e}")
            self.action_button.setVisible(True)
            self.action_button.setText("Continue")
    
    def handle_action_button(self):
        text = self.action_button.text()
        if text == "Start Migration":
            self.start_migration()
        else:  # "Continue" after migration or when nothing to migrate / after migration done
            self.accept()
    
    def start_migration(self):
        self.worker = MigrationWorker(self.root_folder)
        self.worker.progress_updated.connect(self.update_progress)
        self.worker.migration_complete.connect(self.migration_finished)
        self.worker.migration_error.connect(self.migration_error)
        
        self.progress_bar.setVisible(True)
        self.action_button.setVisible(False)
        
        self.worker.start()
    
    def update_progress(self, progress, migrated_count):
        self.progress_bar.setValue(progress)
        self.status_label.setText(f"Migrated {migrated_count} records...")
    
    def migration_finished(self, count):
        self.status_label.setText(f"Successfully migrated {count} records")
        self.action_button.setVisible(True)
        self.action_button.setText("Continue")
    
    def migration_error(self, error):
        self.status_label.setText(f"Error: {error}")
        self.action_button.setVisible(True)
        self.action_button.setText("Continue")
