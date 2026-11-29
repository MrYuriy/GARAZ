from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.common import clean


def _lower(value: str) -> str:
    return value.strip().lower()


class RecipientOut(BaseModel):
    id: int
    email: str
    name: str | None
    active: bool

    model_config = ConfigDict(from_attributes=True)


class NotificationsOut(BaseModel):
    # False while the server has no SMTP settings: then nothing is sent at all.
    mail_configured: bool
    recipients: list[RecipientOut]


class RecipientCreate(BaseModel):
    email: EmailStr
    name: str | None = Field(None, max_length=128)
    active: bool = True

    _email = field_validator("email", mode="before")(_lower)
    _name = field_validator("name")(clean)


class RecipientUpdate(BaseModel):
    """Only the fields sent are changed."""

    email: EmailStr | None = None
    name: str | None = Field(None, max_length=128)
    active: bool | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value):
        return _lower(value) if isinstance(value, str) else value

    _name = field_validator("name")(clean)


class TestMailIn(BaseModel):
    """One address to try; empty = every active recipient."""

    email: EmailStr | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value):
        if isinstance(value, str):
            return _lower(value) or None
        return value


class TestMailOut(BaseModel):
    sent_to: list[str]
