"""Sending email over SMTP (settings.mail).

smtplib blocks, so it runs in a worker thread. Port 465 speaks TLS from the
start; any other port is upgraded with STARTTLS.
"""

import asyncio
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core import settings


@dataclass(frozen=True)
class Mail:
    subject: str
    text: str
    html: str | None = None


def unique(addresses: list[str]) -> list[str]:
    """Trimmed, lower-case, each once, in the order given."""
    seen: dict[str, None] = {}
    for a in addresses:
        a = a.strip().lower()
        if a:
            seen.setdefault(a, None)
    return list(seen)


def _message(mail: Mail, to: list[str]) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = mail.subject
    msg["From"] = settings.mail.sender
    msg["To"] = ", ".join(to)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=settings.mail.sender.rpartition("@")[2] or None)
    msg.set_content(mail.text)
    if mail.html:
        msg.add_alternative(mail.html, subtype="html")
    return msg


def send_sync(mail: Mail, recipients: list[str]) -> list[str]:
    """One message with every recipient in "To", as Pinokio does.

    Gmail counts its daily limit per message, so a copy per person would use
    it up several times faster (550 5.4.5) — and the account is shared with
    Pinokio. Returns the addresses the server accepted; raises if none were.
    """
    to = unique(recipients)
    if not to:
        raise ValueError("No recipients")
    cfg = settings.mail
    if cfg.SMTP_PORT == 465:
        server: smtplib.SMTP = smtplib.SMTP_SSL(cfg.SMTP_HOST, cfg.SMTP_PORT, timeout=cfg.SMTP_TIMEOUT_SECONDS)
    else:
        server = smtplib.SMTP(cfg.SMTP_HOST, cfg.SMTP_PORT, timeout=cfg.SMTP_TIMEOUT_SECONDS)
    with server:
        if cfg.SMTP_PORT != 465:
            server.starttls()
        if cfg.SMTP_USER:
            server.login(cfg.SMTP_USER, cfg.SMTP_PASSWORD)
        # Raises SMTPRecipientsRefused only when every address is refused.
        refused = server.send_message(_message(mail, to), from_addr=cfg.sender, to_addrs=to)
    return [a for a in to if a not in refused]


async def send(mail: Mail, recipients: list[str]) -> list[str]:
    return await asyncio.to_thread(send_sync, mail, recipients)
