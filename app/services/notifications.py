"""The email about a newly reported incident, in Polish.

Sent after the report is committed and in the background: a slow or broken
mail server never delays or loses a report, it is only logged.
"""

import asyncio
import logging
from html import escape

from app.core import settings
from app.core.time import local_zone
from app.models import Incident
from app.services import mail

logger = logging.getLogger(__name__)

TYPE_LABELS = {"AWARIA": "Awaria", "USZKODZENIE": "Uszkodzenie", "KOLIZJA": "Kolizja"}

FLAG_LABELS = {
    "OPERATOR_INACTIVE": "Operator nieaktywny",
    "NO_ACTIVE_PERMIT": "Brak ważnego uprawnienia",
    "TRUCK_TYPE_NOT_PERMITTED": "Brak uprawnienia na ten typ wózka",
    "MTH_LOWER_THAN_LAST": "MTH niższe niż ostatnio",
    "UNREGISTERED_OPERATOR": "Osoba spoza rejestru operatorów",
}

# Sends still running; kept so they are not garbage-collected mid-way.
_pending: set[asyncio.Task] = set()


def incident_link(incident_id: int) -> str:
    return f"{settings.app.BASE_URL.rstrip('/')}/app/#/incidents/{incident_id}"


def incident_mail(incident: Incident) -> mail.Mail:
    kind = TYPE_LABELS.get(incident.incident_type, incident.incident_type)
    truck = incident.truck
    operator = incident.operator.full_name if incident.operator else (incident.operator_name or "—")
    when = incident.occurred_at.astimezone(local_zone()).strftime("%d.%m.%Y %H:%M")
    make = " ".join(n for n in (truck.manufacturer and truck.manufacturer.name, truck.model and truck.model.name) if n)
    truck_line = " · ".join(p for p in (truck.number, truck.truck_type.name if truck.truck_type else None, make) if p)
    rows = [
        ("Rodzaj", kind),
        ("Kategoria", incident.category.name if incident.category else "—"),
        ("Wózek", truck_line),
        ("Lokalizacja", truck.site.name if truck.site else "—"),
        ("Operator", operator),
        ("Data i godzina", when),
        ("MTH", f"{incident.mth:g}" if incident.mth is not None else "—"),
        ("Wyłączony z eksploatacji", "TAK" if incident.out_of_service else "NIE"),
        ("Zdjęcia", str(len(incident.photos))),
    ]
    if incident.created_by:
        rows.append(("Wprowadził(a)", incident.created_by.login))
    flags = [FLAG_LABELS.get(f, f) for f in incident.flags or []]
    description = incident.description or ""
    link = incident_link(incident.id)

    subject = f"[GARAZ] {kind}: wózek {truck.number}"
    if incident.out_of_service:
        subject += " — WYŁĄCZONY Z EKSPLOATACJI"

    text = [f"Zgłoszono nowe zdarzenie nr {incident.id}.", ""]
    text += [f"{label}: {value}" for label, value in rows]
    if flags:
        text += ["", "Uwagi: " + "; ".join(flags)]
    if description:
        text += ["", "Opis:", description]
    text += ["", f"Szczegóły i zdjęcia: {link}", "", "— Wiadomość wysłana automatycznie przez system GARAZ."]

    cells = "".join(
        f'<tr><td style="padding:4px 12px 4px 0;color:#555;white-space:nowrap">{escape(label)}</td>'
        f'<td style="padding:4px 0"><b>{escape(value)}</b></td></tr>'
        for label, value in rows
    )
    stop = (
        '<p style="background:#fde8e8;color:#a00;padding:8px 12px;border-radius:6px">'
        "<b>Wózek wyłączony z eksploatacji.</b></p>"
        if incident.out_of_service
        else ""
    )
    flag_html = (
        '<p style="background:#fff4e0;padding:8px 12px;border-radius:6px"><b>Uwagi:</b> '
        + escape("; ".join(flags))
        + "</p>"
        if flags
        else ""
    )
    desc_html = f"<p><b>Opis:</b><br>{escape(description).replace(chr(10), '<br>')}</p>" if description else ""
    html = (
        '<div style="font-family:Arial,sans-serif;font-size:14px;color:#222">'
        f'<h2 style="margin:0 0 8px">{escape(kind)}: wózek {escape(truck.number)}</h2>'
        f"<p>Zgłoszono nowe zdarzenie nr {incident.id}.</p>{stop}"
        f'<table style="border-collapse:collapse">{cells}</table>{flag_html}{desc_html}'
        f'<p><a href="{escape(link)}" style="display:inline-block;background:#1565c0;color:#fff;'
        'padding:10px 16px;border-radius:6px;text-decoration:none">Otwórz zgłoszenie</a></p>'
        '<p style="color:#888;font-size:12px">Wiadomość wysłana automatycznie przez system GARAZ.</p>'
        "</div>"
    )
    return mail.Mail(subject=subject, text="\n".join(text), html=html)


def test_mail() -> mail.Mail:
    text = (
        "To jest wiadomość testowa z systemu GARAZ.\n\n"
        "Jeśli ją widzisz, powiadomienia e-mail o nowych zdarzeniach działają i trafią na ten adres.\n\n"
        f"{settings.app.BASE_URL.rstrip('/')}/app/"
    )
    html = (
        '<div style="font-family:Arial,sans-serif;font-size:14px;color:#222">'
        "<h2>Wiadomość testowa</h2>"
        "<p>To jest wiadomość testowa z systemu <b>GARAZ</b>.</p>"
        "<p>Jeśli ją widzisz, powiadomienia e-mail o nowych zdarzeniach działają i trafią na ten adres.</p>"
        "</div>"
    )
    return mail.Mail(subject="[GARAZ] Wiadomość testowa", text=text, html=html)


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
