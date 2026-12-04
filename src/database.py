import sqlite3
from pathlib import Path
from typing import Any, Optional, Union



class DatabaseRepository:
    """
    Класс для работы с таблицей ``comments`` в базе данных SQLite.

    Таблица содержит три поля:

    * ``id``      — INTEGER PRIMARY KEY, ID сообщения;
    * ``name``    — TEXT NOT NULL, логин автора (до 256 символов);
    * ``message`` — TEXT NOT NULL, текст сообщения (до 8096 символов).
    """

    MAX_NAME_LENGTH = 256
    MAX_MESSAGE_LENGTH = 8096

    def __init__(self, db_path: Union[str, Path] = ":memory:") -> None:
        """
        :param db_path: путь к файлу БД или строка ``":memory:"`` для
            временной базы в памяти.
        """
        self.db_path = str(db_path)
        self._create_parent_directory()
        self.connection = sqlite3.connect(self.db_path)
        self.connection.row_factory = sqlite3.Row
        self._create_table()

    def _create_parent_directory(self) -> None:
        """Создаёт каталог для файла БД, если его ещё нет."""
        if self.db_path == ":memory:":
            return

        parent = Path(self.db_path).expanduser().resolve().parent
        parent.mkdir(parents=True, exist_ok=True)

    def _create_table(self) -> None:
        """Создаёт таблицу ``comments`` при первом запуске."""
        with self.connection:
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS comments (
                    id      INTEGER PRIMARY KEY,
                    name    TEXT NOT NULL
                            CHECK (length(name) <= 256),
                    message TEXT NOT NULL
                            CHECK (length(message) <= 8096)
                )
                """
            )

    def get_by_id(self, comment_id: int) -> Optional[dict[str, Any]]:
        """
        Возвращает запись по ID или ``None``, если записи нет.
        """
        self._validate_id(comment_id)

        row = self.connection.execute(
            "SELECT id, name, message FROM comments WHERE id = ?",
            (comment_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def get_by_name(self, username: str) -> list[dict[str, Any]]:
        """
        Возвращает все записи пользователя *username*.

        Если записей нет, возвращается пустой список.
        """
        if not isinstance(username, str):
            raise TypeError("username должен быть строкой")

        rows = self.connection.execute(
            """
            SELECT id, name, message
            FROM comments
            WHERE name = ?
            ORDER BY id
            """,
            (username,),
        ).fetchall()

        return [dict(row) for row in rows]

    def add(self, comment_id: int, username: str, message: str) -> bool:
        """
        Добавляет новую запись и возвращает ``True``.

        При дублировании ID выбрасывается ``sqlite3.IntegrityError``.
        Некорректные типы или слишком длинные строки приводят к
        ``TypeError``/``ValueError``.
        """
        self._validate_id(comment_id)
        self._validate_name(username)
        self._validate_message(message)

        with self.connection:
            self.connection.execute(
                "INSERT INTO comments (id, name, message) VALUES (?, ?, ?)",
                (comment_id, username, message),
            )

        return True

    def update(self, comment_id: int, new_message: str) -> bool:
        """
        Изменяет текст существующей записи.

        Возвращает ``True``, если запись обновлена, и ``False``, если записи
        с таким ID нет.
        """
        self._validate_id(comment_id)
        self._validate_message(new_message)

        with self.connection:
            cursor = self.connection.execute(
                "UPDATE comments SET message = ? WHERE id = ?",
                (new_message, comment_id),
            )

        return cursor.rowcount > 0

    def delete(self, comment_id: int) -> bool:
        """
        Удаляет запись по ID.

        Возвращает ``True``, если запись была удалена, и ``False``, если
        записи с таким ID нет.
        """
        self._validate_id(comment_id)

        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM comments WHERE id = ?",
                (comment_id,),
            )

        return cursor.rowcount > 0

    def close(self) -> None:
        """Закрывает соединение с базой данных."""
        self.connection.close()

    def __enter__(self) -> "DatabaseRepository":
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    @staticmethod
    def _validate_id(comment_id: int) -> None:
        if isinstance(comment_id, bool) or not isinstance(comment_id, int):
            raise TypeError("comment_id должен быть целым числом")

    @classmethod
    def _validate_name(cls, username: str) -> None:
        if not isinstance(username, str):
            raise TypeError("username должен быть строкой")
        if len(username) > cls.MAX_NAME_LENGTH:
            raise ValueError(
                f"Длина username не должна превышать {cls.MAX_NAME_LENGTH} символов"
            )

    @classmethod
    def _validate_message(cls, message: str) -> None:
        if not isinstance(message, str):
            raise TypeError("message должен быть строкой")
        if len(message) > cls.MAX_MESSAGE_LENGTH:
            raise ValueError(
                f"Длина message не должна превышать {cls.MAX_MESSAGE_LENGTH} символов"
            )
