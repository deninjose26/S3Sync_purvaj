import sys
import os
import warnings
# Suppress specific warnings
os.environ['QT_LOGGING_RULES'] = '*.debug=false;qt.qpa.fonts.warning=false'
warnings.filterwarnings("ignore", category=RuntimeWarning, module="PIL")
warnings.filterwarnings("ignore", category=UserWarning, module="PIL")

import traceback
from PyQt5.QtWidgets import QApplication, QDialog, QSplashScreen
from PyQt5.QtGui import QFont, QPixmap
from PyQt5.QtCore import Qt, qInstallMessageHandler, QtMsgType, QTimer
from PyQt5.QtGui import QGuiApplication

# Suppress Qt font warnings
def qt_message_handler(mode, context, message):
    if "OpenType support missing" in message or "iCCP" in message:
        return
    # Default handler for other messages
    if mode == QtMsgType.QtInfoMsg:
        print(f'Info: {message}')
    elif mode == QtMsgType.QtWarningMsg:
        print(f'Warning: {message}')
    elif mode == QtMsgType.QtCriticalMsg:
        print(f'Critical: {message}')
    elif mode == QtMsgType.QtFatalMsg:
        print(f'Fatal: {message}')

qInstallMessageHandler(qt_message_handler)

from ui.main_window import MainWindow
from ui.onboarding_wizard import OnboardingWizard
from core.settings_manager import SettingsManager
from utils.logger import get_logger

QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

logger = get_logger("MainApp")


def main():
    try:
        logger.info("Starting Purvaj S3sync Desktop Application...")

        # Set process icon for Windows taskbar (optional, for pyinstaller or advanced use)
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(u"purvaj.s3sync")
        except Exception:
            pass

        app = QApplication(sys.argv)
        # Set application icon (for Windows taskbar, window, and title)
        import os
        from PyQt5.QtGui import QIcon
        icon_path = os.path.join(os.path.dirname(__file__), "assets", "icon.ico")
        icon_path = os.path.abspath(icon_path)
        app.setWindowIcon(QIcon(icon_path))

        # (Removed) Early splash — we will show it only after legacy DB migration.
       
        screen = QGuiApplication.primaryScreen()
        dpi = screen.logicalDotsPerInch()
        scale = dpi / 96.0
        font_size = int(11 * scale)

        font = QFont()
        font.setPointSize(font_size)
        app.setFont(font)
        
        settings = SettingsManager()
        root_folder = settings.get_root_path()
        s3_subfolder = settings.get_s3_subfolder()
        
        # Check if both root folder and S3 subfolder are properly set
        if not root_folder or not s3_subfolder:
            logger.info("Root folder or S3 subfolder not configured. Launching onboarding wizard.")
            onboarding = OnboardingWizard()
            if onboarding.exec_() == OnboardingWizard.Accepted:
                # Retrieve selections directly from the wizard instance
                root_folder = onboarding.get_selected_root_folder()
                s3_folder_name = onboarding.get_s3_folder_name()

                if root_folder:
                    settings.set_root_path(root_folder)
                    logger.info(f"Root folder set to: {root_folder}")
                else:
                    logger.error("Wizard finished without a root folder. Exiting.")
                    return

                if s3_folder_name:
                    settings.set_s3_subfolder(s3_folder_name)
                    logger.info(f"S3 subfolder set to: {s3_folder_name}")
            else:
                logger.info("Onboarding cancelled. Exiting application.")
                return
        
        # Show migration dialog if legacy database exists
        from ui.migration_dialog import MigrationDialog
        migration_dialog = MigrationDialog(root_folder)
        migration_dialog.exec_()

        # --- Post-migration splash (short) ---
        splash = None
        try:
            logo_path = os.path.join(os.path.dirname(__file__), "assets", "logo.png")
            if os.path.exists(logo_path):
                pix = QPixmap(logo_path)
                # Scale down a bit for a smaller splash
                try:
                    if not pix.isNull():
                        target_w = max(160, int(pix.width() * 0.6))
                        target_h = max(120, int(pix.height() * 0.6))
                        pix = pix.scaled(target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                except Exception:
                    pass
                splash = QSplashScreen(pix)
                splash.setWindowFlag(Qt.WindowStaysOnTopHint)
                splash.show()
                app.processEvents()
        except Exception:
            splash = None
        
        logger.info(f"Launching Main Window with root folder: {root_folder}")
        main_window = MainWindow(root_folder)
        main_window.show()
        # Close splash shortly after the window appears (short timing)
        if splash:
            QTimer.singleShot(350, splash.close)
        
        sys.exit(app.exec_())

    except Exception as e:
        logger.error("An unexpected error occurred.")
        logger.error(traceback.format_exc())
        print("Unexpected error:", e)


if __name__ == "__main__":
    main()
