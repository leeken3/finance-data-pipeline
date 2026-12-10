"""
Environment and application settings are stored in this file. The settings are imported by other modules and can be overridden by environment variables.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv_values():
    """Load simple KEY=VALUE entries without requiring python-dotenv."""
    dotenv_path = ROOT / ".env"
    if not dotenv_path.exists():
        return {}
    values = {}
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


_DOTENV = _load_dotenv_values()


def _setting(name, default=""):
    return os.getenv(name, _DOTENV.get(name, default))


def _setting_int(name, default):
    try:
        return int(_setting(name, str(default)))
    except ValueError:
        return default


DB_PATH = ROOT / "data" / "expense_tracker.db"
CATEGORIES = [
    "Restaurants",
    "Groceries",
    "Fitness & gym",
    "Clothing",
    "Entertainment",
    "Transport",
    "Bills",
    "Housing",
    "Health",
    "Shopping",
    "Travel",
    "Cash & transfers",
    "Income",
    "Other",
]
OLLAMA_URL = _setting("LEDGER_OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
OLLAMA_MODEL = _setting("LEDGER_OLLAMA_MODEL", "llama3.2:1b")
SMTP_HOST = _setting("LEDGER_SMTP_HOST", "")
SMTP_PORT = _setting_int("LEDGER_SMTP_PORT", 587)
SMTP_USERNAME = _setting("LEDGER_SMTP_USERNAME", "")
SMTP_PASSWORD = _setting("LEDGER_SMTP_PASSWORD", "")
SMTP_FROM = _setting("LEDGER_SMTP_FROM", SMTP_USERNAME)
RESET_PEPPER = _setting("LEDGER_RESET_PEPPER", "development-only-change-this-pepper")
