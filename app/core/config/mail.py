# Outgoing email: the notice sent to the recipients list when an incident is reported.
from app.core.config.base import BaseConfig


class MailConfig(BaseConfig):
    # Empty host = mail is off: reports are filed as usual, nothing is sent.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    # The sender shown to recipients; SMTP_USER when empty.
    SMTP_FROM: str = ""
    SMTP_TIMEOUT_SECONDS: int = 20

    @property
    def enabled(self) -> bool:
        return bool(self.SMTP_HOST)

    @property
    def sender(self) -> str:
        return self.SMTP_FROM or self.SMTP_USER
