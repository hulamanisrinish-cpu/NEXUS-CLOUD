"""Shared schema primitives."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}
    request_id: str = ""


class ErrorResponse(BaseModel):
    error: ErrorDetail


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int
    pages: int
    has_next: bool
    has_prev: bool


class Page[T](BaseModel):
    items: list[T]
    meta: PageMeta


class TimestampedModel(ORMModel):
    created_at: datetime
    updated_at: datetime | None = None
