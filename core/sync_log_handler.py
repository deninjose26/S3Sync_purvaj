import os
import json

def get_log_path(root_folder):
    return os.path.join(root_folder, ".sync_log.json")

def load_sync_log(root_folder):
    path = get_log_path(root_folder)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_sync_log(root_folder, log):
    path = get_log_path(root_folder)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2)

def file_needs_upload(file_path, relative_key, sync_log):
    if not os.path.exists(file_path):
        return False
    mtime = os.path.getmtime(file_path)
    return str(mtime) != sync_log.get(relative_key)

def update_sync_log_entry(file_path, relative_key, sync_log):
    mtime = os.path.getmtime(file_path)
    sync_log[relative_key] = str(mtime)
