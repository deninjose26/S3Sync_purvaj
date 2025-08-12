from PyQt5.QtWidgets import QProgressDialog, QApplication
from PyQt5.QtCore import Qt, QTimer

class LoadingHandle:
    def __init__(self, dlg: QProgressDialog):
        self.dlg = dlg
        self._closed = False

    def close(self):
        if not self._closed:
            try:
                self.dlg.reset()
                self.dlg.close()
            except Exception:
                pass
            self._closed = True


def show_loading(parent=None, text: str = "Loading...") -> LoadingHandle:
    """Show an indeterminate modal progress dialog and set busy cursor.

    Returns a handle; call handle.close() to hide.
    """
    try:
        QApplication.setOverrideCursor(Qt.WaitCursor)
    except Exception:
        pass
    dlg = QProgressDialog(text, None, 0, 0, parent)
    dlg.setWindowModality(Qt.ApplicationModal)
    dlg.setWindowTitle("Please wait")
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    dlg.setCancelButton(None)
    dlg.setMinimumDuration(0)
    dlg.setRange(0, 0)  # indeterminate
    # Ensure it shows now
    dlg.show()
    QApplication.processEvents()
    # Small timer to keep UI responsive
    QTimer.singleShot(100, lambda: None)
    return LoadingHandle(dlg)


def hide_loading(handle: LoadingHandle):
    try:
        handle.close()
    finally:
        try:
            QApplication.restoreOverrideCursor()
        except Exception:
            pass
