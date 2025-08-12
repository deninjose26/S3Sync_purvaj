import os
from dotenv import load_dotenv

class SettingsManager:    

    def __init__(self, env_path=os.path.join(os.path.expanduser("~"), ".s3sync_Purvaj", ".env")):
        self.env_path = env_path
        # Ensure parent directory exists (e.g., C:\Users\User\.s3sync_Purvaj)
        os.makedirs(os.path.dirname(self.env_path), exist_ok=True)
        self._ensure_env_file()
        load_dotenv(self.env_path, override=True)
        self._root_path = os.getenv("ROOT_FOLDER_PATH", "").strip()

    def _ensure_env_file(self):        
        if not os.path.exists(self.env_path):
            with open(self.env_path, "w") as f:
                f.write("ROOT_FOLDER_PATH=\n")
                f.write("S3_SUBFOLDER=\n")

    def get_root_path(self):       
        return self._root_path

    def set_root_path(self, path):      
        path = path.strip()
        self._update_env_variable("ROOT_FOLDER_PATH", path)
        self._root_path = path

    def get_s3_subfolder(self):       
        return os.getenv("S3_SUBFOLDER", "").strip()

    def set_s3_subfolder(self, subfolder):        
        subfolder = subfolder.strip()
        self._update_env_variable("S3_SUBFOLDER", subfolder)

    def only_rejected_reupload_mode(self) -> bool:
        """Return True if ONLY_REJECTED_REUPLOAD is enabled in env (.env)."""
        val = os.getenv("ONLY_REJECTED_REUPLOAD", "0").strip().lower()
        return val in ("1", "true", "yes", "on")

    def set_only_rejected_reupload_mode(self, enabled: bool):
        """Enable/disable ONLY_REJECTED_REUPLOAD and persist to the per-user .env."""
        self._update_env_variable("ONLY_REJECTED_REUPLOAD", "1" if enabled else "0")

    def _update_env_variable(self, key, value):       
        found = False
        value = value.strip()

        if os.path.exists(self.env_path):
            with open(self.env_path, "r") as f:
                lines = f.readlines()
        else:
            lines = []

        with open(self.env_path, "w") as f:
            for line in lines:
                if line.startswith(f"{key}="):
                    f.write(f"{key}={value}\n")
                    found = True
                else:
                    f.write(line)
            if not found:
                f.write(f"{key}={value}\n")
        
        load_dotenv(self.env_path, override=True)


#  Example usage (added here for debug, can change)
if __name__ == "__main__":
    mgr = SettingsManager()
    print("Current root path:", mgr.get_root_path())
    mgr.set_root_path(r"C:\Users\Abhilash\Documents\ScannedImages")
    print("Updated root path:", mgr.get_root_path())

    mgr.set_s3_subfolder("Kashi_Pandit_Abhilash_983")
    print("Current S3 subfolder:", mgr.get_s3_subfolder())
