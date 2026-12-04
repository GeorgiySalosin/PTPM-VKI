import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.database import DatabaseRepository


class DatabaseRepositoryTestCase(unittest.TestCase):
    """Базовые тесты CRUD-операций DatabaseRepository."""

    def setUp(self) -> None:
        self.repo = DatabaseRepository(":memory:")
        self.addCleanup(self.repo.close)

    # add -----------------------------------------------------------------

    def test_add_saves_comment_and_returns_true(self) -> None:
        """Успешное добавление возвращает True и сохраняет все поля."""
        result = self.repo.add(1, "alice", "<p>Первый комментарий</p>")

        self.assertTrue(result)
        self.assertEqual(
            self.repo.get_by_id(1),
            {
                "id": 1,
                "name": "alice",
                "message": "<p>Первый комментарий</p>",
            },
        )

    def test_add_duplicate_id_raises_integrity_error(self) -> None:
        """Повторное добавление того же ID выбрасывает IntegrityError."""
        self.repo.add(1, "alice", "Первый текст")

        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.add(1, "bob", "Второй текст")

        # Старая запись не должна измениться после неудачной вставки.
        self.assertEqual(self.repo.get_by_id(1)["name"], "alice")
        self.assertEqual(self.repo.get_by_id(1)["message"], "Первый текст")

    def test_add_rejects_invalid_types(self) -> None:
        """Неверные типы аргументов приводят к TypeError."""
        with self.assertRaises(TypeError):
            self.repo.add("1", "alice", "text")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.repo.add(1, 123, "text")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.repo.add(1, "alice", None)  # type: ignore[arg-type]

    def test_add_rejects_too_long_strings(self) -> None:
        """Слишком длинные name/message отклоняются с ValueError."""
        with self.assertRaises(ValueError):
            self.repo.add(1, "n" * 257, "text")
        with self.assertRaises(ValueError):
            self.repo.add(1, "alice", "m" * 8097)

    def test_add_accepts_maximum_lengths(self) -> None:
        """Граничные значения 256 и 8096 символов допустимы."""
        name = "n" * 256
        message = "m" * 8096

        self.assertTrue(self.repo.add(1, name, message))
        self.assertEqual(self.repo.get_by_id(1)["name"], name)
        self.assertEqual(self.repo.get_by_id(1)["message"], message)

    # get_by_id -----------------------------------------------------------

    def test_get_by_id_returns_existing_comment(self) -> None:
        """По существующему ID возвращается словарь с полями записи."""
        self.repo.add(10, "alice", "Текст")

        comment = self.repo.get_by_id(10)

        self.assertIsNotNone(comment)
        self.assertEqual(comment["id"], 10)
        self.assertEqual(comment["name"], "alice")
        self.assertEqual(comment["message"], "Текст")

    def test_get_by_id_returns_none_for_missing_comment(self) -> None:
        """Для отсутствующего ID возвращается None."""
        self.assertIsNone(self.repo.get_by_id(999))

    # get_by_name ---------------------------------------------------------

    def test_get_by_name_returns_all_user_comments(self) -> None:
        """Возвращаются все записи пользователя в порядке ID."""
        self.repo.add(2, "alice", "Второй")
        self.repo.add(1, "alice", "Первый")
        self.repo.add(3, "bob", "Чужой")

        comments = self.repo.get_by_name("alice")

        self.assertEqual([comment["id"] for comment in comments], [1, 2])
        self.assertEqual([comment["message"] for comment in comments], ["Первый", "Второй"])

    def test_get_by_name_returns_empty_list_for_unknown_user(self) -> None:
        """Для неизвестного пользователя возвращается пустой список."""
        self.repo.add(1, "alice", "Текст")

        self.assertEqual(self.repo.get_by_name("nobody"), [])

    # update --------------------------------------------------------------

    def test_update_changes_existing_message(self) -> None:
        """Обновление существующей записи возвращает True и меняет текст."""
        self.repo.add(1, "alice", "Старый текст")

        result = self.repo.update(1, "Новый текст")

        self.assertTrue(result)
        self.assertEqual(self.repo.get_by_id(1)["message"], "Новый текст")

    def test_update_missing_comment_returns_false(self) -> None:
        """Обновление несуществующего ID возвращает False."""
        result = self.repo.update(999, "Новый текст")

        self.assertFalse(result)
        self.assertIsNone(self.repo.get_by_id(999))

    def test_update_rejects_too_long_message(self) -> None:
        """Слишком длинный новый текст отклоняется с ValueError."""
        self.repo.add(1, "alice", "Текст")

        with self.assertRaises(ValueError):
            self.repo.update(1, "m" * 8097)

        self.assertEqual(self.repo.get_by_id(1)["message"], "Текст")

    # delete --------------------------------------------------------------

    def test_delete_removes_existing_comment(self) -> None:
        """Удаление существующей записи возвращает True."""
        self.repo.add(1, "alice", "Текст")
        self.repo.add(2, "bob", "Другой текст")

        result = self.repo.delete(1)

        self.assertTrue(result)
        self.assertIsNone(self.repo.get_by_id(1))
        self.assertIsNotNone(self.repo.get_by_id(2))

    def test_delete_missing_comment_returns_false(self) -> None:
        """Удаление несуществующего ID возвращает False."""
        self.assertFalse(self.repo.delete(999))


class DatabaseRepositoryFileTestCase(unittest.TestCase):
    """Проверка сохранения данных в файловой базе."""

    def test_file_database_persists_between_connections(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "comments.sqlite"

            first = DatabaseRepository(db_path)
            first.add(1, "alice", "Текст")
            first.close()

            second = DatabaseRepository(db_path)
            try:
                self.assertEqual(second.get_by_id(1)["message"], "Текст")
            finally:
                second.close()


if __name__ == "__main__":
    unittest.main()
