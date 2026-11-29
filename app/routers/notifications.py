from fastapi import APIRouter, status

from app.dependencies import AdminUserDep, NotificationRecipientServiceDep, RequestMetaDep
from app.schemas.notification import (
    NotificationsOut,
    RecipientCreate,
    RecipientOut,
    RecipientUpdate,
    TestMailIn,
    TestMailOut,
)

router = APIRouter(prefix="/notification-recipients", tags=["Email notifications"])


@router.get("", response_model=NotificationsOut)
async def overview(admin: AdminUserDep, service: NotificationRecipientServiceDep) -> NotificationsOut:
    """Who is emailed about a new incident, and whether the server can send mail at all."""
    return await service.overview()


@router.post("", response_model=RecipientOut, status_code=status.HTTP_201_CREATED)
async def create(
    data: RecipientCreate, admin: AdminUserDep, service: NotificationRecipientServiceDep, meta: RequestMetaDep
) -> RecipientOut:
    return await service.create(admin, data, meta)


@router.patch("/{recipient_id}", response_model=RecipientOut)
async def update(
    recipient_id: int,
    data: RecipientUpdate,
    admin: AdminUserDep,
    service: NotificationRecipientServiceDep,
    meta: RequestMetaDep,
) -> RecipientOut:
    return await service.update(admin, recipient_id, data, meta)


@router.delete("/{recipient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(
    recipient_id: int, admin: AdminUserDep, service: NotificationRecipientServiceDep, meta: RequestMetaDep
) -> None:
    await service.delete(admin, recipient_id, meta)


@router.post("/test", response_model=TestMailOut)
async def send_test(data: TestMailIn, admin: AdminUserDep, service: NotificationRecipientServiceDep) -> TestMailOut:
    """Sends a test message now: to `email`, or to every active recipient."""
    return await service.send_test(data)
