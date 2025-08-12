from PyQt5.QtCore import QThread, pyqtSignal
from datetime import datetime, timedelta
import time
import traceback
import os

from core.sync_manager import sync_root_folder, count_pending_files
from utils.config import load_app_config
from utils.network import is_connected

class AutoSyncThread(QThread):    
    error_occurred = pyqtSignal(str)                  
    sync_finished = pyqtSignal()                      
    sync_status = pyqtSignal(object)                  
    connectivity_changed = pyqtSignal(bool)           
    progress_updated = pyqtSignal(int, int, str)      
    bahi_status_updated = pyqtSignal(str, str)        

    def __init__(self, root_folder, parent=None):
        super().__init__(parent)
        self.root_folder = root_folder
        self._running = True

    def run(self):
        try:
            config = load_app_config()
            interval = config.get("sync_interval", 15)

            print(f"🚀 [AutoSyncThread] Started with interval {interval} min")

            while self._running:
                try:
                    
                    if not is_connected():
                        print("🔴 [AutoSyncThread] No internet. Waiting...")
                        self.connectivity_changed.emit(False)
                        while not is_connected() and self._running:
                            time.sleep(5)
                        if self._running:
                            print("🟢 [AutoSyncThread] Internet restored. Resuming sync.")
                            self.connectivity_changed.emit(True)

                    
                    if not os.path.exists(self.root_folder):
                        self.error_occurred.emit("Root folder does not exist.")
                        return
                    
                    print("🔁 [AutoSyncThread] Sync cycle start")

                    sync_root_folder(
                        root_folder=self.root_folder,
                        progress_callback=lambda current, total, label:
                            self.progress_updated.emit(current, total, label),
                        bahi_status_callback=lambda path, status:
                            self.bahi_status_updated.emit(path, status)
                    )

                    print("✅ [AutoSyncThread] Sync completed")
                    self.sync_finished.emit()
                    
                    next_time = (datetime.now() + timedelta(minutes=interval)).strftime("%I:%M %p")
                    pending_count = count_pending_files(self.root_folder)
                    self.sync_status.emit({
                        "last_sync": datetime.now().strftime("%d-%m-%Y %I:%M %p"),
                        "next_sync": next_time,
                        "pending": pending_count
                    })

                except Exception as e:
                    error_msg = f"❌ [AutoSyncThread] Error: {str(e)}\n{traceback.format_exc()}"
                    print(error_msg)
                    self.error_occurred.emit(error_msg)
                
                print("⏸ [AutoSyncThread] Sleeping...")
                for _ in range(interval * 60):
                    if not self._running:
                        print("🛑 [AutoSyncThread] Detected stop during sleep, breaking early")
                        return
                    time.sleep(1)

            print("🛑 [AutoSyncThread] Exiting thread loop")

        except Exception as outer_e:
            fatal_msg = f"🔥 [AutoSyncThread] Fatal error: {str(outer_e)}\n{traceback.format_exc()}"
            print(fatal_msg)
            self.error_occurred.emit(fatal_msg)

    def stop(self):
        """Ask the worker to stop and return immediately.

        We avoid calling ``wait()`` here because that blocks the GUI thread until
        the worker finishes – if it happens to be midway through an upload cycle
        the UI appears "Not Responding".  Instead we simply request the thread
        to quit; it will terminate once the current operation completes and emit
        ``finished`` naturally.
        """
        print("⛔ [AutoSyncThread] Stop requested")
        self._running = False
        # "quit()" will exit the thread's event-loop if one exists; our run()
        # method doesn’t use an event loop, but calling it is harmless and keeps
        # the semantics consistent.
        self.quit()
        # NOTE: do *not* block with wait().  Let the GUI remain responsive.
        # The MainWindow can listen for the ``finished`` signal if it needs to
        # know when the thread has actually terminated.
        print("✅ [AutoSyncThread] Stop signal sent; thread will exit shortly")

    def __del__(self):
        print("⚰️ [AutoSyncThread] __del__ called")
