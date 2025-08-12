import sqlite3
import os
from datetime import datetime
from hashlib import md5

APP_DATA_DIR = os.path.join(os.path.expanduser("~"), ".s3sync_Purvaj")
os.makedirs(APP_DATA_DIR, exist_ok=True)

def _sanitize(path: str) -> str:
    """Return a filesystem-safe identifier for a folder path."""
    import re
    return re.sub(r"[^A-Za-z0-9_-]", "_", path)

def get_db_path(root_folder):
    """Return full path of the sqlite DB, stored under global app data dir.

    Each *root_folder* gets its own DB file, named after a sanitized version
    of the path to avoid cluttering the scanned directory with hidden files.
    """
    safe_name = _sanitize(root_folder)[:60]  # keep it readable, trim if very long
    return os.path.join(APP_DATA_DIR, f"{safe_name}_sync_state.db")

def connect_db(root_folder):
    db_path = get_db_path(root_folder)
    conn = sqlite3.connect(db_path)
    return conn

def init_db(conn):
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS synced_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            relative_path TEXT UNIQUE,
            hash TEXT,
            mtime REAL,
            synced_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS failed_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            relative_path TEXT,
            error_msg TEXT,
            attempted_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS pending_retry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            relative_path TEXT UNIQUE,
            reason TEXT,
            attempted_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS upload_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_time TEXT,
            end_time TEXT,
            status TEXT,
            synced_count INTEGER
        )
    """)
    conn.commit()

def _normalize_rel_path(rel_path: str) -> str:
    """Return a normalised, case-insensitive key for relative paths.
    We store everything in lower-case forward-slash format so look-ups become
    case-insensitive across platforms.
    """
    return rel_path.replace("\\", "/").lower()


def get_file_hash(file_path):
    hasher = md5()
    with open(file_path, 'rb') as f:
        while chunk := f.read(8192):
            hasher.update(chunk)
    return hasher.hexdigest()

def is_file_synced(conn, rel_path, mtime, hash_val):
    c = conn.cursor()
    norm = _normalize_rel_path(rel_path)
    c.execute(
        """
        SELECT 1 FROM synced_files
        WHERE relative_path = ? AND mtime = ? AND hash = ?
        """,
        (norm, mtime, hash_val),
    )
    return c.fetchone() is not None

def mark_file_synced(conn, rel_path, mtime, hash_val):
    norm = _normalize_rel_path(rel_path)
    c = conn.cursor()
    c.execute(
        """
        INSERT OR REPLACE INTO synced_files (relative_path, hash, mtime, synced_at)
        VALUES (?, ?, ?, ?)
        """,
        (norm, hash_val, mtime, datetime.now().isoformat()),
    )
    conn.commit()

def log_failed_upload(conn, rel_path, error_msg):
    c = conn.cursor()
    c.execute("""
        INSERT INTO failed_files (relative_path, error_msg, attempted_at)
        VALUES (?, ?, ?)
    """, (rel_path, str(error_msg), datetime.now().isoformat()))
    conn.commit()

def add_to_retry_queue(conn, rel_path, reason):
    c = conn.cursor()
    c.execute("""
        INSERT OR IGNORE INTO pending_retry (relative_path, reason, added_at)
        VALUES (?, ?, ?)
    """, (rel_path, reason, datetime.now().isoformat()))
    conn.commit()
