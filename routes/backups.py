"""Backup and restore routes."""

import io
import shutil
import tempfile
from pathlib import Path

from routes.http import redirect
from services.backups import create_backup, validate_backup


def handle_backup(path, method, env, start, db_path, user):
    if path == "/backup/download" and method == "GET":
        backup = create_backup(db_path)
        body = backup.read_bytes()
        start("200 OK", [
            ("Content-Type", "application/octet-stream"),
            ("Content-Length", str(len(body))),
            ("Content-Disposition", 'attachment; filename="ledger-backup.db"'),
        ])
        return [body]

    if path == "/backup/restore" and method == "POST":
        length = int(env.get("CONTENT_LENGTH") or 0)
        raw = env["wsgi.input"].read(length)
        boundary = next((part.split("=", 1)[1].strip('"') for part in env.get("CONTENT_TYPE", "").split(";") if part.strip().startswith("boundary=")), "")
        if not boundary:
            return redirect(start, "/?notice=Choose a backup file first")
        chunks = raw.split(("--" + boundary).encode())
        uploaded = next((chunk.split(b"\r\n\r\n", 1)[1].rstrip(b"\r\n-") for chunk in chunks if b'name="backup"' in chunk and b"\r\n\r\n" in chunk), None)
        if not uploaded:
            return redirect(start, "/?notice=Choose a backup file first")
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".db", dir=str(db_path.parent)) as temp:
                temp.write(uploaded)
                temp_name = Path(temp.name)
            validate_backup(temp_name)
            create_backup(db_path)
            temp_name.replace(db_path)
            return redirect(start, "/?notice=Backup restored successfully")
        except (OSError, ValueError):
            return redirect(start, "/?notice=That file is not a valid Ledger backup")
        finally:
            if temp_name and temp_name.exists():
                temp_name.unlink()

    return None
