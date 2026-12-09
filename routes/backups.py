"""Backup and restore routes."""

import tempfile
from pathlib import Path

from routes.http import redirect
from services.backups import MAX_BACKUP_SIZE, create_backup, validate_backup


def _is_local_request(env):
    # Full-database backups are intentionally a local-installation feature.
    # A hosted deployment can opt in explicitly at its reverse-proxy layer.
    return env.get("REMOTE_ADDR", "127.0.0.1") in {"127.0.0.1", "::1", "localhost"}


def _uploaded_backup(raw: bytes, content_type: str) -> bytes | None:
    """Extract one multipart file without lossy rstrip-based boundary handling."""
    boundary = next(
        (part.split("=", 1)[1].strip('"') for part in content_type.split(";")
         if part.strip().lower().startswith("boundary=")),
        "",
    )
    if not boundary:
        return None
    marker = b"--" + boundary.encode("ascii")
    for part in raw.split(marker)[1:]:
        if part.startswith(b"--"):
            break
        if part.startswith(b"\r\n"):
            part = part[2:]
        elif part.startswith(b"\n"):
            part = part[1:]
        separator = b"\r\n\r\n"
        if separator not in part:
            separator = b"\n\n"
        headers, separator, payload = part.partition(separator)
        if not separator or b'name="backup"' not in headers:
            continue
        # The delimiter starts after exactly one line ending belonging to the
        # multipart part. Remove only that delimiter prefix, never arbitrary DB bytes.
        if payload.endswith(b"\r\n"):
            payload = payload[:-2]
        elif payload.endswith(b"\n"):
            payload = payload[:-1]
        return payload
    return None


def handle_backup(path, method, env, start, db_path, user):
    if not _is_local_request(env):
        return redirect(start, "/?notice=Full database backups are available only from the Ledger computer")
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
        if length > MAX_BACKUP_SIZE + 1024 * 1024:
            return redirect(start, "/?notice=Backup file is too large")
        raw = env["wsgi.input"].read(length)
        uploaded = _uploaded_backup(raw, env.get("CONTENT_TYPE", ""))
        if not uploaded:
            return redirect(start, "/?notice=Choose a backup file first")
        if len(uploaded) > MAX_BACKUP_SIZE:
            return redirect(start, "/?notice=Backup file is too large")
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
