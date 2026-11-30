"""Исключения, используемые модулями проекта."""

from __future__ import annotations

import sqlite3


class ValidationError(ValueError):
    """Переданы данные, не проходящие валидацию репозитория."""


class CommentAlreadyExistsError(sqlite3.IntegrityError):
    """Комментарий с таким ID уже есть в базе данных."""
