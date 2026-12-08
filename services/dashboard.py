"""Dashboard and history data queries."""

from calendar import monthrange
from datetime import date
from services.finance import category_breakdown, monthly_cash_flow, totals


def period_totals(con, user_id: int, period: str) -> dict:
    """
    Get the total amounts for each transaction kind (expense, income, transfer) for a user in a given period.

    :param con: The database connection object.
    :param user_id: The ID of the user for whom to get period totals.
    :param period: The period for which to get totals.
    :return: A dictionary mapping transaction kinds to their total amounts.
    """
    start = date.fromisoformat(period + "-01")
    end = date(start.year, start.month, monthrange(start.year, start.month)[1])
    return totals(con, user_id, start, end)


def category_totals(con, user_id: int, period: str):
    """
    Get the total amounts for each category of expense transactions for a user in a given period.

    :param con: The database connection object.
    :param user_id: The ID of the user for whom to get category totals.
    :param period: The period for which to get totals.
    :return: A list of dictionaries, each containing a category and its total amount.
    """
    return con.execute(
        """
        SELECT category, SUM(amount_cents) AS total
        FROM transactions
        WHERE user_id=?
          AND kind='expense' AND transaction_type='normal'
          AND substr(occurred_on,1,7)=?
        GROUP BY category
        ORDER BY total DESC
        """,
        (user_id, period),
    ).fetchall()


def recent_transactions(con, user_id: int, period: str):
    """
    Get the most recent transactions for a user in a given period.

    :param con: The database connection object.
    :param user_id: The ID of the user for whom to get recent transactions.
    :param period: The period for which to get recent transactions.
    :return: A list of dictionaries, each containing a transaction.
    """
    return con.execute(
        """
        SELECT *
        FROM transactions
        WHERE user_id=? AND substr(occurred_on,1,7)=?
        ORDER BY occurred_on DESC, id DESC
        LIMIT 8
        """,
        (user_id, period),
    ).fetchall()


def expense_series(con, user_id: int, period: str):
    """
    Get the total expense amounts for each month up to a given period for a user.

    :param con: The database connection object.
    :param user_id: The ID of the user for whom to get expense series.
    :param period: The period up to which to get expense series.
    :return: A list of dictionaries, each containing a month and its total expense amount.
    """
    return con.execute(
        """
        SELECT substr(occurred_on,1,7) AS month,
               SUM(amount_cents) AS total
        FROM transactions
        WHERE user_id=?
          AND kind='expense' AND transaction_type='normal'
          AND occurred_on<=?
        GROUP BY month
        ORDER BY month DESC
        LIMIT 6
        """,
        (user_id, f"{period}-31"),
    ).fetchall()


def yearly_expense_series(con, user_id: int, year: str):
    """Return all twelve monthly expense totals for a selected year."""
    rows = {
        row["month"]: row["total"]
        for row in con.execute(
            """
            SELECT CAST(substr(occurred_on, 6, 2) AS INTEGER) AS month,
                   COALESCE(SUM(amount_cents), 0) AS total
            FROM transactions
            WHERE user_id=? AND kind='expense' AND transaction_type='normal' AND substr(occurred_on,1,4)=?
            GROUP BY month
            """,
            (user_id, year),
        ).fetchall()
    }
    return [{"month": f"{year}-{month:02d}", "total": rows.get(month, 0)} for month in range(1, 13)]


def yearly_category_totals(con, user_id: int, year: str):
    """Get expense totals grouped by category for a selected year."""
    return con.execute(
        """
        SELECT category, SUM(amount_cents) AS total
        FROM transactions
        WHERE user_id=? AND kind='expense' AND transaction_type='normal' AND substr(occurred_on,1,4)=?
        GROUP BY category
        ORDER BY total DESC
        """,
        (user_id, year),
    ).fetchall()


def contribution_year(con, user_id: int, year: int):
    """Return saved registered-account contribution values for a year."""
    return con.execute(
        "SELECT * FROM yearly_contributions WHERE user_id=? AND year=?",
        (user_id, year),
    ).fetchone()


def contribution_history(con, user_id: int, year: int):
    """Return contribution entries attributed to a selected tax year."""
    return con.execute(
        """
        SELECT id, occurred_on, tax_year, account, institution, amount_cents
        FROM contribution_entries
        WHERE user_id=? AND tax_year=?
        ORDER BY occurred_on DESC, id DESC
        """,
        (user_id, year),
    ).fetchall()
