"""Outbound email.

With no SMTP host configured, messages are written to data/outbox as .eml files
and logged. That keeps local development and tests from emailing real people.
"""

from __future__ import annotations

import email.message
import email.utils
import pathlib
import smtplib

from demolition_watch import config


class EmailDisabled(RuntimeError):
    """Raised when something tries to send mail while email is switched off."""


def send(to: str, subject: str, body: str) -> str:
    """Send or spool one message. Returns 'sent' or the spool path."""
    if not config.EMAIL_ENABLED:
        raise EmailDisabled("email is disabled; set DW_EMAIL_ENABLED=1 to send")

    message = email.message.EmailMessage()
    message["From"] = config.MAIL_FROM
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = email.utils.formatdate(localtime=True)
    message.set_content(body)

    if not config.SMTP_HOST:
        directory = config.DATA_DIR / "outbox"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{email.utils.formatdate(usegmt=True).replace(':', '')}-{to}.eml"
        path.write_bytes(bytes(message))
        print(f"[mail] spooled to {path}")
        return str(path)

    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as smtp:
        smtp.ehlo()
        if config.SMTP_PORT != 465:
            smtp.starttls()
        if config.SMTP_USER:
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        smtp.send_message(message)
    return "sent"


def outbox() -> pathlib.Path:
    directory = config.DATA_DIR / "outbox"
    directory.mkdir(parents=True, exist_ok=True)
    return directory
