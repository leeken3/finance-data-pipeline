"""Regression tests for learned merchant category memory."""

import io

import app
from services.categories import (
    normalize_merchant_key,
    remember_category,
)


def create_user(con, email):
    """Create a test user and return its ID."""
    return con.execute(
        "INSERT INTO users(email,password_hash) VALUES(?,?)",
        (email, "hash"),
    ).lastrowid


def test_merchant_normalization_handles_store_numbers_and_locations():
    """Different transaction descriptions for one merchant share a key."""
    first = normalize_merchant_key("STARBUCKS #12345 BURNABY BC")
    second = normalize_merchant_key("STARBUCKS STORE 9876 VANCOUVER BC")

    assert first == "starbucks"
    assert second == "starbucks"


def test_merchant_normalization_removes_payment_prefixes():
    first = normalize_merchant_key(
        "VISA DEBIT PURCHASE STARBUCKS #12345 BURNABY BC"
    )
    second = normalize_merchant_key(
        "PURCHASE STARBUCKS STORE 9876 VANCOUVER BC"
    )

    assert first == second == "starbucks"


def test_learned_merchant_category_matches_description_variations(
        tmp_path, monkeypatch
):
    """A correction should apply to later variations of the same merchant."""
    monkeypatch.setattr(app, "DB_PATH", tmp_path / "ledger.db")
    app.initialize()

    with app.db() as con:
        user_id = create_user(con, "merchant@example.com")

        # Starbucks normally maps to Restaurants. This explicit correction
        # demonstrates that the learned category overrides the built-in rule.
        remember_category(
            con,
            user_id,
            "STARBUCKS #12345 BURNABY BC",
            "Bills",
        )

    assert app.categorize_descriptions(
        ["STARBUCKS STORE 9876 VANCOUVER BC"],
        user_id,
    ) == ["Bills"]


def test_learned_merchant_categories_are_user_specific(
        tmp_path, monkeypatch
):
    """One user's learned category must not affect another user."""
    monkeypatch.setattr(app, "DB_PATH", tmp_path / "ledger.db")
    app.initialize()

    with app.db() as con:
        first_user = create_user(con, "first@example.com")
        second_user = create_user(con, "second@example.com")

        remember_category(
            con,
            first_user,
            "STARBUCKS #12345 BURNABY BC",
            "Bills",
        )

    description = "STARBUCKS STORE 9876 VANCOUVER BC"

    assert app.categorize_descriptions(
        [description],
        first_user,
    ) == ["Bills"]

    assert app.categorize_descriptions(
        [description],
        second_user,
    ) == ["Restaurants"]


def test_unrelated_merchants_do_not_share_learned_categories(
        tmp_path, monkeypatch
):
    """Learning one merchant must not change another merchant's category."""
    monkeypatch.setattr(app, "DB_PATH", tmp_path / "ledger.db")
    app.initialize()

    with app.db() as con:
        user_id = create_user(con, "unrelated@example.com")

        remember_category(
            con,
            user_id,
            "STARBUCKS #12345 BURNABY BC",
            "Bills",
        )

    assert app.categorize_descriptions(
        ["TIM HORTONS #9876 VANCOUVER BC"],
        user_id,
    ) == ["Restaurants"]


def test_manual_edit_learns_the_new_description(
        tmp_path, monkeypatch
):
    """When both description and category change, learn the new merchant."""
    monkeypatch.setattr(app, "DB_PATH", tmp_path / "ledger.db")
    app.initialize()

    with app.db() as con:
        user_id = create_user(con, "edit@example.com")

        transaction_id = con.execute(
            """
            INSERT INTO transactions(
                user_id, occurred_on, description, amount_cents,
                category, kind, source
            )
            VALUES(?,?,?,?,?,?,?)
            """,
            (
                user_id,
                "2026-11-01",
                "OLD MERCHANT",
                11722,
                "Other",
                "expense",
                "card import",
            ),
        ).lastrowid

        token = app.session(con, user_id)

    payload = (
        "occurred_on=2026-11-01"
        "&description=STARBUCKS+STORE+9876+VANCOUVER+BC"
        "&amount=117.22"
        "&category=Bills"
        "&kind=expense"
    ).encode()

    env = {
        "PATH_INFO": f"/transactions/{transaction_id}/edit",
        "REQUEST_METHOD": "POST",
        "CONTENT_TYPE": "application/x-www-form-urlencoded",
        "wsgi.input": io.BytesIO(payload),
        "CONTENT_LENGTH": str(len(payload)),
        "HTTP_COOKIE": f"expense_session={token}",
    }

    app.app(env, lambda status, headers: None)

    with app.db() as con:
        transaction = con.execute(
            "SELECT description, category FROM transactions WHERE id=?",
            (transaction_id,),
        ).fetchone()

        learned = con.execute(
            """
            SELECT merchant_key, category
            FROM learned_categories
            WHERE user_id=?
            """,
            (user_id,),
        ).fetchone()

    assert transaction["description"] == (
        "STARBUCKS STORE 9876 VANCOUVER BC"
    )
    assert transaction["category"] == "Bills"
    assert learned["merchant_key"] == "starbucks"
    assert learned["category"] == "Bills"


def test_invalid_transaction_edit_does_not_save_learned_category(
        tmp_path, monkeypatch
):
    """An invalid amount must not change the transaction or its memory."""
    monkeypatch.setattr(app, "DB_PATH", tmp_path / "ledger.db")
    app.initialize()

    with app.db() as con:
        user_id = create_user(con, "invalid@example.com")

        transaction_id = con.execute(
            """
            INSERT INTO transactions(
                user_id, occurred_on, description, amount_cents,
                category, kind, source
            )
            VALUES(?,?,?,?,?,?,?)
            """,
            (
                user_id,
                "2026-11-01",
                "STARBUCKS #12345 BURNABY BC",
                11722,
                "Restaurants",
                "expense",
                "card import",
            ),
        ).lastrowid

        token = app.session(con, user_id)

    payload = (
        "occurred_on=2026-11-01"
        "&description=STARBUCKS+STORE+9876+VANCOUVER+BC"
        "&amount=not-a-number"
        "&category=Bills"
        "&kind=expense"
    ).encode()

    env = {
        "PATH_INFO": f"/transactions/{transaction_id}/edit",
        "REQUEST_METHOD": "POST",
        "CONTENT_TYPE": "application/x-www-form-urlencoded",
        "wsgi.input": io.BytesIO(payload),
        "CONTENT_LENGTH": str(len(payload)),
        "HTTP_COOKIE": f"expense_session={token}",
    }

    app.app(env, lambda status, headers: None)

    with app.db() as con:
        transaction = con.execute(
            "SELECT description, category, amount_cents FROM transactions WHERE id=?",
            (transaction_id,),
        ).fetchone()

        learned_count = con.execute(
            "SELECT COUNT(*) FROM learned_categories WHERE user_id=?",
            (user_id,),
        ).fetchone()[0]

    assert transaction["description"] == "STARBUCKS #12345 BURNABY BC"
    assert transaction["category"] == "Restaurants"
    assert transaction["amount_cents"] == 11722
    assert learned_count == 0