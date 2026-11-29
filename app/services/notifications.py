"""The email about a newly reported incident, in Polish.

Sent after the report is committed and in the background: a slow or broken
mail server never delays or loses a report, it is only logged.
"""

import asyncio
import logging

from app.core import settings
from app.core.time import local_zone
from app.models import Incident
from app.services import mail

logger = logging.getLogger(__name__)

TYPE_LABELS = {"AWARIA": "Awaria", "USZKODZENIE": "Uszkodzenie", "KOLIZJA": "Kolizja"}

# Sends still running; kept so they are not garbage-collected mid-way.
_pending: set[asyncio.Task] = set()


def incident_mail(incident: Incident) -> mail.Mail:
    """Plain text only, no links: who reported what, on which truck, when.

    Gmail accepted but never delivered the earlier HTML version with a link to
    the panel; Pinokio's plain notices from the same account do arrive.
    """
    kind = TYPE_LABELS.get(incident.incident_type, incident.incident_type)
    category = incident.category.name if incident.category else None
    who = incident.operator.full_name if incident.operator else (incident.operator_name or "nieznany")
    when = incident.occurred_at.astimezone(local_zone()).strftime("%d.%m.%Y %H:%M")
    number = incident.truck.number
    lines = [
        f"Nowe zgłoszenie nr {incident.id} w systemie GARAZ.",
        "",
        f"Kto: {who}",
        f"Co: {kind} – {category}" if category else f"Co: {kind}",
        f"Wózek: {number}",
        f"Kiedy: {when}",
        f"Wyłączony z eksploatacji: {'TAK' if incident.out_of_service else 'NIE'}",
    ]
    if incident.created_by:
        lines.append(f"Wprowadził(a) w panelu: {incident.created_by.login}")
    return mail.Mail(subject=f"GARAZ: {kind}, wózek {number}", text="\n".join(lines))


def test_mail() -> mail.Mail:
    return mail.Mail(
        subject="GARAZ: wiadomość testowa",
        text="To jest wiadomość testowa z systemu GARAZ.\n\n"
        "Powiadomienia o nowych zgłoszeniach będą przychodzić na ten adres.",
    )


async def _deliver(message: mail.Mail, recipients: list[str], incident_id: int) -> None:
    try:
        sent = await mail.send(message, recipients)
        logger.info("Incident %s: notice sent to %d recipient(s)", incident_id, len(sent))
    except Exception:
        logger.exception("Incident %s: the email notice could not be sent", incident_id)


def announce(incident: Incident, recipients: list[str]) -> None:
    """Send the notice in the background. Never raises."""
    if not recipients or not settings.mail.enabled:
        return
    try:
        message = incident_mail(incident)
    except Exception:
        logger.exception("Incident %s: the email notice could not be written", incident.id)
        return
    task = asyncio.get_running_loop().create_task(_deliver(message, recipients, incident.id))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def drain() -> None:
    """Wait for the sends still running (tests, shutdown)."""
    while _pending:
        await asyncio.gather(*list(_pending), return_exceptions=True)
