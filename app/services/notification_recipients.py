import logging

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import settings
from app.core.exc import BadRequestException, ObjectAlreadyExistsException, ObjectNotFoundException
from app.core.request_meta import RequestMeta
from app.database.postgres import get_session
from app.enums.audit import AuditAction
from app.models import NotificationRecipient
from app.repositories.notification import NotificationRecipientRepository
from app.schemas.notification import (
    NotificationsOut,
    RecipientCreate,
    RecipientOut,
    RecipientUpdate,
    TestMailIn,
    TestMailOut,
)
from app.schemas.user import UserOut
from app.services import mail, notifications
from app.services.audit import AuditService

logger = logging.getLogger(__name__)


class NotificationRecipientService:
    """Who is emailed about a new incident. Kept by an administrator."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.recipients = NotificationRecipientRepository(session)
        self.audit = AuditService(session)

    async def overview(self) -> NotificationsOut:
        return NotificationsOut(
            mail_configured=settings.mail.enabled,
            recipients=[RecipientOut.model_validate(r) for r in await self.recipients.list_all()],
        )

    async def create(self, acting: UserOut, data: RecipientCreate, meta: RequestMeta | None = None) -> RecipientOut:
        await self._ensure_free(data.email)
        row = await self.recipients.create_one(data.model_dump())
        await self._record(AuditAction.NOTIFICATION_RECIPIENT_CREATED, acting, row.id, data.model_dump(), meta)
        await self.session.commit()
        return RecipientOut.model_validate(row)

    async def update(
        self, acting: UserOut, recipient_id: int, data: RecipientUpdate, meta: RequestMeta | None = None
    ) -> RecipientOut:
        row = await self._or_404(recipient_id)
        changes = data.model_dump(exclude_unset=True)
        if changes.get("email") is None:
            changes.pop("email", None)
        if "active" in changes and changes["active"] is None:
            changes.pop("active")
        changes = {k: v for k, v in changes.items() if getattr(row, k) != v}
        if changes:
            if "email" in changes:
                await self._ensure_free(changes["email"])
            old = {k: getattr(row, k) for k in changes}
            await self.recipients.update_one(row, changes)
            await self._record(
                AuditAction.NOTIFICATION_RECIPIENT_UPDATED, acting, recipient_id, {**changes, "old": old}, meta
            )
            await self.session.commit()
        return RecipientOut.model_validate(row)

    async def delete(self, acting: UserOut, recipient_id: int, meta: RequestMeta | None = None) -> None:
        row = await self._or_404(recipient_id)
        payload = {"email": row.email, "name": row.name}
        await self.recipients.delete_one(row)
        await self._record(AuditAction.NOTIFICATION_RECIPIENT_DELETED, acting, recipient_id, payload, meta)
        await self.session.commit()

    async def send_test(self, data: TestMailIn) -> TestMailOut:
        """Sends the test message now and says who got it; the SMTP error otherwise."""
        if not settings.mail.enabled:
            raise BadRequestException("Mail is not configured on the server (SMTP_HOST is empty)")
        to = [data.email] if data.email else await self.recipients.active_emails()
        if not to:
            raise BadRequestException("No active recipients")
        try:
            sent = await mail.send(notifications.test_mail(), to)
        except Exception as exc:
            logger.warning("Test email failed: %s", exc)
            raise BadRequestException(f"The email could not be sent: {exc}") from exc
        return TestMailOut(sent_to=sent)

    async def _record(self, action: AuditAction, acting: UserOut, row_id: int, payload: dict, meta) -> None:
        await self.audit.record(
            action,
            user_id=acting.id,
            resource_type="notification_recipient",
            resource_id=row_id,
            payload=payload,
            meta=meta,
        )

    async def _or_404(self, recipient_id: int) -> NotificationRecipient:
        row = await self.recipients.get_by_id(recipient_id)
        if row is None:
            raise ObjectNotFoundException(recipient_id, "Notification recipient")
        return row

    async def _ensure_free(self, email: str) -> None:
        if await self.recipients.get_by_email(email):
            raise ObjectAlreadyExistsException(email, "Notification recipient")


async def get_notification_recipient_service(
    session: AsyncSession = Depends(get_session),
) -> NotificationRecipientService:
    return NotificationRecipientService(session)
