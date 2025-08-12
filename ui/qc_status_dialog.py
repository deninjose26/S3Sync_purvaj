from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QHBoxLayout, QFileDialog
from PyQt5.QtCore import Qt
import xlsxwriter
import tempfile
import os
from utils.mysql_db import (
    get_qc_counts_by_batch_prefix,
    get_qc_rows_by_batch_prefix,
    get_qc_counts_flexible,
    get_qc_rows_flexible,
    get_qc_counts_flexible_with_bahi,
    get_qc_rows_flexible_with_bahi,
)
from ui.loading import show_loading, hide_loading

class QCStatusDialog(QDialog):
    def __init__(self, parent=None, file_info=None):
        super().__init__(parent)
        self.setWindowTitle("QC Status Report")
        self.setMinimumWidth(320)
        self.file_info = file_info or {}
        # Compute counts from DB with loading indicator
        loader = show_loading(self, "Loading QC status...")
        try:
            batch_prefix = self.file_info.get('batch_prefix') or ''
            acc, rej = get_qc_counts_by_batch_prefix(batch_prefix) if batch_prefix else (0, 0)
            # If nothing by strict prefix, try flexible match
            if (acc or 0) + (rej or 0) == 0:
                uid = self.file_info.get('user_id') or ''
                loc = self.file_info.get('location') or ''
                pand = self.file_info.get('pandit') or ''
                bahi = self.file_info.get('bahi') or ''
                rtype = self.file_info.get('record_type') or ''
                # Prefer bahi-aware lookup first
                facc, frej = (0, 0)
                if bahi:
                    facc, frej = get_qc_counts_flexible_with_bahi(uid, loc, pand, bahi, rtype)
                if (facc or 0) + (frej or 0) == 0:
                    facc, frej = get_qc_counts_flexible(uid, loc, pand, rtype)
                # Prefer flexible result if it finds anything
                if (facc or 0) + (frej or 0) > 0:
                    acc, rej = facc, frej
        finally:
            hide_loading(loader)
        self.accepted_count = acc or 0
        self.rejected_count = rej or 0
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        layout.addWidget(QLabel(f"Accepted: <b>{self.accepted_count}</b>"))
        layout.addWidget(QLabel(f"Rejected: <b>{self.rejected_count}</b>"))

        btn_layout = QHBoxLayout()
        self.download_btn = QPushButton("Download Report as XLSX")
        self.download_btn.clicked.connect(self.download_report)
        btn_layout.addWidget(self.download_btn)
        btn_layout.addStretch(1)
        layout.addLayout(btn_layout)

        # Context label (small, gray): show only the Batch ID
        bp = self.file_info.get('batch_prefix') or ''
        if bp:
            hint = QLabel(f"Batch ID: {bp}")
            hint.setStyleSheet("color: #666; font-size: 10px;")
            layout.addWidget(hint)

        self.setLayout(layout)

    def download_report(self):
        # Create XLSX file in a temp location
        fd, temp_path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        workbook = xlsxwriter.Workbook(temp_path)
        worksheet = workbook.add_worksheet("QC Report")
        # Header
        headers = ["Batch ID", "Accepted", "Rejected", "Image ID", "Status", "Remarks", "QC Date"]
        for c, h in enumerate(headers):
            worksheet.write(0, c, h)
        # Summary row
        batch_prefix = self.file_info.get('batch_prefix') or ''
        worksheet.write(1, 0, batch_prefix)
        worksheet.write(1, 1, self.accepted_count)
        worksheet.write(1, 2, self.rejected_count)

        # Detail rows with loading indicator
        loader = show_loading(self, "Preparing QC report...")
        try:
            # Use same fallback strategy for detail rows
            rows = get_qc_rows_by_batch_prefix(batch_prefix) if batch_prefix else []
            if not rows:
                uid = self.file_info.get('user_id') or ''
                loc = self.file_info.get('location') or ''
                pand = self.file_info.get('pandit') or ''
                bahi = self.file_info.get('bahi') or ''
                rtype = self.file_info.get('record_type') or ''
                rows = []
                if bahi:
                    rows = get_qc_rows_flexible_with_bahi(uid, loc, pand, bahi, rtype)
                if not rows:
                    rows = get_qc_rows_flexible(uid, loc, pand, rtype)
        finally:
            hide_loading(loader)
        r = 3
        for (image_id, status, remarks, qc_date) in rows:
            worksheet.write(r, 0, '')
            worksheet.write(r, 1, '')
            worksheet.write(r, 2, '')
            worksheet.write(r, 3, image_id)
            worksheet.write(r, 4, status)
            worksheet.write(r, 5, remarks or '')
            worksheet.write(r, 6, str(qc_date))
            r += 1
        workbook.close()
        # Ask user where to save
        save_path, _ = QFileDialog.getSaveFileName(self, "Save XLSX Report", "QC_Report.xlsx", "Excel Files (*.xlsx)")
        if save_path:
            try:
                with open(temp_path, 'rb') as src, open(save_path, 'wb') as dst:
                    dst.write(src.read())
            except Exception as e:
                from PyQt5.QtWidgets import QMessageBox
                QMessageBox.critical(self, "Error", f"Failed to save report: {e}")
        os.remove(temp_path)
