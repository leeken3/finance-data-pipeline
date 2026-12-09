"""Small SMTP adapter used by password recovery."""

import smtplib
import ssl
from email.message import EmailMessage

from config.settings import SMTP_FROM, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_USERNAME


def send_verification_code(recipient: str, code: str) -> None:
    if not SMTP_HOST or not SMTP_USERNAME or not SMTP_PASSWORD or not SMTP_FROM:
        raise RuntimeError("Email delivery is not configured. Set Ledger SMTP settings and try again.")
    message = EmailMessage()
    message["Subject"] = "Ledger password reset verification code"
    message["From"] = SMTP_FROM
    message["To"] = recipient
    message.set_content(
        f"Your Ledger password reset verification code is {code}.\n\n"
        "This code expires in 10 minutes. If you did not request this, you can ignore this email."
    )
    context = ssl.create_default_context()
    if SMTP_PORT == 465:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context, timeout=20) as server:
            server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(message)
    else:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as server:
            server.starttls(context=context)
            server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(message)
