from pathlib import Path

from database import db, initialize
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
