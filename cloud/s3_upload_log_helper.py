from utils.mysql_db import insert_s3sync_record
from datetime import datetime
import os

def parse_s3_path(s3_path):
    # Example s3_path: user_id/location/pandit/book/page_type/file_name
    # Returns dict with keys: vendor_id, Location, Pandit_Name, Book_Name, Page_Type, File_Name
    # You may need to adjust this logic if your S3 structure is different.
    parts = s3_path.strip('/').split('/')
    # Defensive: ensure enough parts
    while len(parts) < 6:
        parts.append('')
    return {
        'vendor_id': parts[0],
        'Location': parts[1],
        'Pandit_Name': parts[2],
        'Book_Name': parts[3],
        'Page_Type': parts[4],
        'File_Name': parts[5]
    }

def log_s3_upload(s3_path, upload_type="fresh"):
    fields = parse_s3_path(s3_path)
    insert_s3sync_record(
        Path=s3_path,
        vendor_id=fields['vendor_id'],
        Location=fields['Location'],
        Pandit_Name=fields['Pandit_Name'],
        Book_Name=fields['Book_Name'],
        Page_Type=fields['Page_Type'],
        File_Name=fields['File_Name'],
        Date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        Upload_Type=upload_type
    )
