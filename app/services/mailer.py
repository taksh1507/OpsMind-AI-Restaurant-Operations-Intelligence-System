"""Outbound email over SMTP (stdlib only).

Without ``SMTP_HOST`` nothing can be sent. In ``development`` the message is
logged instead so the reset flow can be exercised locally; in any other
environment an unconfigured mailer sends nothing and says so in the logs.
"""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("opsmind.mailer")


def email_configured() -> bool:
    return bool(settings.smtp_host) or settings.environment == "development"


def _send_blocking(message: EmailMessage) -> None:
    context = ssl.create_default_context()
    if settings.smtp_use_ssl:
        server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=context)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    with server:
        if settings.smtp_starttls and not settings.smtp_use_ssl:
            server.starttls(context=context)
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password or "")
        server.send_message(message)


async def send_email(to: str, subject: str, body: str) -> bool:
    """Send a plain-text email. Returns True if handed to SMTP (or dev-logged)."""
    if not settings.smtp_host:
        if settings.environment == "development":
            logger.info("DEV MAIL (SMTP not configured) to=%s subject=%s\n%s", to, subject, body)
            return True
        logger.warning("Email not sent to %s: SMTP_HOST is not configured", to)
        return False
    message = EmailMessage()
    message["From"] = settings.smtp_from_email
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        await asyncio.to_thread(_send_blocking, message)
        return True
    except Exception:
        logger.exception("Failed to send email to %s", to)
        return False
