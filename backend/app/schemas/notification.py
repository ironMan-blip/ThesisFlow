from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    link: str | None
    created_at: datetime
    read: bool


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]  # newest first, the latest ones only
    email_notifications: bool
    waiting: dict[str, int]  # open work per tool, e.g. {"theses": 2}: stays until done, read or not


class EmailSettingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email_notifications: bool
