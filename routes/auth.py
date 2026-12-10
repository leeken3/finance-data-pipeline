"""Authentication and password-management route handlers."""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta
from html import escape

from routes.http import redirect
from services.auth import password_hash, password_matches, session, utc_naive_now
from services.categories import ensure_user_categories
from services.email import send_verification_code
from config.settings import RESET_PEPPER
from templates.views import page, render_template
from utils.formatting import form


logger = logging.getLogger(__name__)
GENERIC_RESET_MESSAGE = "If an account exists for that email, a verification code has been sent. Check your inbox."


def _code_digest(code: str) -> str:
    return hmac.new(RESET_PEPPER.encode(), code.encode(), hashlib.sha256).hexdigest()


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


def _forgot_page(start, email="", error="", message="", phase="email", token=""):
    email_value = escape(email)
    error_html = f'<p class="auth-error">{escape(error)}</p>' if error else ""
    message_html = f'<p class="auth-message">{escape(message)}</p>' if message else ""
    if phase == "email":
        content = f'''<p class="muted">Enter the email address associated with your Ledger account.</p>
{message_html}{error_html}
<form method="post" action="/forgot-password">
  <input type="hidden" name="step" value="request">
  <label>Email</label><input type="email" name="email" value="{email_value}" required>
  <button>Send Verification Code</button>
</form>'''
    elif phase == "verify":
        content = f'''<p class="muted">A six-digit verification code was sent to your email. It expires in 10 minutes.</p>
{message_html}{error_html}
<form method="post" action="/forgot-password">
  <input type="hidden" name="step" value="verify"><input type="hidden" name="email" value="{email_value}">
  <label>Verification Code</label><input name="code" inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6" required>
  <button>Verify Code</button>
</form>
<form method="post" action="/forgot-password"><input type="hidden" name="step" value="request"><input type="hidden" name="email" value="{email_value}"><button class="secondary-button">Resend Verification Code</button></form>'''
    else:
        content = f'''<p class="muted">Verification complete. Choose a new password.</p>
{message_html}{error_html}
<form method="post" action="/forgot-password">
  <input type="hidden" name="step" value="complete"><input type="hidden" name="email" value="{email_value}"><input type="hidden" name="token" value="{escape(token)}">
  <label>New Password</label><input type="password" name="new_password" minlength="8" required>
  <button>Complete</button>
</form>'''
    return _response_page(start, "Forgot Password", "forgot_password.html", email=email_value, content=content)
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
            return _forgot_page(start)
        values = form(env)
        step = values.get("step", "request")
        email = values.get("email", "").strip().lower()

        if step == "request":
            with db() as con:
                account = con.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
                if not account:
                    return _forgot_page(start, email, message=GENERIC_RESET_MESSAGE, phase="verify")
                recent_requests = con.execute(
                    """SELECT COUNT(*) FROM password_reset_requests
                       WHERE user_id=? AND created_at >= datetime('now', '-1 hour')""",
                    (account["id"],),
                ).fetchone()[0]
                if recent_requests >= 3:
                    logger.warning("Password reset request limit reached for user_id=%s", account["id"])
                    return _forgot_page(start, email, message=GENERIC_RESET_MESSAGE, phase="verify")
                code = f"{secrets.randbelow(1_000_000):06d}"
                try:
                    send_verification_code(email, code)
                except Exception:
                    logger.exception("Password reset email delivery failed")
                    return _forgot_page(start, email, message=GENERIC_RESET_MESSAGE, phase="verify")
                expires = (utc_naive_now() + timedelta(minutes=10)).isoformat()
                con.execute(
                    "INSERT INTO password_reset_requests(user_id,code_hash,expires_at) VALUES(?,?,?)",
                    (account["id"], _code_digest(code), expires),
                )
            return _forgot_page(start, email, message=GENERIC_RESET_MESSAGE, phase="verify")

        if step == "verify":
            code = values.get("code", "").strip()
            with db() as con:
                request = con.execute(
                    """SELECT r.* FROM password_reset_requests r JOIN users u ON u.id=r.user_id
                       WHERE u.email=? AND r.verified_at IS NULL ORDER BY r.id DESC LIMIT 1""", (email,)
                ).fetchone()
                valid = bool(request and request["expires_at"] > utc_naive_now().isoformat() and secrets.compare_digest(request["code_hash"], _code_digest(code)))
                if not valid:
                    if request:
                        attempts = request["verification_attempts"] + 1
                        if attempts >= 5:
                            con.execute(
                                "UPDATE password_reset_requests SET verification_attempts=?, verified_at=? WHERE id=?",
                                (attempts, utc_naive_now().isoformat(), request["id"]),
                            )
                        else:
                            con.execute("UPDATE password_reset_requests SET verification_attempts=? WHERE id=?", (attempts, request["id"]))
                    return _forgot_page(start, email, "That verification code is invalid or expired.", phase="verify")
                token = secrets.token_urlsafe(32)
                con.execute(
                    """UPDATE password_reset_requests
                       SET reset_token_hash=?, reset_token_expires_at=?, verified_at=?
                       WHERE id=?""",
                    (_code_digest(token), (utc_naive_now() + timedelta(minutes=10)).isoformat(), utc_naive_now().isoformat(), request["id"]),
                )
            return _forgot_page(start, email, message="Code verified.", phase="password", token=token)

        if step == "complete":
            new_password = values.get("new_password", "")
            token = values.get("token", "")
            with db() as con:
                request = con.execute(
                    """SELECT r.*, u.id AS account_id FROM password_reset_requests r JOIN users u ON u.id=r.user_id
                       WHERE u.email=? AND r.reset_token_hash=? AND r.verified_at IS NOT NULL
                       ORDER BY r.id DESC LIMIT 1""",
                    (email, _code_digest(token)),
                ).fetchone()
                if not request or not request["reset_token_expires_at"] or request["reset_token_expires_at"] <= utc_naive_now().isoformat():
                    return _forgot_page(start, email, "Your verification session expired. Request a new code.")
                if len(new_password) < 8:
                    return _forgot_page(start, email, "The new password must be at least 8 characters.", phase="password", token=token)
                con.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash(new_password), request["account_id"]))
                con.execute("DELETE FROM sessions WHERE user_id=?", (request["account_id"],))
                con.execute("DELETE FROM password_reset_requests WHERE user_id=?", (request["account_id"],))
            return redirect(start, "/login")

    return redirect(start, "/login")
