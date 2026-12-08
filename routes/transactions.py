"""Transaction history, edit, and deletion routes."""

from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape
from urllib.parse import parse_qs, quote_plus

from routes.http import redirect, not_found
from services.categories import (
    remember_category,
    user_category_name_set,
    user_category_names,
)
from services.transactions import delete_transaction_ids
from templates.views import page, render_fragment, render_template
from utils.formatting import cents, form, form_values, money


def handle_transaction_action(path: str, method: str, env: dict, start, db, user):
    """
    Handle individual edit/delete routes and bulk deletion.
    """
    if path == "/transactions/delete-selected" and method == "POST":
        values = form_values(env)
        ids = [
            int(value)
            for value in values.get("transaction_ids", [])
            if value.isdigit()
        ]

        if ids:
            with db() as con:
                delete_transaction_ids(con, user["id"], ids)

        return redirect(start, "/transactions")

    parts = path.strip("/").split("/")

    if (
            len(parts) != 3
            or not parts[1].isdigit()
            or parts[2] not in ("edit", "delete")
    ):
        return not_found(start)

    transaction_id = int(parts[1])

    with db() as con:
        transaction = con.execute(
            "SELECT * FROM transactions WHERE id=? AND user_id=?",
            (transaction_id, user["id"]),
        ).fetchone()

        if not transaction:
            return not_found(start)

        if parts[2] == "delete" and method == "POST":
            con.execute(
                "DELETE FROM transactions WHERE id=? AND user_id=?",
                (transaction_id, user["id"]),
            )
            return redirect(start, "/transactions")

        if parts[2] == "edit" and method == "POST":
            values = form(env)

            try:
                # Validate every submitted field before changing either
                # the transaction or the learned merchant category.
                occurred_on = values["occurred_on"]
                description = values["description"].strip()
                amount_cents = cents(values["amount"])
                new_category = values["category"]
                kind = values["kind"]
                available_categories = user_category_name_set(con, user["id"])

                date.fromisoformat(occurred_on)

                if not description:
                    raise ValueError("Description cannot be empty")

                if new_category not in available_categories:
                    raise ValueError("Invalid category")

                if kind not in ("expense", "income"):
                    raise ValueError("Invalid transaction type")

                # Apply the transaction edit first.
                con.execute(
                    """
                    UPDATE transactions
                    SET occurred_on=?, description=?, amount_cents=?,
                        category=?, kind=?
                    WHERE id=? AND user_id=?
                    """,
                    (
                        occurred_on,
                        description,
                        amount_cents,
                        new_category,
                        kind,
                        transaction_id,
                        user["id"],
                    ),
                )

                # Only remember an explicit category correction.
                # Use the NEW description so that changing the description
                # and category together teaches the correct merchant.
                if new_category != transaction["category"]:
                    remember_category(
                        con,
                        user["id"],
                        description,
                        new_category,
                    )

            except (KeyError, ValueError):
                # Invalid submissions leave both the transaction and
                # learned category memory unchanged.
                pass

            return redirect(start, "/transactions")

    with db() as con:
        category_names = user_category_names(con, user["id"])

    categories = "".join(
        render_fragment(
            "partial_option.html",
            selected=" selected" if category == transaction["category"] else "",
            label=category,
        )
        for category in category_names
    )

    kinds = "".join(
        render_fragment(
            "partial_option_value.html",
            value=kind,
            selected=" selected" if kind == transaction["kind"] else "",
            label=kind.title(),
        )
        for kind in ("expense", "income")
    )

    body = render_template(
        "edit_transaction.html",
        occurred_on=transaction["occurred_on"],
        description=escape(transaction["description"]),
        amount=f"{transaction['amount_cents']/100:.2f}",
        kinds=kinds,
        categories=categories,
    )

    start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page("Edit transaction", body, user)]


def handle_history(env: dict, start, db, user):
    """
    Render paginated, searchable transaction history.
    """
    query = parse_qs(env.get("QUERY_STRING", ""))
    search = query.get("q", [""])[0].strip()

    try:
        page_number = int(query.get("page", ["1"])[0])
    except (TypeError, ValueError):
        page_number = 1

    page_number = max(1, page_number)
    page_size = 25

    with db() as con:
        if search:
            term = f"%{search}%"

            count = con.execute(
                """
                SELECT COUNT(*)
                FROM transactions
                WHERE user_id=?
                  AND (occurred_on LIKE ? OR description LIKE ?)
                """,
                (user["id"], term, term),
            ).fetchone()[0]

            rows = con.execute(
                """
                SELECT *
                FROM transactions
                WHERE user_id=?
                  AND (occurred_on LIKE ? OR description LIKE ?)
                ORDER BY occurred_on DESC, id DESC
                    LIMIT ? OFFSET ?
                """,
                (
                    user["id"],
                    term,
                    term,
                    page_size,
                    (page_number - 1) * page_size,
                ),
            ).fetchall()

        else:
            count = con.execute(
                "SELECT COUNT(*) FROM transactions WHERE user_id=?",
                (user["id"],),
            ).fetchone()[0]

            rows = con.execute(
                """
                SELECT *
                FROM transactions
                WHERE user_id=?
                ORDER BY occurred_on DESC, id DESC
                    LIMIT ? OFFSET ?
                """,
                (
                    user["id"],
                    page_size,
                    (page_number - 1) * page_size,
                ),
            ).fetchall()

    total_pages = max(1, (count + page_size - 1) // page_size)
    page_number = min(page_number, total_pages)

    search_param = f"&q={quote_plus(search)}" if search else ""

    body = render_template(
        "history.html",
        search_value=escape(search),
        rows=render_history_rows(rows),
        pagination=render_pagination(
            total_pages,
            page_number,
            search_param,
        ),
    )

    start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page("History", body, user)]


def handle_recurring_history(env: dict, start, db, user):
    """
    Render all automatic monthly entries for the current user.
    """
    with db() as con:
        rows = con.execute(
            """
            SELECT *
            FROM recurring_rules
            WHERE user_id=?
            ORDER BY active DESC, next_due ASC, id DESC
            """,
            (user["id"],),
        ).fetchall()

    body = render_template(
        "recurring_history.html",
        rows=render_recurring_rows(rows),
    )

    start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page("Recurring Monthly Entries", body, user)]


def handle_recurring_action(path: str, method: str, env: dict, start, db, user):
    """
    Edit or delete a recurring monthly entry.
    """
    parts = path.strip("/").split("/")

    if (
            len(parts) != 3
            or not parts[1].isdigit()
            or parts[2] not in ("edit", "delete")
    ):
        return not_found(start)

    rule_id = int(parts[1])

    with db() as con:
        rule = con.execute(
            "SELECT * FROM recurring_rules WHERE id=? AND user_id=?",
            (rule_id, user["id"]),
        ).fetchone()

        if not rule:
            return not_found(start)

        if parts[2] == "delete" and method == "POST":
            con.execute(
                "DELETE FROM recurring_rules WHERE id=? AND user_id=?",
                (rule_id, user["id"]),
            )
            return redirect(start, "/transactions/recurring")

        if parts[2] == "edit" and method == "POST":
            values = form(env)

            try:
                day = int(values["day"])
                available_categories = user_category_name_set(con, user["id"])

                if not 1 <= day <= 28:
                    raise ValueError("Day must be between 1 and 28")

                if values["category"] not in available_categories:
                    raise ValueError("Invalid category")

                if values["kind"] not in ("expense", "income"):
                    raise ValueError("Invalid transaction type")

                description = values["description"].strip()

                if not description:
                    raise ValueError("Description cannot be empty")

                amount_cents = cents(values["amount"])

                today = date.today()
                due = date(today.year, today.month, day)

                if due < today:
                    due = date(
                        today.year + (today.month == 12),
                        today.month % 12 + 1,
                        day,
                        )

                con.execute(
                    """
                    UPDATE recurring_rules
                    SET description=?, amount_cents=?, category=?, kind=?,
                        day_of_month=?, next_due=?, active=1
                    WHERE id=? AND user_id=?
                    """,
                    (
                        description,
                        amount_cents,
                        values["category"],
                        values["kind"],
                        day,
                        due.isoformat(),
                        rule_id,
                        user["id"],
                    ),
                )

            except (KeyError, ValueError):
                pass

            return redirect(start, "/transactions/recurring")

    with db() as con:
        category_names = user_category_names(con, user["id"])

    categories = "".join(
        render_fragment(
            "partial_option.html",
            selected=" selected" if category == rule["category"] else "",
            label=category,
        )
        for category in category_names
    )

    kinds = "".join(
        render_fragment(
            "partial_option_value.html",
            value=kind,
            selected=" selected" if kind == rule["kind"] else "",
            label=kind.title(),
        )
        for kind in ("expense", "income")
    )

    body = render_template(
        "edit_recurring.html",
        description=escape(rule["description"]),
        amount=f"{rule['amount_cents']/100:.2f}",
        kinds=kinds,
        categories=categories,
        day=rule["day_of_month"],
        delete_action=f"/recurring/{rule_id}/delete",
    )

    start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page("Edit Recurring Monthly Entry", body, user)]


def render_recurring_rows(rows) -> str:
    """
    Render a list of recurring rows.
    """
    if not rows:
        return render_fragment(
            "partial_empty.html",
            columns="8",
            message="No recurring monthly entries.",
        )

    return "".join(
        render_fragment(
            "partial_recurring_row.html",
            id=row["id"],
            description=escape(row["description"]),
            amount=money(row["amount_cents"]),
            kind=row["kind"],
            kind_label=row["kind"].title(),
            category=escape(row["category"]),
            day=row["day_of_month"],
            next_due=row["next_due"],
            status="Active" if row["active"] else "Paused",
        )
        for row in rows
    )


def render_history_rows(rows) -> str:
    """
    Render a list of transaction history rows.
    """
    if not rows:
        return render_fragment(
            "partial_empty.html",
            columns="7",
            message="No matching transactions.",
        )

    return "".join(
        render_fragment(
            "partial_history_row.html",
            id=row["id"],
            occurred_on=row["occurred_on"],
            description=escape(row["description"]),
            category=escape(row["category"]),
            source=escape(row["source"].replace("_", " ").title()),
            kind=row["kind"],
            amount=money(row["amount_cents"]),
        )
        for row in rows
    )


def render_pagination(total_pages: int, current_page: int, search_param: str) -> str:
    """
    Render pagination links for transaction history.
    """
    if total_pages <= 1:
        return ""

    links = "".join(
        render_fragment(
            "partial_page_link.html",
            active=" active" if number == current_page else "",
            number=number,
            search_param=search_param,
        )
        for number in range(1, total_pages + 1)
    )

    return render_fragment("partial_pagination.html", links=links)


def handle_contribution_update(env: dict, start, db, user):
    """Create contribution entries or update yearly TFSA/RRSP room values."""
    values = form(env)
    contribution_year_value = date.today().year

    try:
        contribution_year_value = int(values["year"])
        account = values["account"]
        operation = values["operation"]

        if account not in ("tfsa", "rrsp") or operation not in ("room", "contribution"):
            raise ValueError("Invalid contribution update")

        with db() as con:
            if operation == "room":
                room_cents = _signed_cents(values["amount"])
                if room_cents < 0:
                    raise ValueError("Room cannot be negative")

                _sync_yearly_contribution_totals(con, user["id"], contribution_year_value)
                con.execute(
                    f"""
                    UPDATE yearly_contributions
                    SET {account}_room_cents=?
                    WHERE user_id=? AND year=?
                    """,
                    (room_cents, user["id"], contribution_year_value),
                )
            else:
                occurred_on = values["occurred_on"]
                institution = values["institution"].strip()
                amount_cents = _signed_cents(values["amount"])
                tax_year = contribution_year_value

                occurred_date = date.fromisoformat(occurred_on)

                if not institution:
                    raise ValueError("Institution is required")

                if account == "tfsa" and occurred_date.year != tax_year:
                    raise ValueError("TFSA contribution year must match selected year")

                con.execute(
                    """
                    INSERT INTO contribution_entries (
                        user_id, account, occurred_on, tax_year, institution, amount_cents
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (user["id"], account, occurred_on, tax_year, institution, amount_cents),
                )
                _sync_yearly_contribution_totals(con, user["id"], contribution_year_value)

            con.commit()
    except (KeyError, ValueError, InvalidOperation):
        pass

    return redirect(start, f"/?tab=contributions&year={contribution_year_value}")


def handle_contribution_action(path: str, method: str, env: dict, start, db, user):
    """Edit or delete a TFSA/RRSP contribution entry."""
    parts = path.strip("/").split("/")

    if len(parts) != 3 or not parts[1].isdigit() or parts[2] not in ("edit", "delete"):
        return not_found(start)

    entry_id = int(parts[1])

    with db() as con:
        entry = con.execute(
            """
            SELECT id, account, occurred_on, tax_year, institution, amount_cents
            FROM contribution_entries
            WHERE id=? AND user_id=?
            """,
            (entry_id, user["id"]),
        ).fetchone()

        if not entry:
            return not_found(start)

        if parts[2] == "delete" and method == "POST":
        # Get the year from the entry
            year = entry["tax_year"]
            con.execute(
                "DELETE FROM contribution_entries WHERE id=? AND user_id=?",
                (entry_id, user["id"]),
            )
            _sync_yearly_contribution_totals(con, user["id"], year)
            con.commit()
            return redirect(start, f"/?tab=contributions&year={year}")

        if parts[2] == "edit" and method == "POST":
            values = form(env)

            try:
                old_tax_year = entry["tax_year"]
                tax_year = int(values["tax_year"])
                account = values["account"]
                occurred_on = values["occurred_on"]
                institution = values["institution"].strip()
                amount_cents = _signed_cents(values["amount"])

                new_date = date.fromisoformat(occurred_on)

                if account not in ("tfsa", "rrsp"):
                    raise ValueError("Invalid contribution type")

                if account == "tfsa" and new_date.year != tax_year:
                    raise ValueError("TFSA contribution year must match selected year")

                if not institution:
                    raise ValueError("Institution is required")

                con.execute(
                    """
                    UPDATE contribution_entries
                    SET account=?, occurred_on=?, tax_year=?, institution=?,
                        amount_cents=?, updated_at=CURRENT_TIMESTAMP
                    WHERE id=? AND user_id=?
                    """,
                    (
                        account,
                        occurred_on,
                        tax_year,
                        institution,
                        amount_cents,
                        entry_id,
                        user["id"],
                    ),
                )

                _sync_yearly_contribution_totals(con, user["id"], old_tax_year)

                if tax_year != old_tax_year:
                    _sync_yearly_contribution_totals(con, user["id"], tax_year)

                con.commit()
                return redirect(start, f"/?tab=contributions&year={tax_year}")
            except (KeyError, ValueError, InvalidOperation):
                pass

            return redirect(start, f"/contributions/{entry_id}/edit")

    accounts = "".join(
        render_fragment(
            "partial_option_value.html",
            value=account,
            selected=" selected" if account == entry["account"] else "",
            label=account.upper(),
        )
        for account in ("tfsa", "rrsp")
    )

    body = render_template(
        "edit_contribution.html",
        occurred_on=entry["occurred_on"],
        tax_year=entry["tax_year"],
        accounts=accounts,
        institution=escape(entry["institution"]),
        amount=f"{entry['amount_cents'] / 100:.2f}",
        delete_action=f"/contributions/{entry_id}/delete",
    )
    start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page("Edit contribution entry", body, user)]


def _signed_cents(value: str) -> int:
    cleaned = value.replace("$", "").replace(",", "").strip()
    return int(Decimal(cleaned) * 100)


def _sync_yearly_contribution_totals(con, user_id: int, year: int) -> None:
    """Recalculate and update yearly contribution totals for a user."""
    totals = {"tfsa": 0, "rrsp": 0}

    for row in con.execute(
        """
        SELECT account, COALESCE(SUM(amount_cents), 0) AS total
        FROM contribution_entries
        WHERE user_id=? AND tax_year=?
        GROUP BY account
        """,
        (user_id, year),
    ).fetchall():
        totals[row["account"]] = row["total"]

    existing = con.execute(
        """
        SELECT tfsa_room_cents, rrsp_room_cents
        FROM yearly_contributions
        WHERE user_id=? AND year=?
        """,
        (user_id, year),
    ).fetchone()

    tfsa_room = existing["tfsa_room_cents"] if existing else 0
    rrsp_room = existing["rrsp_room_cents"] if existing else 0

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
        (
            user_id,
            year,
            totals["tfsa"],
            tfsa_room,
            totals["rrsp"],
            rrsp_room,
        ),
    )
