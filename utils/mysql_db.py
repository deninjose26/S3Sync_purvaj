import mysql.connector
from mysql.connector import Error, pooling
import threading
from functools import lru_cache
import os

# cache resolved column names for user_allocations
_UA_COL_USER = None
_UA_COL_VENDOR = None

# Connection pools for better performance
_main_pool = None
_qc_pool = None
_pool_lock = threading.Lock()

def _resolve_user_allocations_columns(connection):
    """Detect actual column names for user (login) and vendor in user_allocations.
    Populates module-level caches _UA_COL_USER and _UA_COL_VENDOR.
    """
    global _UA_COL_USER, _UA_COL_VENDOR
    if _UA_COL_USER and _UA_COL_VENDOR:
        return _UA_COL_USER, _UA_COL_VENDOR
    try:
        cur = connection.cursor()
        cur.execute("SHOW COLUMNS FROM user_allocations")
        cols = [row[0] for row in cur.fetchall()]
        # heuristics
        # user/login column
        candidates_user = [
            'user_id', 'login_id', 'login', 'user', 'userid', 'username', 'user_name'
        ]
        candidates_vendor = [
            'vendor_id', 'vendorid', 'vendor'
        ]
        def pick(cands):
            for c in cands:
                if c in cols:
                    return c
            # try case-insensitive
            low = {c.lower(): c for c in cols}
            for c in cands:
                if c.lower() in low:
                    return low[c.lower()]
            return None
        _UA_COL_USER = pick(candidates_user)
        _UA_COL_VENDOR = pick(candidates_vendor)
        # final fallback: guess from substrings
        if not _UA_COL_USER:
            _UA_COL_USER = next((c for c in cols if 'user' in c.lower() or 'login' in c.lower()), None)
        if not _UA_COL_VENDOR:
            _UA_COL_VENDOR = next((c for c in cols if 'vendor' in c.lower()), None)
        return _UA_COL_USER, _UA_COL_VENDOR
    finally:
        try:
            cur.close()
        except Exception:
            pass
import os
from utils.config import get_app_config

def insert_s3sync_record(Path, vendor_id, Location, Pandit_Name, Book_Name, Page_Type, File_Name, Date, Upload_Type):
    '''
    Insert a new file upload record into s3sync_table
    '''
    connection = get_db_connection()
    if not connection:
        raise Exception("Could not connect to the database.")
    try:
        cursor = connection.cursor()
        query = """
            INSERT INTO s3sync_table (Path, vendor_id, Location, Pandit_Name, Book_Name, Page_Type, File_Name, Date, Upload_Type)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        cursor.execute(query, (Path, vendor_id, Location, Pandit_Name, Book_Name, Page_Type, File_Name, Date, Upload_Type))
        connection.commit()
    except Error as e:
        raise Exception(f"Error inserting s3sync_table record: {e}")
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

@lru_cache(maxsize=1024)
def get_qc_counts_flexible_with_bahi(user_id: str, location: str, pandit: str, bahi: str, record_type: str):
    """Like get_qc_counts_flexible but includes bahi segment in the pattern.
    Tries strict prefix first; if zero, tries contains without user_id.
    """
    prefix = f"{(user_id or '').strip()}_{location}_{pandit}_{bahi}_{record_type}".strip('_')
    acc, rej = get_qc_counts_by_batch_prefix(prefix)
    if (acc or 0) + (rej or 0) > 0:
        return acc, rej
    contains = f"%_{location}_{pandit}_{bahi}_{record_type}"
    connection = get_qc_db_connection()
    if not connection:
        return 0, 0
    try:
        cursor = connection.cursor()
        query = (
            "SELECT "
            "SUM(CASE WHEN status = 'Accepted' THEN 1 ELSE 0 END) AS accepted_count, "
            "SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END) AS rejected_count "
            "FROM qc_table WHERE batch_id LIKE %s"
        )
        cursor.execute(query, (contains,))
        row = cursor.fetchone()
        return (row[0] or 0, row[1] or 0) if row else (0, 0)
    except Error as e:
        print(f"Error fetching QC counts (flex+bahi): {e}")
        return 0, 0
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

@lru_cache(maxsize=512)
def get_qc_rows_flexible_with_bahi(user_id: str, location: str, pandit: str, bahi: str, record_type: str):
    """Return rows using strict prefix, else contains without user_id; includes bahi."""
    prefix = f"{(user_id or '').strip()}_{location}_{pandit}_{bahi}_{record_type}".strip('_')
    rows = get_qc_rows_by_batch_prefix(prefix)
    if rows:
        return rows
    contains = f"%_{location}_{pandit}_{bahi}_{record_type}"
    connection = get_qc_db_connection()
    if not connection:
        return []
    try:
        cursor = connection.cursor()
        query = (
            "SELECT image_id, status, remarks, qc_date "
            "FROM qc_table WHERE batch_id LIKE %s ORDER BY qc_date DESC"
        )
        cursor.execute(query, (contains,))
        return cursor.fetchall()
    except Error as e:
        print(f"Error fetching QC rows (flex+bahi): {e}")
        return []
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

def is_rejected_in_qc(user_id: str, location: str, pandit: str, bahi: str, record_type: str, file_name: str) -> bool:
    """Return True if QC data indicates this file was rejected for the batch.

    - Looks up QC rows for the batch using flexible-with-bahi matching first.
    - Compares the provided file_name (basename) with QC image_id, case-insensitive,
      ignoring file extensions on both sides.
    """
    status = get_qc_status_for_image(user_id, location, pandit, bahi, record_type, file_name)
    return (status or "").lower() == "rejected"

def get_qc_status_for_image(user_id: str, location: str, pandit: str, bahi: str, record_type: str, file_name: str):
    """Return QC status string for the given image in the derived batch, or None if not found.

    Compares by basename without extension, case-insensitive.
    Possible returns: 'Accepted', 'Rejected', or None.
    """
    try:
        rows = get_qc_rows_flexible_with_bahi(user_id, location, pandit, bahi, record_type) or []
    except Exception:
        rows = []
    target = os.path.splitext(os.path.basename(file_name or ""))[0].strip().lower()
    if not target:
        return None
    for (image_id, status, _remarks, _qc_date) in rows:
        img = (image_id or "").strip()
        img_base = os.path.splitext(os.path.basename(img))[0].lower()
        if img_base == target:
            return status
    return None

def get_vendor_id_by_user_id(user_id: str):
    """Fetch vendor_id from the main DB user_allocations for the given user_id/login.
    Returns vendor_id as string or "" if not found.
    """
    if not user_id:
        return ""
    # Use main DB connection (not QC DB)
    connection = get_db_connection()
    if not connection:
        return ""
    try:
        cursor = connection.cursor()
        user_col, vendor_col = _resolve_user_allocations_columns(connection)
        if not user_col or not vendor_col:
            print("Error fetching vendor_id: could not detect user/vendor columns in user_allocations")
            return ""
        query = f"SELECT `{vendor_col}` FROM user_allocations WHERE `{user_col}` = %s LIMIT 1"
        cursor.execute(query, (user_id,))
        row = cursor.fetchone()
        if row and row[0] is not None:
            return str(row[0])
        # Fallback: if login id includes suffix like 3001_SOMETHING, try prefix before '_'
        if '_' in user_id:
            base = user_id.split('_')[0]
            cursor.execute(query, (base,))
            row = cursor.fetchone()
            if row and row[0] is not None:
                return str(row[0])
        return ""
    except Error as e:
        print(f"Error fetching vendor_id: {e}")
        return ""
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

def get_qc_counts_flexible(user_id: str, location: str, pandit: str, record_type: str):
    """Try strict prefix first; if zero, try contains pattern without user_id.
    Returns (accepted, rejected).
    """
    prefix = f"{(user_id or '').strip()}_{location}_{pandit}_{record_type}".strip('_')
    acc, rej = get_qc_counts_by_batch_prefix(prefix)
    if (acc or 0) + (rej or 0) > 0:
        return acc, rej
    # Fallback: ignore user id
    contains = f"%_{location}_{pandit}_{record_type}"
    connection = get_qc_db_connection()
    if not connection:
        return 0, 0
    try:
        cursor = connection.cursor()
        query = (
            "SELECT "
            "SUM(CASE WHEN status = 'Accepted' THEN 1 ELSE 0 END) AS accepted_count, "
            "SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END) AS rejected_count "
            "FROM qc_table WHERE batch_id LIKE %s"
        )
        cursor.execute(query, (contains,))
        row = cursor.fetchone()
        return (row[0] or 0, row[1] or 0) if row else (0, 0)
    except Error as e:
        print(f"Error fetching QC counts (flex): {e}")
        return 0, 0
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

def get_qc_rows_flexible(user_id: str, location: str, pandit: str, record_type: str):
    """Try strict prefix rows; if none, try contains pattern without user_id."""
    prefix = f"{(user_id or '').strip()}_{location}_{pandit}_{record_type}".strip('_')
    rows = get_qc_rows_by_batch_prefix(prefix)
    if rows:
        return rows
    contains = f"%_{location}_{pandit}_{record_type}"
    connection = get_qc_db_connection()
    if not connection:
        return []
    try:
        cursor = connection.cursor()
        query = (
            "SELECT image_id, status, remarks, qc_date "
            "FROM qc_table WHERE batch_id LIKE %s ORDER BY qc_date DESC"
        )
        cursor.execute(query, (contains,))
        return cursor.fetchall()
    except Error as e:
        print(f"Error fetching QC rows (flex): {e}")
        return []
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

@lru_cache(maxsize=1024)
def get_qc_counts_by_batch_prefix(batch_prefix: str):
    """
    Return (accepted_count, rejected_count) from qc_table where batch_id starts with batch_prefix
    """
    connection = get_qc_db_connection()
    if not connection:
        return 0, 0
    try:
        cursor = connection.cursor()
        query = (
            "SELECT "
            "SUM(CASE WHEN status = 'Accepted' THEN 1 ELSE 0 END) AS accepted_count, "
            "SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END) AS rejected_count "
            "FROM qc_table WHERE batch_id LIKE %s"
        )
        cursor.execute(query, (f"{batch_prefix}%",))
        row = cursor.fetchone()
        if row and len(row) == 2:
            return row[0] or 0, row[1] or 0
        return 0, 0
    except Error as e:
        print(f"Error fetching QC counts: {e}")
        return 0, 0
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

@lru_cache(maxsize=512)
def get_qc_rows_by_batch_prefix(batch_prefix: str):
    """
    Return detailed rows from qc_table for export. Columns: image_id, status, remarks, qc_date
    """
    connection = get_qc_db_connection()
    if not connection:
        return []
    try:
        cursor = connection.cursor()
        query = (
            "SELECT image_id, status, remarks, qc_date "
            "FROM qc_table WHERE batch_id LIKE %s ORDER BY qc_date DESC"
        )
        cursor.execute(query, (f"{batch_prefix}%",))
        return cursor.fetchall()
    except Error as e:
        print(f"Error fetching QC rows: {e}")
        return []
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

def insert_allocation(user_id, location, pandit_name, vendor_id):
    '''
    Insert a new allocation into user_allocations table
    '''
    connection = get_db_connection()
    if not connection:
        raise Exception("Could not connect to the database.")
    try:
        cursor = connection.cursor()
        query = """
            INSERT INTO user_allocations (login_id, location, pandit_name, vendor_id)
            VALUES (%s, %s, %s, %s)
        """
        cursor.execute(query, (user_id, location, pandit_name, vendor_id))
        connection.commit()
    except Error as e:
        raise Exception(f"Error inserting allocation: {e}")
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

def _get_main_pool():
    """Get or create main DB connection pool"""
    global _main_pool
    if _main_pool is None:
        with _pool_lock:
            if _main_pool is None:
                try:
                    _main_pool = pooling.MySQLConnectionPool(
                        pool_name="main_pool",
                        pool_size=5,
                        pool_reset_session=True,
                        host=os.getenv('DB_HOST', 'localhost'),
                        user=os.getenv('DB_USER', 'root'),
                        password=os.getenv('DB_PASSWORD', 'password123'),
                        database=os.getenv('DB_DATABASE', 'purvaj_qctool_s3sync'),
                        autocommit=True,
                        connect_timeout=10,
                        use_unicode=True,
                        charset='utf8mb4'
                    )
                except Error as e:
                    print(f"Error creating main DB pool: {e}")
                    _main_pool = None
    return _main_pool

def get_db_connection():
    """
    Get a connection from the main DB pool
    """
    pool = _get_main_pool()
    if pool:
        try:
            return pool.get_connection()
        except Error as e:
            print(f"Error getting connection from main pool: {e}")
    # Fallback to direct connection
    try:
        return mysql.connector.connect(
            host=os.getenv('DB_HOST', 'localhost'),
            user=os.getenv('DB_USER', 'root'),
            password=os.getenv('DB_PASSWORD', 'password123'),
            database=os.getenv('DB_DATABASE', 'purvaj_qctool_s3sync'),
            autocommit=True,
            connect_timeout=10
        )
    except Error as e:
        print(f"Error with fallback connection: {e}")
        return None

def _get_qc_pool():
    """Get or create QC DB connection pool"""
    global _qc_pool
    if _qc_pool is None:
        with _pool_lock:
            if _qc_pool is None:
                try:
                    _qc_pool = pooling.MySQLConnectionPool(
                        pool_name="qc_pool",
                        pool_size=3,
                        pool_reset_session=True,
                        host=os.getenv('QC_DB_HOST', os.getenv('DB_HOST', 'localhost')),
                        user=os.getenv('QC_DB_USER', os.getenv('DB_USER', 'root')),
                        password=os.getenv('QC_DB_PASSWORD', os.getenv('DB_PASSWORD', 'password123')),
                        database=os.getenv('QC_DB_DATABASE', 'purvajqc_db'),
                        autocommit=True,
                        connect_timeout=10,
                        use_unicode=True,
                        charset='utf8mb4'
                    )
                except Error as e:
                    print(f"Error creating QC DB pool: {e}")
                    _qc_pool = None
    return _qc_pool

def get_qc_db_connection():
    """
    Get a connection from the QC DB pool
    """
    pool = _get_qc_pool()
    if pool:
        try:
            return pool.get_connection()
        except Error as e:
            print(f"Error getting connection from QC pool: {e}")
    # Fallback to direct connection
    try:
        return mysql.connector.connect(
            host=os.getenv('QC_DB_HOST', os.getenv('DB_HOST', 'localhost')),
            user=os.getenv('QC_DB_USER', os.getenv('DB_USER', 'root')),
            password=os.getenv('QC_DB_PASSWORD', os.getenv('DB_PASSWORD', 'password123')),
            database=os.getenv('QC_DB_DATABASE', 'purvajqc_db'),
            autocommit=True,
            connect_timeout=10
        )
    except Error as e:
        print(f"Error with QC fallback connection: {e}")
        return None

def fetch_pandas_upload_entries():
    """
    Fetch all rows from pandas_upload_table in purvajqc_db
    Returns a list of (pandas_name, location) tuples
    """
    connection = get_qc_db_connection()
    if not connection:
        return []
    try:
        cursor = connection.cursor()
        query = "SELECT pandas_name, location FROM pandas_upload_table ORDER BY pandas_name, location"
        cursor.execute(query)
        results = cursor.fetchall()
        return results
    except Error as e:
        print(f"Error fetching pandas_upload_table: {e}")
        return []
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

@lru_cache(maxsize=256)
def fetch_bahi_by_pandit_location(pandit_name, location):
    """
    Fetch bahi_name and record_type from pandas_upload_table for a given pandit_name and location
    Returns a list of (bahi_name, record_type) tuples
    """
    connection = get_qc_db_connection()
    if not connection:
        return []
    try:
        cursor = connection.cursor()
        query = "SELECT bahi_name, record_type FROM pandas_upload_table WHERE pandas_name=%s AND location=%s ORDER BY bahi_name, record_type"
        cursor.execute(query, (pandit_name, location))
        results = cursor.fetchall()
        return results
    except Error as e:
        print(f"Error fetching bahi by pandit/location: {e}")
        return []
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

@lru_cache(maxsize=128)
def get_locations_and_pandits(user_id):
    """
    Fetch locations and pandits for a given user_id from the user_allocations table
    
    Returns a dictionary mapping locations to lists of pandits:
    {
        'Location1': ['Pandit1', 'Pandit2'],
        'Location2': ['PanditA']
    }
    """
    connection = get_db_connection()
    if not connection:
        return {}
    
    try:
        cursor = connection.cursor()
        query = """
        SELECT location, pandit_name 
        FROM user_allocations 
        WHERE login_id = %s
        ORDER BY location, pandit_name
        """
        cursor.execute(query, (user_id,))
        results = cursor.fetchall()
        
        locations_pandits = {}
        for location, pandit in results:
            if location not in locations_pandits:
                locations_pandits[location] = []
            locations_pandits[location].append(pandit)
        
        return locations_pandits
    except Error as e:
        print(f"Error fetching data from MySQL: {e}")
        return {}
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()

def verify_user_id(user_id):
    """
    Verify if a user_id exists in the user_allocations table
    
    Returns True if user exists, False otherwise
    """
    connection = get_db_connection()
    if not connection:
        return False
    
    try:
        cursor = connection.cursor()
        query = "SELECT COUNT(*) FROM user_allocations WHERE login_id = %s"
        cursor.execute(query, (user_id,))
        count = cursor.fetchone()[0]
        return count > 0
    except Error as e:
        print(f"Error verifying user ID in MySQL: {e}")
        return False
    finally:
        if connection.is_connected():
            cursor.close()
            connection.close()
