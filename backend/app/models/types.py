"""Portable SQLAlchemy column types for SQLite (with JSON embedding storage)."""

import json
from typing import Any

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator


class EmbeddingVector(TypeDecorator[list[float]]):
    """Stores float embedding vectors as JSON text in SQLite."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: list[float] | None, dialect: Any) -> str | None:
        if value is None:
            return None
        return json.dumps([float(x) for x in value])

    def process_result_value(self, value: str | list[float] | None, dialect: Any) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, list):
            return [float(x) for x in value]
        parsed = json.loads(value)
        return [float(x) for x in parsed] if isinstance(parsed, list) else None
