"""Reporting-period queries shared by the Reports tab and PDF export."""

from calendar import monthrange
from datetime import date, timedelta
from services.finance import category_breakdown, monthly_cash_flow, totals


SECTION_LABELS = {
    "summary": "Income And Expense Summary",
    "cash_flow": "Monthly Cash Flow",
    "categories": "Category Breakdown",
    "recurring": "Recurring Expenses",
    "contributions": "TFSA / RRSP Contributions",
}


def period_bounds(selection, start_value=None, end_value=None, today=None):
    today = today or date.today()
    if selection == "last_month":
        first = today.replace(day=1) - timedelta(days=1)
        return first.replace(day=1), first
    if selection == "year_to_date":
        return today.replace(month=1, day=1), today
    if selection == "last_year":
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if selection == "custom":
        try:
            start = date.fromisoformat(start_value or "")
            end = date.fromisoformat(end_value or "")
            if start <= end:
                return start, end
        except ValueError:
            pass
    return today.replace(day=1), today


def report_data(con, user_id, start, end):
    start_text, end_text = start.isoformat(), end.isoformat()
    summary = totals(con, user_id, start, end)
    monthly = monthly_cash_flow(con, user_id, start, end)
    categories = category_breakdown(con, user_id, start, end)
    recurring = con.execute(
        """SELECT description, category, amount_cents, kind, day_of_month
           FROM recurring_rules WHERE user_id=? AND active=1 AND kind='expense'
           ORDER BY amount_cents DESC""", (user_id,)).fetchall()
    # Cash activity follows the actual deposit date. This is what powers the
    # month-to-month contribution chart for the selected reporting period.
    contributions = con.execute(
        """SELECT account, COALESCE(SUM(amount_cents),0) total FROM contribution_entries
           WHERE user_id=? AND occurred_on BETWEEN ? AND ? GROUP BY account ORDER BY account""",
        (user_id, start_text, end_text)).fetchall()
    contribution_month_rows = con.execute(
        """SELECT substr(occurred_on,1,7) month, account, COALESCE(SUM(amount_cents),0) total
           FROM contribution_entries WHERE user_id=? AND occurred_on BETWEEN ? AND ?
           GROUP BY month, account ORDER BY month, account""", (user_id, start_text, end_text)).fetchall()
    contribution_lookup = {(row["month"], row["account"]): row["total"] for row in contribution_month_rows}
    months = []
    cursor = start.replace(day=1)
    last = end.replace(day=1)
    while cursor <= last:
        months.append(cursor.strftime("%Y-%m"))
        cursor = cursor.replace(year=cursor.year + (cursor.month == 12), month=1 if cursor.month == 12 else cursor.month + 1)
    # Tax-year attribution is intentionally separate: an RRSP deposit made in
    # the first 60 days of a later calendar year can belong to the prior tax year.
    tax_year_contributions = con.execute(
        """SELECT tax_year, account, COALESCE(SUM(amount_cents),0) total
           FROM contribution_entries
           WHERE user_id=? AND tax_year BETWEEN ? AND ?
           GROUP BY tax_year, account ORDER BY tax_year, account""",
        (user_id, start.year, end.year),
    ).fetchall()
    contribution_room_rows = con.execute(
        """SELECT year, tfsa_room_cents, rrsp_room_cents
           FROM yearly_contributions
           WHERE user_id=? AND year BETWEEN ? AND ? ORDER BY year""",
        (user_id, start.year, end.year),
    ).fetchall()
    contribution_room = con.execute(
        """SELECT tfsa_room_cents, rrsp_room_cents FROM yearly_contributions
           WHERE user_id=? AND year=?""", (user_id, end.year)).fetchone()
    category_colors = {
        row["name"]: row["color"]
        for row in con.execute(
            "SELECT name, color FROM user_categories WHERE user_id=?", (user_id,)
        ).fetchall()
    }
    return {"start": start_text, "end": end_text, **summary,
            "monthly": monthly,
            "categories": [dict(row) for row in categories], "recurring": [dict(row) for row in recurring],
            "contributions": [dict(row) for row in contributions],
            "tax_year_contributions": [dict(row) for row in tax_year_contributions],
            "contribution_room_by_year": [dict(row) for row in contribution_room_rows],
            "contribution_monthly": [{"month": month, "tfsa": contribution_lookup.get((month, "tfsa"), 0), "rrsp": contribution_lookup.get((month, "rrsp"), 0)} for month in months],
            "contribution_room": {"tfsa": contribution_room["tfsa_room_cents"] if contribution_room else 0, "rrsp": contribution_room["rrsp_room_cents"] if contribution_room else 0},
            "contribution_room_year": end.year,
            "category_colors": category_colors}
