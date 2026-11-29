from sqlalchemy import Boolean, Column, Integer, String, true

from app.models.base import Base, TimestampMixin


class NotificationRecipient(Base, TimestampMixin):
    """An address that gets an email whenever an incident is reported.

    The list is kept by an administrator. A recipient can be paused
    (`active` off) without losing the entry.
    """

    __tablename__ = "notification_recipients"

    id = Column(Integer, primary_key=True)
    # Stored lower-case: one address is one recipient.
    email = Column(String(254), nullable=False, unique=True)
    # Who it is, for the list ("Kierownik zmiany"); optional.
    name = Column(String(128), nullable=True)
    active = Column(Boolean, nullable=False, default=True, server_default=true())
