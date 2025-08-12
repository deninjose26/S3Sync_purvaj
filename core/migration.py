import sqlite3
import os
from datetime import datetime
from core.sync_db import connect_db

def migrate_legacy_db(root_folder):
    """
    Migrate data from legacy pandasync.db file if it exists.
    
    Args:
        root_folder: The root folder path to determine the new DB location
    
    Returns:
        True if migration was successful, False otherwise
    """
    legacy_db_path = r"C:\Users\13926\.s3sync\pandasync.db"
    
    if not os.path.exists(legacy_db_path):
        return False
    
    try:
        print("🔍 Found legacy database, migrating data...")
        
        # Connect to legacy database
        legacy_conn = sqlite3.connect(legacy_db_path)
        legacy_cursor = legacy_conn.cursor()
        
        # Connect to new database
        new_conn = connect_db(root_folder)
        new_cursor = new_conn.cursor()
        
        # Check if synced_files table exists
        legacy_cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='synced_files'")
        table_exists = legacy_cursor.fetchone()
        
        if not table_exists:
            print("ℹ️  No synced_files table found in legacy database")
            legacy_conn.close()
            new_conn.close()
            return False
            
        # Query legacy synced_files table
        legacy_cursor.execute("SELECT local_path, file_hash FROM synced_files")
        legacy_data = legacy_cursor.fetchall()
        
        if not legacy_data:
            print("ℹ️  No data found in legacy database")
            legacy_conn.close()
            new_conn.close()
            return False
        
        print(f"📊 Found {len(legacy_data)} records to migrate")
        
        # Migrate each record
        migrated_count = 0
        for local_path, file_hash in legacy_data:
            # Get file stats
            full_path = os.path.join(root_folder, local_path)
            if os.path.exists(full_path):
                mtime = os.path.getmtime(full_path)
                synced_at = datetime.now().isoformat()
                
                # Insert into new database
                new_cursor.execute("""
                    INSERT OR IGNORE INTO synced_files (relative_path, hash, mtime, synced_at)
                    VALUES (?, ?, ?, ?)
                """, (local_path, file_hash, mtime, synced_at))
                
                if new_cursor.rowcount > 0:
                    migrated_count += 1
        
        new_conn.commit()
        legacy_conn.close()
        new_conn.close()
        
        print(f"✅ Successfully migrated {migrated_count} records")
        
        # Optionally rename legacy database to prevent re-migration
        legacy_backup = legacy_db_path + ".bak"
        if os.path.exists(legacy_db_path):
            os.rename(legacy_db_path, legacy_backup)
            print(f"🔒 Legacy database renamed to: {legacy_backup}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error during migration: {e}")
        return False
