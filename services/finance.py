"""Single source of truth for Ledger's financial definitions."""

from calendar import monthrange
from datetime import date


def _months(start: date, end: date):
    cursor = start.replace(day=1)
    last = end.replace(day=1)
    while cursor <= last:
        yield cursor.strftime("%Y-%m")
        if cursor.month == 12:
            cursor = cursor.replace(year=cursor.year + 1, month=1)
        else:
            cursor = cursor.replace(month=cursor.month + 1)


def totals(con, user_id: int, start: date | str, end: date | str) -> dict:
    """Return canonical income, expense, refund, transfer, net, and savings values."""
    start_text = start.isoformat() if isinstance(start, date) else str(start)
    end_text = end.isoformat() if isinstance(end, date) else str(end)
    row = con.execute(
        """
        SELECT
          COALESCE(SUM(CASE WHEN kind='income' AND transaction_type='normal' THEN amount_cents ELSE 0 END),0) income,
          COALESCE(SUM(CASE WHEN kind='expense' AND transaction_type='normal' THEN amount_cents ELSE 0 END),0) expense,
          COALESCE(SUM(CASE WHEN transaction_type='refund' THEN amount_cents ELSE 0 END),0) refunds,
          COALESCE(SUM(CASE WHEN transaction_type='transfer' THEN amount_cents ELSE 0 END),0) transfers
        FROM transactions
        WHERE user_id=? AND occurred_on BETWEEN ? AND ?
        """,
        (user_id, start_text, end_text),
    ).fetchone()
    income = row["income"]
    expense = max(0, row["expense"] - row["refunds"])
    net = income - expense
    return {
        "income": income,
        "expense": expense,
        "refunds": row["refunds"],
        "transfers": row["transfers"],
        "net": net,
        "savings_rate": round(net / income * 100, 1) if income else 0,
    }


def monthly_cash_flow(con, user_id: int, start: date, end: date):
    """Return every month in the range, including empty months as zeroes."""
    rows = con.execute(
        """
        SELECT substr(occurred_on,1,7) month,
          COALESCE(SUM(CASE WHEN kind='income' AND transaction_type='normal' THEN amount_cents ELSE 0 END),0) income,
          COALESCE(SUM(CASE WHEN kind='expense' AND transaction_type='normal' THEN amount_cents ELSE 0 END),0) expense,
          COALESCE(SUM(CASE WHEN transaction_type='refund' THEN amount_cents ELSE 0 END),0) refunds
        FROM transactions
        WHERE user_id=? AND occurred_on BETWEEN ? AND ?
        GROUP BY month ORDER BY month
        """,
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchall()
    lookup = {row["month"]: row for row in rows}
    result = []
    for month in _months(start, end):
        row = lookup.get(month)
        income = row["income"] if row else 0
        expense = max(0, (row["expense"] if row else 0) - (row["refunds"] if row else 0))
        result.append({"month": month, "income": income, "expense": expense, "net": income - expense})
    return result


def category_breakdown(con, user_id: int, start: date, end: date):
    return con.execute(
        """
        SELECT category,
          COALESCE(SUM(CASE
            WHEN kind='expense' AND transaction_type='normal' THEN amount_cents
            WHEN transaction_type='refund' THEN -amount_cents
            ELSE 0 END),0) total
        FROM transactions
        WHERE user_id=? AND (kind='expense' AND transaction_type='normal' OR transaction_type='refund')
          AND occurred_on BETWEEN ? AND ?
        GROUP BY category
        HAVING total > 0
        ORDER BY total DESC
        """,
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchall()
