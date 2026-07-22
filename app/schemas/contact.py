"""Pydantic-схемы запроса/ответа для формы обратной связи."""
import re

from pydantic import BaseModel, EmailStr, Field, field_validator

# Телефон: опционально, но если пришёл — базовая проверка формата.
_PHONE_RE = re.compile(r"^\+?[0-9\s\-()]{7,20}$")


class ContactIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    email: EmailStr
    comment: str = Field(min_length=1, max_length=2000)

    @field_validator("name", "comment")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("не должно быть пустым")
        return v

    @field_validator("phone")
    @classmethod
    def _valid_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if not _PHONE_RE.match(v):
            raise ValueError("некорректный номер телефона")
        return v


class AIResult(BaseModel):
    sentiment: str
    category: str
    priority: str
    reply: str


class ContactOut(BaseModel):
    status: str
    submission_id: str
    ai: AIResult
    ai_available: bool
    email_sent: bool
