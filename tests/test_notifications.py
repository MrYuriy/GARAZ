import email
import smtplib

import pytest

from app.core import settings
from app.enums.user import RoleEnum
from app.services import mail, notifications
from tests.test_incidents import _report, world  # noqa: F401  (fixture)


@pytest.fixture
async def admin(auth_headers):
    return await auth_headers(RoleEnum.ADMIN)


@pytest.fixture
def outbox(monkeypatch):
    """SMTP switched on, but every message lands in this list instead."""
    sent: list[tuple[mail.Mail, list[str]]] = []

    def fake_send(message, recipients):
        sent.append((message, list(recipients)))
        return list(recipients)

    monkeypatch.setattr(settings.mail, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings.mail, "SMTP_FROM", "garaz@test.pl")
    monkeypatch.setattr(mail, "send_sync", fake_send)
    return sent


async def test_admin_keeps_the_recipients_list(client, admin, auth_headers):
    resp = await client.post(
        "/api/notification-recipients", json={"email": " Kierownik@Garaz.pl ", "name": "Kierownik"}, headers=admin
    )
    assert resp.status_code == 201, resp.text
    rid = resp.json()["id"]
    assert resp.json()["email"] == "kierownik@garaz.pl" and resp.json()["active"] is True

    dup = await client.post("/api/notification-recipients", json={"email": "kierownik@garaz.pl"}, headers=admin)
    assert dup.status_code == 409
    bad = await client.post("/api/notification-recipients", json={"email": "not-an-email"}, headers=admin)
    assert bad.status_code == 422

    resp = await client.patch(f"/api/notification-recipients/{rid}", json={"active": False}, headers=admin)
    assert resp.status_code == 200 and resp.json()["active"] is False

    body = (await client.get("/api/notification-recipients", headers=admin)).json()
    assert [r["email"] for r in body["recipients"]] == ["kierownik@garaz.pl"]
    assert body["mail_configured"] is False

    manager = await auth_headers(RoleEnum.MANAGER)
    assert (await client.get("/api/notification-recipients", headers=manager)).status_code == 403
    assert (
        await client.post("/api/notification-recipients", json={"email": "x@garaz.pl"}, headers=manager)
    ).status_code == 403

    assert (await client.delete(f"/api/notification-recipients/{rid}", headers=admin)).status_code == 204
    assert (await client.get("/api/notification-recipients", headers=admin)).json()["recipients"] == []

    audit = (await client.get("/api/audit-logs?resource_type=notification_recipient", headers=admin)).json()["items"]
    actions = {a["action"] for a in audit}
    assert {
        "notification_recipient.created",
        "notification_recipient.updated",
        "notification_recipient.deleted",
    } <= actions


async def test_a_new_incident_is_emailed_to_active_recipients(client, admin, world, outbox):  # noqa: F811
    await client.post("/api/notification-recipients", json={"email": "a@garaz.pl"}, headers=admin)
    paused = await client.post("/api/notification-recipients", json={"email": "b@garaz.pl"}, headers=admin)
    await client.patch(f"/api/notification-recipients/{paused.json()['id']}", json={"active": False}, headers=admin)

    code, body = await _report(client, world, out_of_service=True, mth="1234.5")
    assert code == 201, body
    await notifications.drain()

    assert len(outbox) == 1
    message, to = outbox[0]
    assert to == ["a@garaz.pl"]
    assert message.subject == "GARAZ: Awaria, wózek W-01"
    assert message.text == "\n".join(
        [
            f"Nowe zgłoszenie nr {body['id']} w systemie GARAZ.",
            "",
            "Kto: Jan Kowalski",
            "Co: Awaria – Bateria",
            "Wózek: W-01",
            message.text.splitlines()[5],
            "Wyłączony z eksploatacji: TAK",
        ]
    )
    assert message.text.splitlines()[5].startswith("Kiedy: ")
    assert "http" not in message.text


async def test_a_resent_report_is_not_emailed_twice(client, admin, world, outbox):  # noqa: F811
    await client.post("/api/notification-recipients", json={"email": "a@garaz.pl"}, headers=admin)
    uid = "7f6c1f8e-1c55-4a8e-9a43-0d6c2c0b1a11"
    assert (await _report(client, world, client_uuid=uid))[0] == 201
    await _report(client, world, client_uuid=uid)
    await notifications.drain()
    assert len(outbox) == 1


async def test_a_broken_mail_server_does_not_lose_the_report(client, admin, world, outbox, monkeypatch):  # noqa: F811
    await client.post("/api/notification-recipients", json={"email": "a@garaz.pl"}, headers=admin)

    def broken(message, recipients):
        raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    monkeypatch.setattr(mail, "send_sync", broken)
    code, body = await _report(client, world)
    await notifications.drain()
    assert code == 201
    assert (await client.get(f"/api/incidents/{body['id']}", headers=admin)).status_code == 200


async def test_without_smtp_nothing_is_sent(client, admin, world, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(mail, "send_sync", lambda m, r: calls.append(r) or r)
    await client.post("/api/notification-recipients", json={"email": "a@garaz.pl"}, headers=admin)
    assert (await _report(client, world))[0] == 201
    await notifications.drain()
    assert calls == []
    resp = await client.post("/api/notification-recipients/test", json={}, headers=admin)
    assert resp.status_code == 400


async def test_admin_can_send_a_test_message(client, admin, outbox):
    resp = await client.post("/api/notification-recipients/test", json={}, headers=admin)
    assert resp.status_code == 400  # nobody on the list yet

    resp = await client.post("/api/notification-recipients/test", json={"email": "Ja@Garaz.pl"}, headers=admin)
    assert resp.status_code == 200 and resp.json() == {"sent_to": ["ja@garaz.pl"]}
    assert outbox[0][0].subject == "GARAZ: wiadomość testowa"


def test_one_message_goes_to_every_recipient(monkeypatch):
    """As in Pinokio: Gmail counts its daily limit per message, not per person."""
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("smtp.test", 587)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self):
            pass

        def login(self, user, password):
            pass

        def sendmail(self, from_addr, to_addrs, raw):
            sent.append((email.message_from_string(raw), list(to_addrs)))
            return {"b@garaz.pl": (550, b"no such user")}

    monkeypatch.setattr(settings.mail, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings.mail, "SMTP_PORT", 587)
    monkeypatch.setattr(settings.mail, "SMTP_USER", "garaz@test.pl")
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)

    accepted = mail.send_sync(mail.Mail("Temat", "Treść"), ["a@garaz.pl", " B@garaz.pl ", "a@garaz.pl"])

    assert len(sent) == 1
    msg, to = sent[0]
    assert to == ["a@garaz.pl", "b@garaz.pl"]
    assert msg["To"] == "a@garaz.pl, b@garaz.pl" and msg["From"] == "garaz@test.pl"
    assert msg.get_content_type() == "text/plain" and not msg.is_multipart()
    assert msg["Message-ID"] is None
    assert accepted == ["a@garaz.pl"]
