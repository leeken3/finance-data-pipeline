"""User category management routes."""

import sqlite3
from html import escape

from routes.http import redirect, not_found
from services.categories import add_user_category, ensure_user_categories, user_category_rows
from templates.views import page, render_fragment, render_template
from utils.formatting import form, form_values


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
        values = form(env)
        name = values.get("name", "").strip()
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
                if duplicate:
                    return redirect(start, "/categories")
                try:
                    add_user_category(con, user["id"], name)
                except sqlite3.IntegrityError:
                    return redirect(start, "/categories")
        return redirect(start, "/categories")

    if path == "/categories/delete-selected" and method == "POST":
        values = form_values(env)
        ids = [
            int(value)
            for value in values.get("category_ids", [])
            if value.isdigit()
        ]
        if ids:
            placeholders = ",".join("?" for _ in ids)
            with db() as con:
                con.execute(
                    f"DELETE FROM user_categories WHERE user_id=? AND id IN ({placeholders})",
                    (user["id"], *ids),
                )
        return redirect(start, "/categories")

    parts = path.strip("/").split("/")
    if len(parts) != 3 or parts[0] != "categories" or not parts[1].isdigit():
        return not_found(start)
    category_id = int(parts[1])
    with db() as con:
        row = con.execute(
            "SELECT name FROM user_categories WHERE id=? AND user_id=?",
            (category_id, user["id"]),
        ).fetchone()
        if not row:
            return not_found(start)
        category_name = str(row["name"])
        if parts[2] == "edit" and method == "POST":
            name = form(env).get("name", "").strip()
            if name:
                duplicate = con.execute(
                    """
                    SELECT 1
                    FROM user_categories
                    WHERE user_id=? AND LOWER(name)=LOWER(?) AND id<>?
                    """,
                    (user["id"], name, category_id),
                ).fetchone()
                if not duplicate:
                    con.execute(
                        "UPDATE user_categories SET name=? WHERE id=? AND user_id=?",
                        (name, category_id, user["id"]),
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
        return render_fragment("partial_empty.html", columns="3", message="No categories yet.")
    return "".join(
        render_fragment(
            "partial_category_manager_row.html",
            id=row["id"], category_name=escape(row["name"]), color=row["color"],
        )
        for row in rows
    )
