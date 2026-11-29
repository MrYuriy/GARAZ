from sqlalchemy import select

from app.models import NotificationRecipient
from app.repositories.base import BaseRepository


class NotificationRecipientRepository(BaseRepository[NotificationRecipient]):
    def __init__(self, session) -> None:
        super().__init__(session=session, model=NotificationRecipient)

    async def list_all(self) -> list[NotificationRecipient]:
        stmt = select(NotificationRecipient).order_by(NotificationRecipient.email)
        return list((await self.session.execute(stmt)).scalars().all())

    async def active_emails(self) -> list[str]:
        stmt = (
            select(NotificationRecipient.email)
            .where(NotificationRecipient.active.is_(True))
            .order_by(NotificationRecipient.email)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_by_id(self, recipient_id: int) -> NotificationRecipient | None:
        return await self.session.get(NotificationRecipient, recipient_id)

    async def get_by_email(self, email: str) -> NotificationRecipient | None:
        stmt = select(NotificationRecipient).where(NotificationRecipient.email == email.lower())
        return (await self.session.execute(stmt)).scalar_one_or_none()
