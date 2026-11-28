"""Small database helpers."""

from __future__ import annotations

from typing import Any


def rowcount(result: Any) -> int:
    """Number of rows affected by a DML statement (0 when unavailable)."""
    return int(getattr(result, "rowcount", 0) or 0)
