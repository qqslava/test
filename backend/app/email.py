"""Outgoing email with pluggable backends (see EMAIL_BACKEND in settings)."""

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from app.config import get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SentEmail:
    to: str
    subject: str
    body: str


# "memory" backend: tests inspect this list instead of a real mailbox
OUTBOX: list[SentEmail] = []


def send_email(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    backend = settings.email_backend

    if backend == "memory":
        OUTBOX.append(SentEmail(to, subject, body))
    elif backend == "console":
        log.info("Email to %s | %s\n%s", to, subject, body)
    elif backend == "smtp":
        msg = EmailMessage()
        msg["From"] = settings.email_from
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.send_message(msg)
    else:
        raise ValueError(f"Unknown EMAIL_BACKEND: {backend}")
