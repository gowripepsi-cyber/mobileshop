import os
import sys
import builtins

# Save original import function to bypass PySide6 shibokensupport global import hook
_original_import = builtins.__import__

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

# Restore original import function
builtins.__import__ = _original_import

from database import init_db, ensure_companies_registry, Session, Setting, User, set_current_user, record_audit_log
from styles import GLOBAL_STYLE, get_theme_stylesheet
from ui.login_window import LoginWindow
from ui.main_window import MainWindow
from utils.ui_helpers import setup_global_enter_navigation


def _apply_active_theme(app):
    try:
        sess = Session()
        theme_set = sess.query(Setting).filter_by(key='theme_color').first()
        if theme_set and theme_set.value:
            app.setStyleSheet(get_theme_stylesheet(theme_set.value))
        else:
            app.setStyleSheet(GLOBAL_STYLE)
        sess.close()
    except Exception:
        app.setStyleSheet(GLOBAL_STYLE)


def main():
    # Ensure current working directory is the application directory when running as an executable
    if getattr(sys, 'frozen', False):
        os.chdir(os.path.dirname(sys.executable))

    # 1. Run GUI App
    app = QApplication(sys.argv)
    setup_global_enter_navigation(app)
    
    # Set application icon (supports PyInstaller onefile temp dir and local dev)
    icon_path = os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))), "icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Apply modern custom stylesheet globally
    app.setStyleSheet(GLOBAL_STYLE)

    # 2. Offline Licensing and Activation Checks
    from licensing import manager
    from licensing.ui_activation import TrialStatusDialog, ActivationDialog
    from PySide6.QtWidgets import QDialog

    lic_status = manager.check_license_status()
    status = lic_status["status"]

    if status == "tampered":
        # System blocked due to date rollback or file tampering
        dlg = ActivationDialog(is_blocked=True, block_msg=lic_status["message"])
        dlg.exec()
        sys.exit(0)
    elif status in ("expired", "unactivated"):
        # Activation required
        dlg = ActivationDialog(is_blocked=False, block_msg=lic_status["message"])
        if dlg.exec() != QDialog.Accepted:
            sys.exit(0)
    elif status == "trial":
        # Active trial - show remaining days warning
        days = lic_status["days_remaining"]
        dlg = TrialStatusDialog(days_remaining=days)
        if dlg.exec() != QDialog.Accepted:
            sys.exit(0)
    elif status == "active":
        # Permanently activated - proceed quietly
        pass

    # 3. Initialize Company Registry & Active DB Schema/Seeds
    ensure_companies_registry()
    init_db()

    # 4. Session loop supporting Login, Log Out, and Live Company Switching
    next_mode = "login"
    user_data = None
    while True:
        _apply_active_theme(app)
        if next_mode == "login" or user_data is None:
            login = LoginWindow()
            if login.exec() != LoginWindow.Accepted:
                sys.exit(0)
            user_data = login.user_data
            _apply_active_theme(app)

        try:
            window = MainWindow(user_data=user_data)
            window.showMaximized()
            app.exec()
        except Exception as e:
            import traceback
            traceback.print_exc()
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(None, "Application Startup Error", f"An unexpected error occurred while loading the main window:\n\n{e}")
            sys.exit(1)

        relaunch_mode = getattr(window, '_relaunch_mode', None)
        if relaunch_mode == "switch_company":
            # Seamless switch if current Administrator user exists in target company DB
            matched_user = None
            if user_data and user_data.get("role") == "Administrator":
                sess = Session()
                try:
                    u = sess.query(User).filter_by(username=user_data["username"], is_active=True).first()
                    if u and u.role == "Administrator":
                        matched_user = {
                            "id": u.id,
                            "username": u.username,
                            "full_name": u.full_name or u.username,
                            "role": u.role,
                            "permissions": u.get_permissions(),
                        }
                        try:
                            record_audit_log(
                                sess,
                                action="SWITCH_COMPANY",
                                entity_type="Company",
                                summary=f"Administrator switched into company database as '{u.username}'",
                                username=u.username,
                                user_id=u.id,
                            )
                            sess.commit()
                        except Exception:
                            sess.rollback()
                finally:
                    sess.close()
            if matched_user:
                user_data = matched_user
                set_current_user(matched_user["username"], matched_user["id"])
                next_mode = "switch_company"
            else:
                user_data = None
                set_current_user(None, None)
                next_mode = "login"
            continue
        elif relaunch_mode == "login":
            user_data = None
            set_current_user(None, None)
            next_mode = "login"
            continue
        else:
            if not getattr(window, '_skip_exit_backup', False):
                try:
                    sess = Session()
                    auto_bk = sess.query(Setting).filter_by(key='auto_backup_on_exit').first()
                    enabled = (auto_bk.value or 'true').lower() == 'true' if auto_bk else True
                    sess.close()
                    if enabled:
                        from utils.db_backup import auto_backup_active_company
                        auto_backup_active_company(keep_last=10)
                except Exception:
                    pass
            sys.exit(0)

if __name__ == "__main__":
    main()
