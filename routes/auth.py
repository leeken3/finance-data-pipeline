"""Authentication and simple password-management route handlers."""

from html import escape

from routes.http import redirect
from services.auth import password_hash, password_matches, session
from services.categories import ensure_user_categories
from templates.views import page, render_template
from utils.formatting import form


def _response_page(start, title, template, **values):
    body = render_template(template, **values)
    start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page(title, body)]


def _auth_form(start, action, email="", error="", message=""):
    other = "register" if action == "Log in" else "login"
    link = "Create an account" if other == "register" else "Already have an account?"
    secondary_links = (
        '<span><a href="/password-reset">Reset Password</a> · '
        '<a href="/forgot-password">Forgot Password?</a></span>'
        if action == "Log in" else ""
    )
    return _response_page(
        start,
        "Account",
        "auth.html",
        action=action,
        other=other,
        link=link,
        secondary_links=secondary_links,
        email=escape(email),
        error=escape(error),
        message=escape(message),
    )


def handle_auth(path: str, method: str, env: dict, start, db, user=None):
    """Handle login, registration, password reset, and temporary passwords."""
    if path in ("/login", "/register"):
        if method == "GET":
            return _auth_form(start, "Log in" if path == "/login" else "Create account")

        values = form(env)
        email = values.get("email", "").strip().lower()
        password = values.get("password", "")
        with db() as con:
            existing = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if path == "/register":
                if existing:
                    return _auth_form(start, "Create account", email, "This email already exists in an account")
                if not email or len(password) < 8:
                    return _auth_form(start, "Create account", email, "Enter a valid email and a password of at least 8 characters.")
                user_id = con.execute(
                    "INSERT INTO users(email,password_hash) VALUES(?,?)",
                    (email, password_hash(password)),
                ).lastrowid
                ensure_user_categories(con, user_id)
            else:
                if not existing or not password_matches(password, existing["password_hash"]):
                    return _auth_form(start, "Log in", email, "The email or password is incorrect.")
                user_id = existing["id"]
            token = session(con, user_id)
        start("303 See Other", [
            ("Location", "/"),
            ("Set-Cookie", f"expense_session={token}; Path=/; HttpOnly; SameSite=Lax"),
        ])
        return [b""]

    if path == "/password-reset":
        if method == "GET":
            return _response_page(start, "Reset Password", "reset_password.html", email=escape(user["email"] if user else ""), error="")
        values = form(env)
        email = values.get("email", "").strip().lower()
        old_password = values.get("old_password", "")
        new_password = values.get("new_password", "")
        with db() as con:
            account = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not account or not password_matches(old_password, account["password_hash"]):
                error = "The email or old password is incorrect."
            elif len(new_password) < 8:
                error = "The new password must be at least 8 characters."
            else:
                con.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash(new_password), account["id"]))
                con.execute("DELETE FROM sessions WHERE user_id=?", (account["id"],))
                return redirect(start, "/login")
        return _response_page(start, "Reset Password", "reset_password.html", email=escape(email), error=error)

    if path == "/forgot-password":
        if method == "GET":
            return _response_page(start, "Forgot Password", "forgot_password.html", email="", error="", message="")
        values = form(env)
        email = values.get("email", "").strip().lower()
        with db() as con:
            account = con.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            if not account:
                return _response_page(start, "Forgot Password", "forgot_password.html", email=escape(email), error="No account was found with that email.", message="")
            con.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash("temppass"), account["id"]))
            con.execute("DELETE FROM sessions WHERE user_id=?", (account["id"],))
        return _response_page(
            start,
            "Temporary Password",
            "forgot_password.html",
            email=escape(email),
            error="",
            message="Your temporary password is: temppass. Use it as your old password on Reset Password, then immediately choose a new password.",
        )

    return redirect(start, "/login")
