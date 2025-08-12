import os
import json
from pathlib import Path
from dotenv import load_dotenv

ENV_FILE = str(Path.home() / ".s3sync_Purvaj" / ".env")
CONFIG_FILE = str(Path.home() / ".s3sync_config.json")

load_dotenv(ENV_FILE)


# --- Generic .env Variable Updater ---
def update_env_variable(key, value):  
    env_path = ENV_FILE
    if not os.path.exists(env_path):
        with open(env_path, "w") as f:
            f.write(f"{key}={value}\n")
    else:
        with open(env_path, "r") as f:
            lines = f.readlines()
        with open(env_path, "w") as f:
            found = False
            for line in lines:
                if line.startswith(f"{key}="):
                    f.write(f"{key}={value}\n")
                    found = True
                else:
                    f.write(line)
            if not found:
                f.write(f"{key}={value}\n")


# --- Root Folder Management ---
def get_root_folder():
    return os.getenv("ROOT_FOLDER_PATH", "").strip()


def set_root_folder(path):   
    path = str(Path(path).expanduser().resolve())
    update_env_variable("ROOT_FOLDER_PATH", path)


# --- S3 Subfolder Management ---
def set_s3_subfolder(subfolder):   
    update_env_variable("S3_SUBFOLDER", subfolder)


def get_s3_subfolder():    
    load_dotenv(ENV_FILE)  # Reload in case it changed
    return os.getenv("S3_SUBFOLDER", "").strip()


# --- App Config JSON Management ---
def load_app_config():   
    if not os.path.exists(CONFIG_FILE):
        return {}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[config] Error loading {CONFIG_FILE}: {e}")
        return {}


def save_app_config(config_data):   
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config_data, f, indent=4)
        return True
    except Exception as e:
        print(f"[config] Error saving {CONFIG_FILE}: {e}")
        return False


def get_app_config(key, default=None):    
    config = load_app_config()
    return config.get(key, default)


def set_app_config(key, value):   
    config = load_app_config()
    config[key] = value
    return save_app_config(config)


# --- Example/test usage (can be removed safely) ---
if __name__ == "__main__":
    print("Root folder (from .env):", get_root_folder())
    set_root_folder("~/TestFolder")
    print("Root folder (updated):", get_root_folder())

    set_app_config("sync_interval", 30)
    print("Sync interval (from app config):", get_app_config("sync_interval", 15))
    print("Full app config:", load_app_config())

    set_s3_subfolder("example_folder")
    print("S3 subfolder:", get_s3_subfolder())
