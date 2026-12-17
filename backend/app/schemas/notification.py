from datetime import datetime

from pydantic import BaseModel, ConfigDict, computed_field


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

    @computed_field
    @property
    def waiting_total(self) -> int:
        return sum(self.waiting.values())

    @computed_field
    @property
    def badge(self) -> int:  # the bell's count: unread alerts plus open work
        return self.unread + self.waiting_total


class EmailSettingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email_notifications: bool
