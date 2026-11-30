"""Модуль 1. Репозиторий для хранения сообщений форума в SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import TypedDict

from .exceptions import CommentAlreadyExistsError, ValidationError

MAX_NAME_LENGTH = 256
MAX_MESSAGE_LENGTH = 8096

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS comments (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL CHECK (length(name) <= {MAX_NAME_LENGTH}),
    message TEXT NOT NULL CHECK (length(message) <= {MAX_MESSAGE_LENGTH})
);
"""


class CommentRecord(TypedDict):
    """Запись таблицы ``comments`` в виде словаря."""

    id: int
    name: str
    message: str


class DatabaseRepository:
    """Репозиторий комментариев поверх SQLite.

    Параметр ``db_path`` — путь к файлу базы данных либо строка
    ``":memory:"`` для временной базы, которая живёт только в памяти
    процесса (удобно в тестах).
    """

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            # Создаём родительские каталоги, чтобы не падать на новом пути.
            Path(self._db_path).expanduser().resolve().parent.mkdir(
                parents=True, exist_ok=True
            )

        self._connection = sqlite3.connect(self._db_path)
        self._connection.row_factory = sqlite3.Row
        with self._connection:
            self._connection.executescript(_SCHEMA)

    # ------------------------------------------------------------------
    # Публичный интерфейс
    # ------------------------------------------------------------------
    @property
    def db_path(self) -> str:
        """Путь, с которым был открыт репозиторий."""
        return self._db_path

    def get_by_id(self, comment_id: int) -> CommentRecord | None:
        """Вернуть запись по ID или ``None``, если её нет."""
        comment_id = self._validate_comment_id(comment_id)
        row = self._connection.execute(
            "SELECT id, name, message FROM comments WHERE id = ?",
            (comment_id,),
        ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def get_by_name(self, username: str) -> list[CommentRecord]:
        """Вернуть все записи пользователя ``username`` (в порядке ID)."""
        username = self._validate_name(username)
        rows = self._connection.execute(
            "SELECT id, name, message FROM comments "
            "WHERE name = ? ORDER BY id",
            (username,),
        ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def add(self, comment_id: int, username: str, message: str) -> bool:
        """Добавить комментарий.

        :raises ValidationError: неверный тип или превышена длина строки.
        :raises CommentAlreadyExistsError: запись с таким ID уже существует.
        """
        comment_id = self._validate_comment_id(comment_id)
        username = self._validate_name(username)
        message = self._validate_message(message)

        try:
            with self._connection:
                self._connection.execute(
                    "INSERT INTO comments (id, name, message) VALUES (?, ?, ?)",
                    (comment_id, username, message),
                )
        except sqlite3.IntegrityError as exc:
            raise CommentAlreadyExistsError(
                f"Комментарий с id={comment_id} уже существует"
            ) from exc
        return True

    def update(self, comment_id: int, new_message: str) -> bool:
        """Обновить текст комментария.

        Возвращает ``True``, если запись найдена и обновлена, и ``False``,
        если записи с таким ID нет.

        :raises ValidationError: неверный тип или превышена длина строки.
        """
        comment_id = self._validate_comment_id(comment_id)
        new_message = self._validate_message(new_message)

        with self._connection:
            cursor = self._connection.execute(
                "UPDATE comments SET message = ? WHERE id = ?",
                (new_message, comment_id),
            )
        return cursor.rowcount > 0

    def delete(self, comment_id: int) -> bool:
        """Удалить комментарий.

        Возвращает ``True``, если запись удалена, и ``False``, если её нет.
        """
        comment_id = self._validate_comment_id(comment_id)
        with self._connection:
            cursor = self._connection.execute(
                "DELETE FROM comments WHERE id = ?", (comment_id,)
            )
        return cursor.rowcount > 0

    def close(self) -> None:
        """Закрыть соединение с базой данных."""
        try:
            self._connection.close()
        except sqlite3.ProgrammingError:
            # Повторный close() не должен падать.
            pass

    def __enter__(self) -> "DatabaseRepository":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Внутренние помощники
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> CommentRecord:
        return {
            "id": row["id"],
            "name": row["name"],
            "message": row["message"],
        }

    @staticmethod
    def _validate_comment_id(comment_id: object) -> int:
        # bool — подкласс int, но идентификатором сообщения быть не может.
        if isinstance(comment_id, bool) or not isinstance(comment_id, int):
            raise ValidationError(
                f"comment_id должен быть целым числом, получено {type(comment_id).__name__}"
            )
        if comment_id <= 0:
            raise ValidationError("comment_id должен быть положительным числом")
        return comment_id

    @staticmethod
    def _validate_name(username: object) -> str:
        if not isinstance(username, str):
            raise ValidationError(
                f"username должен быть строкой, получено {type(username).__name__}"
            )
        if len(username) > MAX_NAME_LENGTH:
            raise ValidationError(
                f"username не должен превышать {MAX_NAME_LENGTH} символов"
            )
        return username

    @staticmethod
    def _validate_message(message: object) -> str:
        if not isinstance(message, str):
            raise ValidationError(
                f"message должен быть строкой, получено {type(message).__name__}"
            )
        if len(message) > MAX_MESSAGE_LENGTH:
            raise ValidationError(
                f"message не должен превышать {MAX_MESSAGE_LENGTH} символов"
            )
        return message
