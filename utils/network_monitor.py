import threading
import time
import socket


class NetworkMonitor(threading.Thread):
    def __init__(self, callback, check_interval=5):
        super().__init__(daemon=True)
        self.callback = callback  
        self.check_interval = check_interval
        self.running = True

    def run(self):
        last_status = None
        while self.running:
            status = self.check_connection()
            if status != last_status:
                self.callback(status)
                last_status = status
            time.sleep(self.check_interval)

    def check_connection(self):
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=2)
            return True
        except OSError:
            return False

    def stop(self):
        self.running = False
