"""Pagination, filtering and sorting helpers shared by list endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import Select, asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

MAX_PAGE_SIZE = 100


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


@dataclass(slots=True)
class Pagination:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def pagination_params(
    page: int = Query(1, ge=1, le=100_000),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
) -> Pagination:
    return Pagination(page=page, page_size=page_size)


def apply_sort(
    stmt: Select, model: Any, sort: str | None, allowed: dict[str, Any], default: str
) -> Select:
    field = (sort or default).lstrip("-")
    column = allowed.get(field, allowed[default.lstrip("-")])
    descending = (sort or default).startswith("-")
    return stmt.order_by(desc(column) if descending else asc(column))


async def paginate(
    session: AsyncSession,
    stmt: Select,
    pagination: Pagination,
    *,
    schema: Any,
    serializer=None,  # noqa: ANN001
) -> Page:
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int((await session.execute(count_stmt)).scalar_one())
    rows = (
        (await session.execute(stmt.offset(pagination.offset).limit(pagination.page_size)))
        .scalars()
        .all()
    )
    items = (
        [serializer(row) for row in rows]
        if serializer
        else [schema.model_validate(row) for row in rows]
    )
    pages = (total + pagination.page_size - 1) // pagination.page_size if total else 0
    return Page(
        items=items,
        meta=PageMeta(
            page=pagination.page,
            page_size=pagination.page_size,
            total=total,
            pages=pages,
            has_next=pagination.page < pages,
            has_prev=pagination.page > 1,
        ),
    )
