import socket
import logging


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

def is_connected(host="8.8.8.8", port=53, timeout=3):
    try:
        socket.setdefaulttimeout(timeout)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.connect((host, port))
        return True
    except socket.error as e:
        logger.debug(f"Network check failed: {e}")
        return False
