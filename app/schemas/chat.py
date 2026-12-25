import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SendMessageRequest(BaseModel):
    content: str = Field(default="", max_length=2000)
    action: Literal["confirm_order"] | None = None   # set by the UI's Confirm button

    @model_validator(mode="after")
    def _need_content(self):
        if self.action is None and not self.content.strip():
            raise ValueError("content must not be empty")
        return self


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    seq: int
    role: str
    content: str | None
    tool_name: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    data: dict[str, Any] | None = None
    created_at: datetime