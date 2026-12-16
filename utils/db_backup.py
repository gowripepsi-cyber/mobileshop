import shutil
import os
import datetime
import re
from database import get_active_db_path, get_active_company, switch_company_db


def backup_db(destination_dir):
    """
    Copies the active company's sqlite db file to destination_dir with a timestamp.
    """
    db_file = get_active_db_path()
    if not os.path.exists(db_file):
        return False, "Database file does not exist."

    comp = get_active_company()
    slug = re.sub(r'[^a-zA-Z0-9]+', '_', comp.get("name", "company")).strip('_').lower() or "company"
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"{slug}_backup_{timestamp}.db"
    destination_path = os.path.join(destination_dir, backup_filename)

    try:
        shutil.copy2(db_file, destination_path)
        return True, destination_path
    except Exception as e:
        return False, str(e)


def restore_db(backup_file_path):
    """
    Validates and restores the active company's db file from backup_file_path.
    """
    import sqlite3
    import database

    if not os.path.exists(backup_file_path):
        return False, "Selected backup file does not exist."

    # Validate SQLite header and basic schema before touching active DB
    try:
        with open(backup_file_path, "rb") as f:
            hdr = f.read(16)
        if hdr != b"SQLite format 3\x00":
            return False, "Selected file is not a valid SQLite 3 database."
        conn = sqlite3.connect(f"file:{backup_file_path}?mode=ro", uri=True)
        try:
            tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        finally:
            conn.close()
        if not ("settings" in tbls or "users" in tbls):
            return False, "Selected SQLite file does not match the expected application schema."
    except Exception as ve:
        return False, f"Invalid backup database file: {ve}"

    db_file = get_active_db_path()
    temp_backup = db_file + ".tmp"
    try:
        # Release active SQLAlchemy connections / file handles before copying
        try:
            database.Session.remove()
            if database.engine is not None:
                database.engine.dispose()
        except Exception:
            pass

        # Before copy, check if destination exists and make a temp backup just in case
        if os.path.exists(db_file):
            shutil.copy2(db_file, temp_backup)

        for side_ext in ("-wal", "-shm"):
            if os.path.exists(db_file + side_ext):
                try:
                    os.remove(db_file + side_ext)
                except OSError:
                    pass

        shutil.copy2(backup_file_path, db_file)

        # Clean up temp
        if os.path.exists(temp_backup):
            os.remove(temp_backup)

        comp = get_active_company()
        switch_company_db(comp["id"])
        return True, f"Database for '{comp.get('name', 'Active Company')}' restored successfully. Please restart the application to reload changes."
    except Exception as e:
        # Rollback temp backup if copy failed
        if os.path.exists(temp_backup):
            shutil.copy2(temp_backup, db_file)
            os.remove(temp_backup)
        return False, f"Failed to restore: {e}"



def auto_backup_active_company(keep_last=10):
    """Create a timestamped SQLite backup in the active company's backup directory and prune old auto-backups."""
    import os
    import shutil
    from datetime import datetime
    from database import get_active_db_path, get_company_backups_dir

    try:
        db_path = get_active_db_path()
        if not os.path.exists(db_path):
            return False, "Active database file not found."

        backup_dir = get_company_backups_dir()
        os.makedirs(backup_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest_path = os.path.join(backup_dir, f"auto_backup_{timestamp}.db")
        shutil.copy2(db_path, dest_path)

        # Keep only the most recent `keep_last` auto backups
        if keep_last and keep_last > 0:
            auto_files = sorted(
                [
                    os.path.join(backup_dir, f)
                    for f in os.listdir(backup_dir)
                    if f.startswith("auto_backup_") and f.endswith(".db")
                ],
                key=lambda p: os.path.getmtime(p),
                reverse=True,
            )
            for old_file in auto_files[keep_last:]:
                try:
                    os.remove(old_file)
                except OSError:
                    pass
        return True, dest_path
    except Exception as e:
        return False, f"Auto-backup failed: {e}"
