"""Ledger WSGI application entry point."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import parse_qs
from urllib.request import urlopen
from wsgiref.simple_server import make_server

from config.settings import DB_PATH as DEFAULT_DB_PATH
from database import db as open_db, initialize as initialize_database
from routes.auth import handle_auth
from routes.categories import handle_categories
from routes.dashboard import handle_dashboard
from routes.http import redirect, not_found
from routes.imports import handle_import
from routes.static import handle_static
from routes.transactions import (
    handle_history,
    handle_recurring_action,
    handle_recurring_history,
    handle_transaction_action,
)
from services.auth import (
    current_user as find_current_user,
    password_hash,
    password_matches,
    session,
)
from services.categories import (
    category_for,
    categorize_descriptions as categorize,
    user_category_name_set,
)
from services.transactions import (
    delete_transaction_ids,
    is_expense_transaction,
    yearly_totals,
)
from utils.dates import parse_statement_date, selected_period
from utils.formatting import cents, cookies, form, form_values, money

ROOT = Path(__file__).resolve().parent
DB_PATH = DEFAULT_DB_PATH


def db():
    """
    Return an application SQLite connection.

    :return: SQLite connection
    """
    return open_db(DB_PATH)


def initialize():
    """
    Create the database schema when the application starts.

    :return: None
    """
    initialize_database(DB_PATH)


def categorize_descriptions(descriptions, user_id=None):
    """
    Compatibility wrapper for categorization tests and routes.

    :param descriptions: List of transaction descriptions
    :param user_id: Optional user ID for categorization context
    :return: Categorized descriptions
    """
    return categorize(descriptions, user_id, db, urlopen)


def period_select_options(selected: str) -> tuple[str, str]:
    """
    Return month and year option HTML for compatibility callers.

    :param selected: The selected date in the format 'YYYY-MM'
    :return: A tuple of month and year option HTML
    """
    from datetime import datetime

    year = int(selected[:4])
    month = int(selected[5:7])
    month_options = "".join(
        f"<option value={number:02d}{' selected' if number == month else ''}>{datetime(2000,number,1).strftime('%B')}</option>"
        for number in range(1, 13)
    )
    year_options = "".join(
        f"<option value={number}{' selected' if number == year else ''}>{number}</option>"
        for number in range(2000, date.today().year + 26)
    )
    return month_options, year_options


def dashboard(user, period=None, notice=None):
    """
    Render the dashboard via the dashboard route module.

    :param user: The current user
    :param period: The selected period
    :param notice: An optional notice to display
    :return: The rendered dashboard
    """
    env = {"QUERY_STRING": ""}
    if period:
        env["QUERY_STRING"] = f"month={period}"

    def capture(status, headers):
        pass

    return handle_dashboard(env, capture, db, user, notice)[0]


def app(env, start):
    """
    Dispatch WSGI requests to focused route modules.

    :param env: WSGI environment
    :param start: WSGI start_response callable
    :return: WSGI response iterable
    """
    initialize()
    path = env["PATH_INFO"]
    method = env["REQUEST_METHOD"]

    if path.startswith("/static/"):
        return handle_static(path, start)

    user = find_current_user(env, db)
    if path == "/logout":
        start(
            "303 See Other",
            [
                ("Location", "/login"),
                (
                    "Set-Cookie",
                    "expense_session=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax",
                ),
            ],
        )
        return [b""]
    if not user and path not in ("/login", "/register"):
        return redirect(start, "/login")

    if path in ("/login", "/register"):
        return handle_auth(path, method, env, start, db)

    if path == "/" and method == "GET":
        return handle_dashboard(
            env,
            start,
            db,
            user,
            parse_qs(env.get("QUERY_STRING", "")).get("notice", [None])[0],
        )

    if path == "/transaction" and method == "POST":
        values = form(env)
        try:
            with db() as con:
                category = values["category"]
                if category not in user_category_name_set(con, user["id"]):
                    raise ValueError("Invalid category")
                con.execute(
                    """
                    INSERT INTO transactions (
                        user_id, occurred_on, description, amount_cents,
                        category, kind, source
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user["id"],
                        values["occurred_on"],
                        values["description"].strip(),
                        cents(values["amount"]),
                        category,
                        values["kind"],
                        "manual",
                    ),
                )
        except (KeyError, ValueError):
            pass
        return redirect(start, "/")

    if path == "/recurring" and method == "POST":
        values = form(env)
        try:
            day = int(values["day"])
            today = date.today()
            due = date(today.year, today.month, day)
            if due < today:
                due = date(today.year + (today.month == 12), today.month % 12 + 1, day)
            with db() as con:
                category = values["category"]
                if category not in user_category_name_set(con, user["id"]):
                    raise ValueError("Invalid category")
                con.execute(
                    """
                    INSERT INTO recurring_rules (
                        user_id, description, amount_cents, category,
                        kind, day_of_month, next_due
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user["id"],
                        values["description"].strip(),
                        cents(values["amount"]),
                        category,
                        values["kind"],
                        day,
                        due.isoformat(),
                    ),
                )
        except (KeyError, ValueError):
            pass
        return redirect(start, "/")

    if path == "/target-expense" and method == "POST":
        values = form(env)
        try:
            target_cents = max(0, round(cents(values["target"]) / 10000) * 10000)
            with db() as con:
                con.execute(
                    """
                    INSERT INTO dashboard_preferences (user_id, target_expense_cents)
                    VALUES (?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                      target_expense_cents=excluded.target_expense_cents
                    """,
                    (user["id"], target_cents),
                )
                con.commit()
            start("204 No Content", [("Cache-Control", "no-store")])
            return [b""]
        except (KeyError, ValueError):
            start("400 Bad Request", [("Content-Type", "text/plain")])
            return [b"Invalid target expense"]

    if path == "/contributions" and method == "POST":
        values = form(env)
        contribution_year_value = date.today().year
        try:
            contribution_year_value = int(values["year"])
            account = values["account"]
            operation = values["operation"]
            if account not in ("tfsa", "rrsp") or operation not in ("room", "contribution"):
                raise ValueError("Invalid contribution update")

            def signed_cents(value):
                cleaned = value.replace("$", "").replace(",", "").strip()
                return int(Decimal(cleaned) * 100)

            with db() as con:
                existing = con.execute(
                    "SELECT * FROM yearly_contributions WHERE user_id=? AND year=?",
                    (user["id"], contribution_year_value),
                ).fetchone()
                current = {
                    "tfsa_contributions_cents": existing["tfsa_contributions_cents"] if existing else 0,
                    "tfsa_room_cents": existing["tfsa_room_cents"] if existing else 0,
                    "rrsp_contributions_cents": existing["rrsp_contributions_cents"] if existing else 0,
                    "rrsp_room_cents": existing["rrsp_room_cents"] if existing else 0,
                }
                if operation == "room":
                    room = signed_cents(values["amount"])
                    if room < 0:
                        raise ValueError("Room cannot be negative")
                    current[f"{account}_room_cents"] = room
                else:
                    current[f"{account}_contributions_cents"] += signed_cents(values["amount"])

                con.execute(
                    """
                    INSERT INTO yearly_contributions
                    (user_id, year, tfsa_contributions_cents, tfsa_room_cents,
                     rrsp_contributions_cents, rrsp_room_cents)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, year) DO UPDATE SET
                      tfsa_contributions_cents=excluded.tfsa_contributions_cents,
                      tfsa_room_cents=excluded.tfsa_room_cents,
                      rrsp_contributions_cents=excluded.rrsp_contributions_cents,
                      rrsp_room_cents=excluded.rrsp_room_cents
                    """,
                    (user["id"], contribution_year_value,
                     current["tfsa_contributions_cents"], current["tfsa_room_cents"],
                     current["rrsp_contributions_cents"], current["rrsp_room_cents"]),
                )
                con.commit()
        except (KeyError, ValueError, InvalidOperation):
            pass
        return redirect(start, f"/?tab=contributions&year={contribution_year_value}")

    if path == "/import" and method == "POST":
        return handle_import(env, start, db, user, categorize_descriptions)

    if path == "/categories" and method == "GET":
        return handle_categories(path, method, env, start, db, user)

    if path.startswith("/categories/"):
        return handle_categories(path, method, env, start, db, user)

    if path == "/transactions/recurring" and method == "GET":
        return handle_recurring_history(env, start, db, user)

    if path.startswith("/recurring/"):
        return handle_recurring_action(path, method, env, start, db, user)

    if path == "/transactions/delete-selected" and method == "POST":
        return handle_transaction_action(path, method, env, start, db, user)

    if path.startswith("/transactions/"):
        return handle_transaction_action(path, method, env, start, db, user)

    if path == "/transactions":
        return handle_history(env, start, db, user)

    return not_found(start)

"""
Main application entry point.
"""
if __name__ == "__main__":
    initialize()
    print("Ledger running at http://127.0.0.1:8000")
    make_server("127.0.0.1", 8000, app).serve_forever()
