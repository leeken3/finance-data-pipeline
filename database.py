"""SQLite database setup and connection helpers."""

import sqlite3
from pathlib import Path

"""
Initialize the SQLite database.
This module provides functions to create the database schema and establish a connection to the SQLite database. It ensures that the necessary tables and indexes are created if they do not already exist.

Functions:
- db(db_path: Path): Returns a SQLite connection with row access by column name.
- initialize(db_path: Path): Creates database tables and indexes if they do not exist.
"""

SCHEMA = """
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    occurred_on TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    category TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('expense','income')),
    source TEXT NOT NULL,
    import_key TEXT,
    transaction_type TEXT NOT NULL DEFAULT 'normal',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE(user_id, import_key)
);

CREATE TABLE IF NOT EXISTS learned_categories (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    merchant_key TEXT NOT NULL,
    original_description TEXT NOT NULL,
    category TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE(user_id, merchant_key)
);

CREATE TABLE IF NOT EXISTS recurring_rules (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    category TEXT NOT NULL,
    kind TEXT NOT NULL,
    day_of_month INTEGER NOT NULL CHECK(day_of_month BETWEEN 1 AND 28),
    next_due TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS yearly_contributions (
    user_id INTEGER NOT NULL,
    year INTEGER NOT NULL,
    tfsa_contributions_cents INTEGER NOT NULL DEFAULT 0,
    tfsa_room_cents INTEGER NOT NULL DEFAULT 0,
    rrsp_contributions_cents INTEGER NOT NULL DEFAULT 0,
    rrsp_room_cents INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, year),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS contribution_entries (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    account TEXT NOT NULL CHECK(account IN ('tfsa','rrsp')),
    occurred_on TEXT NOT NULL,
    tax_year INTEGER NOT NULL,
    institution TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS dashboard_preferences (
    user_id INTEGER PRIMARY KEY,
    target_expense_cents INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_categories (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    color TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE(user_id, name)
);

CREATE TABLE IF NOT EXISTS user_category_state (
    user_id INTEGER PRIMARY KEY,
    seeded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_user_categories_user
ON user_categories(user_id);

CREATE INDEX IF NOT EXISTS idx_transactions_user_date
ON transactions(user_id, occurred_on);

CREATE INDEX IF NOT EXISTS idx_learned_categories_user
ON learned_categories(user_id);

CREATE INDEX IF NOT EXISTS idx_contribution_entries_user_date
ON contribution_entries(user_id, occurred_on);

CREATE TABLE IF NOT EXISTS report_drafts (
    user_id INTEGER PRIMARY KEY,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    sections_json TEXT NOT NULL,
    report_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS password_reset_requests (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    reset_token_hash TEXT,
    reset_token_expires_at TEXT,
    verification_attempts INTEGER NOT NULL DEFAULT 0,
    verified_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_password_reset_user
ON password_reset_requests(user_id, created_at);

CREATE TABLE IF NOT EXISTS import_history (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    filename TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rows_seen INTEGER NOT NULL DEFAULT 0,
    rows_added INTEGER NOT NULL DEFAULT 0,
    rows_skipped INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('completed','failed')),
    error_message TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_import_history_user_date
ON import_history(user_id, imported_at);

"""


def db(db_path: Path):
    """
    Return a SQLite connection with row access by column name.

    :param db_path: Path to the SQLite database file
    :return: SQLite connection
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def initialize(db_path: Path) -> None:
    """Create tables and apply lightweight schema migrations."""
    with db(db_path) as con:
        con.executescript(SCHEMA)

        columns = {
            row["name"]
            for row in con.execute(
                "PRAGMA table_info(contribution_entries)"
            ).fetchall()
        }

        if "tax_year" not in columns:
            con.execute(
                "ALTER TABLE contribution_entries ADD COLUMN tax_year INTEGER"
            )
            con.execute(
                """
                UPDATE contribution_entries
                SET tax_year=CAST(substr(occurred_on, 1, 4) AS INTEGER)
                WHERE tax_year IS NULL
                """
            )

        transaction_columns = {
            row["name"]
            for row in con.execute("PRAGMA table_info(transactions)").fetchall()
        }
        if "transaction_type" not in transaction_columns:
            con.execute(
                "ALTER TABLE transactions ADD COLUMN transaction_type TEXT NOT NULL DEFAULT 'normal'"
            )

        reset_columns = {
            row["name"]
            for row in con.execute("PRAGMA table_info(password_reset_requests)").fetchall()
        }
        if "verification_attempts" not in reset_columns:
            con.execute(
                "ALTER TABLE password_reset_requests ADD COLUMN verification_attempts INTEGER NOT NULL DEFAULT 0"
            )
        if "verified_at" not in reset_columns:
            con.execute("ALTER TABLE password_reset_requests ADD COLUMN verified_at TEXT")
