
import os
from pathlib import Path

def create_bahi_folder_structure(root_folder, location, pandit, bahi_name):
    """
    Creates the full folder hierarchy:
    root_folder/
        └── Location/
            └── Pandit/
                └── BahiName/
                    ├── records/
                    ├── index/
                    └── cover/
    Returns the absolute path to the created Bahi folder.
    """
    bahi_path = os.path.join(root_folder, location, pandit, bahi_name)
    subfolders = ["RECORD", "COVER", "SUCHI"]

    for sub in subfolders:
        os.makedirs(os.path.join(bahi_path, sub), exist_ok=True)
    return os.path.abspath(bahi_path)

def get_existing_locations_and_pandits(root_folder):
    """
    Scans the root folder and returns a dictionary mapping locations to lists of pandits:
    {
        'Location1': ['Pandit1', 'Pandit2'],
        'Location2': ['PanditA']
    }
    """
    result = {}
    if not os.path.exists(root_folder):
        return result

    for location in os.listdir(root_folder):
        location_path = os.path.join(root_folder, location)
        if os.path.isdir(location_path):
            pandit_list = []
            for pandit in os.listdir(location_path):
                pandit_path = os.path.join(location_path, pandit)
                if os.path.isdir(pandit_path):
                    pandit_list.append(pandit)
            result[location] = pandit_list
    return result

def list_locations(root_folder):

    root = Path(root_folder)
    if not root.exists():
        return []
    return [f.name for f in root.iterdir() if f.is_dir()]

def list_pandits(location_folder):

    location = Path(location_folder)
    if not location.exists():
        return []
    return [f.name for f in location.iterdir() if f.is_dir()]

def list_bahis(pandit_folder):

    pandit = Path(pandit_folder)
    if not pandit.exists():
        return []
    return [f.name for f in pandit.iterdir() if f.is_dir()]

def get_bahi_subfolders(bahi_folder):

    bahi = Path(bahi_folder)
    subfolders = ["RECORD", "COVER", "SUCHI"]

    return {sub: str(bahi / sub) if (bahi / sub).exists() else None for sub in subfolders}

def is_valid_bahi_folder(bahi_folder):
    """
    Checks if the bahi_folder contains all three required subfolders: RECORD, COVER, and SUCHI.
    Returns True if all are present, else False.
    """
    bahi = Path(bahi_folder)
    subfolders = ["RECORD", "COVER", "SUCHI"]
    
    return all((bahi / sub).is_dir() for sub in subfolders)

def delete_bahi_folder(root_folder, location, pandit, bahi_name):

    bahi_path = os.path.join(root_folder, location, pandit, bahi_name)
    if os.path.exists(bahi_path) and os.path.isdir(bahi_path):
        import shutil
        shutil.rmtree(bahi_path)
        return True
    return False

def rename_bahi_folder(root_folder, location, pandit, old_bahi_name, new_bahi_name):
 
    old_path = os.path.join(root_folder, location, pandit, old_bahi_name)
    new_path = os.path.join(root_folder, location, pandit, new_bahi_name)
    if os.path.exists(old_path) and not os.path.exists(new_path):
        os.rename(old_path, new_path)
        return os.path.abspath(new_path)
    return None

def ensure_root_folder(root_folder):

    os.makedirs(root_folder, exist_ok=True)
    return os.path.abspath(root_folder)
