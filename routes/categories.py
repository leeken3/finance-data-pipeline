
"""User category management routes."""

import sqlite3
from html import escape

from routes.http import redirect, not_found
from services.categories import (
    add_user_category,
    ensure_user_categories,
    user_category_rows,
)
from templates.views import page, render_fragment, render_template
from utils.formatting import form, form_values


def _rename_category(con, user_id: int, category_id: int, old_name: str, new_name: str):
    """Rename a category and every stored reference atomically."""
    duplicate = con.execute(
        """
        SELECT 1
        FROM user_categories
        WHERE user_id=? AND LOWER(name)=LOWER(?) AND id<>?
        """,
        (user_id, new_name, category_id),
    ).fetchone()

    if duplicate:
        return False

    # Update dependent records before changing the category row.
    con.execute(
        "UPDATE transactions SET category=? WHERE user_id=? AND category=?",
        (new_name, user_id, old_name),
    )
    con.execute(
        """
        UPDATE learned_categories
        SET category=?, updated_at=CURRENT_TIMESTAMP
        WHERE user_id=? AND category=?
        """,
        (new_name, user_id, old_name),
    )
    con.execute(
        "UPDATE recurring_rules SET category=? WHERE user_id=? AND category=?",
        (new_name, user_id, old_name),
    )
    con.execute(
        "UPDATE user_categories SET name=? WHERE id=? AND user_id=?",
        (new_name, category_id, user_id),
    )
    return True


def _delete_categories(con, user_id: int, category_ids: list[int]):
    """Reassign all references, then delete selected categories atomically."""
    category_ids = sorted(set(category_ids))
    if not category_ids:
        return

    placeholders = ",".join("?" for _ in category_ids)

    selected = con.execute(
        f"""
        SELECT id, name
        FROM user_categories
        WHERE user_id=? AND id IN ({placeholders})
        """,
        (user_id, *category_ids),
    ).fetchall()

    if not selected:
        return

    remaining = con.execute(
        f"""
        SELECT id, name
        FROM user_categories
        WHERE user_id=? AND id NOT IN ({placeholders})
        ORDER BY CASE WHEN LOWER(name)='other' THEN 0 ELSE 1 END, name
        """,
        (user_id, *category_ids),
    ).fetchall()

    # Never leave the user with no categories.
    if not remaining:
        return

    # Prefer Other; otherwise use the first remaining category.
    fallback_name = remaining[0]["name"]
    selected_names = [row["name"] for row in selected]

    for old_name in selected_names:
        con.execute(
            """
            UPDATE transactions
            SET category=?
            WHERE user_id=? AND category=?
            """,
            (fallback_name, user_id, old_name),
        )
        con.execute(
            """
            UPDATE learned_categories
            SET category=?, updated_at=CURRENT_TIMESTAMP
            WHERE user_id=? AND category=?
            """,
            (fallback_name, user_id, old_name),
        )
        con.execute(
            """
            UPDATE recurring_rules
            SET category=?
            WHERE user_id=? AND category=?
            """,
            (fallback_name, user_id, old_name),
        )

    con.execute(
        f"""
        DELETE FROM user_categories
        WHERE user_id=? AND id IN ({placeholders})
        """,
        (user_id, *category_ids),
    )


def handle_categories(path, method, env, start, db, user):
    if path == "/categories" and method == "GET":
        with db() as con:
            rows = user_category_rows(con, user["id"])

        body = render_template(
            "categories.html",
            rows=render_category_rows(rows),
        )
        start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        return [page("Categories", body, user)]

    if path == "/categories/add" and method == "POST":
        name = form(env).get("name", "").strip()

        if name:
            with db() as con:
                ensure_user_categories(con, user["id"])

                duplicate = con.execute(
                    """
                    SELECT 1
                    FROM user_categories
                    WHERE user_id=? AND LOWER(name)=LOWER(?)
                    """,
                    (user["id"], name),
                ).fetchone()

                if not duplicate:
                    try:
                        add_user_category(con, user["id"], name)
                    except sqlite3.IntegrityError:
                        pass

        return redirect(start, "/categories")

    if path == "/categories/delete-selected" and method == "POST":
        values = form_values(env)
        ids = [
            int(value)
            for value in values.get("category_ids", [])
            if value.isdigit()
        ]

        if ids:
            with db() as con:
                _delete_categories(con, user["id"], ids)

        return redirect(start, "/categories")

    parts = path.strip("/").split("/")

    if len(parts) != 3 or parts[0] != "categories" or not parts[1].isdigit():
        return not_found(start)

    category_id = int(parts[1])

    with db() as con:
        row = con.execute(
            """
            SELECT name
            FROM user_categories
            WHERE id=? AND user_id=?
            """,
            (category_id, user["id"]),
        ).fetchone()

        if not row:
            return not_found(start)

        category_name = str(row["name"])

        if parts[2] == "edit" and method == "POST":
            name = form(env).get("name", "").strip()

            if name and name != category_name:
                _rename_category(
                    con,
                    user["id"],
                    category_id,
                    category_name,
                    name,
                )

            return redirect(start, "/categories")

    if parts[2] != "edit":
        return not_found(start)

    body = render_template(
        "edit_category.html",
        category_name=escape(category_name),
        action=f"/categories/{category_id}/edit",
    )
    start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page("Edit Category", body, user)]


def render_category_rows(rows):
    if not rows:
        return render_fragment(
            "partial_empty.html",
            columns="3",
            message="No categories yet.",
        )

    return "".join(
        render_fragment(
            "partial_category_manager_row.html",
            id=row["id"],
            category_name=escape(row["name"]),
            color=row["color"],
        )
        for row in rows
    )
