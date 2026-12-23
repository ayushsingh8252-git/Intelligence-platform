from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage

from app.core.config import settings


async def send_mail(to: str, subject: str, body: str) -> bool:
    """Send via SMTP when configured. Returns False (without raising) when email is not configured."""
    if not (settings.smtp_host and settings.smtp_from):
        return False

    def _send() -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
        msg.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
            s.starttls()
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password or "")
            s.send_message(msg)

    try:
        await asyncio.to_thread(_send)
        return True
    except Exception:
        return False
