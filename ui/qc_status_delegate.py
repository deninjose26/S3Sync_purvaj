from PyQt5.QtWidgets import QStyledItemDelegate, QPushButton, QApplication, QStyle
from PyQt5.QtCore import Qt, QRect, pyqtSignal
from PyQt5.QtGui import QMouseEvent
from ui.qc_status_dialog import QCStatusDialog

class QCStatusDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent

    def paint(self, painter, option, index):
        # Only show button for COVER, RECORD, SUCHI (INDEX) rows
        model = index.model()
        file_name = model.data(model.index(index.row(), 0), Qt.DisplayRole)
        name_upper = str(file_name).strip().upper()
        print(f"QC Delegate paint: row {index.row()} name '{file_name}' (upper: '{name_upper}')")  # DEBUG
        show_button = any(key in name_upper for key in ("COVER", "RECORD", "SUCHI", "INDEX"))
        if show_button:
            if option.state & QStyle.State_Enabled:
                button = QPushButton("View Status")
                button.resize(option.rect.size())
                painter.save()
                painter.translate(option.rect.topLeft())
                button.render(painter)
                painter.restore()
            else:
                super().paint(painter, option, index)
        else:
            # Draw nothing for other rows
            pass

    def editorEvent(self, event, model, option, index):
        file_name = model.data(model.index(index.row(), 0), Qt.DisplayRole)
        name_upper = str(file_name).strip().upper()
        show_button = any(key in name_upper for key in ("COVER", "RECORD", "SUCHI", "INDEX"))
        if not show_button:
            return False
        if event.type() == QMouseEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            # Only respond to click on the button
            if option.rect.contains(event.pos()):
                # Gather file info for dialog (placeholder)
                file_info = {'name': file_name}
                dlg = QCStatusDialog(self.parent, file_info=file_info)
                dlg.exec_()
                return True
        return False
