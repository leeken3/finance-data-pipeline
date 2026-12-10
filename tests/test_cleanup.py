from pathlib import Path

import sqlite3
import io
from urllib.parse import urlencode

from database import db, initialize
from routes.backups import _uploaded_backup
from services.backups import create_backup, validate_backup
from services.finance import category_breakdown
from services.auth import password_hash, password_matches
import routes.auth as auth_routes
from services.transactions import is_expense_transaction


def test_unknown_transaction_type_accepts_negative_and_positive_purchases():
    assert is_expense_transaction("", "STARBUCKS", -6.75)
    assert is_expense_transaction("", "STARBUCKS", 6.75)


def test_explicit_credits_payments_and_refunds_are_not_expenses():
    assert not is_expense_transaction("CREDIT", "REFUND - STORE", 20)
    assert not is_expense_transaction("PAYMENT", "PAYMENT RECEIVED", -20)
    assert not is_expense_transaction("", "PAYMENT RECEIVED - THANK YOU", -20)


def test_every_database_connection_enables_foreign_keys(tmp_path):
    path = tmp_path / "ledger.db"
    initialize(path)
    with db(path) as con:
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_contribution_edit_form_contains_tax_year():
    template = Path("templates/edit_contribution.html").read_text(encoding="utf-8")
    assert 'name="tax_year"' in template


def test_multipart_backup_parser_preserves_trailing_database_bytes():
    boundary = "ledger-boundary"
    payload = b"SQLite-bytes\x00\r\n-"
    raw = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"backup\"; filename=\"ledger.db\"\r\n"
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    assert _uploaded_backup(raw, f"multipart/form-data; boundary={boundary}") == payload


def test_backup_round_trip_is_a_valid_sqlite_database(tmp_path):
    path = tmp_path / "ledger.db"
    initialize(path)
    with db(path) as con:
        con.execute("INSERT INTO users(email,password_hash) VALUES(?,?)", ("a@example.com", "hash"))
    backup = create_backup(path, tmp_path / "backups")
    validate_backup(backup)
    with sqlite3.connect(backup) as con:
        assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_category_breakdown_subtracts_refunds_from_same_category(tmp_path):
    path = tmp_path / "ledger.db"
    initialize(path)
    with db(path) as con:
        con.execute("INSERT INTO users(email,password_hash) VALUES(?,?)", ("a@example.com", "hash"))
        user_id = con.execute("SELECT id FROM users").fetchone()[0]
        values = [
            (user_id, "2026-01-01", "Purchase", 10000, "Restaurants", "expense", "manual", "normal"),
            (user_id, "2026-01-02", "Refund", 3000, "Restaurants", "income", "manual", "refund"),
        ]
        con.executemany("""INSERT INTO transactions
            (user_id,occurred_on,description,amount_cents,category,kind,source,transaction_type)
            VALUES(?,?,?,?,?,?,?,?)""", values)
        rows = category_breakdown(con, user_id, __import__("datetime").date(2026, 1, 1), __import__("datetime").date(2026, 1, 31))
        assert rows[0]["total"] == 7000


def _auth_env(values):
    body = urlencode(values).encode()
    return {"wsgi.input": io.BytesIO(body), "CONTENT_LENGTH": str(len(body))}


def test_forgot_password_requires_existing_account_before_sending(tmp_path, monkeypatch):
    path = tmp_path / "ledger.db"
    initialize(path)
    sent = []
    monkeypatch.setattr(auth_routes, "send_verification_code", lambda email, code: sent.append((email, code)))
    starts = []
    response = auth_routes.handle_auth(
        "/forgot-password", "POST", _auth_env({"step": "request", "email": "missing@example.com"}),
        lambda status, headers: starts.append((status, headers)), lambda: db(path)
    )
    assert sent == []
    assert b"If an account exists for that email" in response[0]
    assert b"No account was found" not in response[0]


def test_forgot_password_verifies_code_then_changes_password(tmp_path, monkeypatch):
    path = tmp_path / "ledger.db"
    initialize(path)
    with db(path) as con:
        con.execute("INSERT INTO users(email,password_hash) VALUES(?,?)", ("user@example.com", password_hash("oldpassword")))
    sent = []
    monkeypatch.setattr(auth_routes, "send_verification_code", lambda email, code: sent.append((email, code)))
    captured = []
    start = lambda status, headers: captured.append((status, headers))
    auth_routes.handle_auth("/forgot-password", "POST", _auth_env({"step": "request", "email": "user@example.com"}), start, lambda: db(path))
    assert sent and len(sent[0][1]) == 6
    verify_response = auth_routes.handle_auth("/forgot-password", "POST", _auth_env({"step": "verify", "email": "user@example.com", "code": sent[0][1]}), start, lambda: db(path))
    assert b"Verification complete" in verify_response[0]
    import re
    token = re.search(rb'name="token" value="([^"]+)"', verify_response[0]).group(1).decode()
    auth_routes.handle_auth("/forgot-password", "POST", _auth_env({"step": "complete", "email": "user@example.com", "token": token, "new_password": "newpassword"}), start, lambda: db(path))
    with db(path) as con:
        stored = con.execute("SELECT password_hash FROM users WHERE email=?", ("user@example.com",)).fetchone()[0]
    assert password_matches("newpassword", stored)
    assert not password_matches("oldpassword", stored)


def test_verification_is_invalidated_after_five_failed_attempts(tmp_path, monkeypatch):
    path = tmp_path / "ledger.db"
    initialize(path)
    with db(path) as con:
        con.execute("INSERT INTO users(email,password_hash) VALUES(?,?)", ("user@example.com", password_hash("oldpassword")))
    sent = []
    monkeypatch.setattr(auth_routes, "send_verification_code", lambda email, code: sent.append(code))
    start = lambda status, headers: None
    auth_routes.handle_auth("/forgot-password", "POST", _auth_env({"step": "request", "email": "user@example.com"}), start, lambda: db(path))
    for _ in range(5):
        auth_routes.handle_auth("/forgot-password", "POST", _auth_env({"step": "verify", "email": "user@example.com", "code": "000000"}), start, lambda: db(path))
    with db(path) as con:
        row = con.execute("SELECT verification_attempts, verified_at FROM password_reset_requests").fetchone()
    assert row["verification_attempts"] == 5
    assert row["verified_at"] is not None


def test_password_reset_requests_are_rate_limited(tmp_path, monkeypatch):
    path = tmp_path / "ledger.db"
    initialize(path)
    with db(path) as con:
        con.execute("INSERT INTO users(email,password_hash) VALUES(?,?)", ("user@example.com", password_hash("oldpassword")))
    sent = []
    monkeypatch.setattr(auth_routes, "send_verification_code", lambda email, code: sent.append(code))
    start = lambda status, headers: None
    for _ in range(4):
        auth_routes.handle_auth("/forgot-password", "POST", _auth_env({"step": "request", "email": "user@example.com"}), start, lambda: db(path))
    assert len(sent) == 3
