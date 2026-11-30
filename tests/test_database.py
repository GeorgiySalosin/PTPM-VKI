"""Тесты модуля 1: DatabaseRepository."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.database import (
    MAX_MESSAGE_LENGTH,
    MAX_NAME_LENGTH,
    DatabaseRepository,
)
from src.exceptions import CommentAlreadyExistsError, ValidationError


class RepositoryTestCase(unittest.TestCase):
    """Общая настройка: каждый тест получает чистую БД в памяти."""

    def setUp(self) -> None:
        self.repo = DatabaseRepository(":memory:")
        self.addCleanup(self.repo.close)

    def add_sample(
        self,
        comment_id: int = 1,
        name: str = "alice",
        message: str = "Привет, <b>мир</b>!",
    ) -> None:
        self.repo.add(comment_id, name, message)


class AddTests(RepositoryTestCase):
    def test_add_returns_true_and_stores_record(self) -> None:
        self.assertTrue(self.repo.add(1, "alice", "Первый комментарий"))

        record = self.repo.get_by_id(1)
        self.assertIsNotNone(record)
        self.assertEqual(record["id"], 1)
        self.assertEqual(record["name"], "alice")
        self.assertEqual(record["message"], "Первый комментарий")

    def test_add_duplicate_id_raises(self) -> None:
        self.add_sample(1)

        with self.assertRaises(CommentAlreadyExistsError):
            self.repo.add(1, "bob", "Другой текст")

        # Исключение совместимо с sqlite3.IntegrityError.
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.add(1, "bob", "Другой текст")

    def test_add_rejects_too_long_name(self) -> None:
        with self.assertRaises(ValidationError):
            self.repo.add(1, "a" * (MAX_NAME_LENGTH + 1), "текст")

    def test_add_rejects_too_long_message(self) -> None:
        with self.assertRaises(ValidationError):
            self.repo.add(1, "alice", "x" * (MAX_MESSAGE_LENGTH + 1))

    def test_add_accepts_max_length_values(self) -> None:
        name = "a" * MAX_NAME_LENGTH
        message = "x" * MAX_MESSAGE_LENGTH

        self.assertTrue(self.repo.add(1, name, message))
        record = self.repo.get_by_id(1)
        self.assertEqual(len(record["name"]), MAX_NAME_LENGTH)
        self.assertEqual(len(record["message"]), MAX_MESSAGE_LENGTH)

    def test_add_rejects_wrong_types(self) -> None:
        with self.assertRaises(ValidationError):
            self.repo.add("1", "alice", "текст")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            self.repo.add(True, "alice", "текст")
        with self.assertRaises(ValidationError):
            self.repo.add(1, 123, "текст")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            self.repo.add(1, "alice", None)  # type: ignore[arg-type]

    def test_add_rejects_non_positive_id(self) -> None:
        for bad_id in (0, -1):
            with self.subTest(comment_id=bad_id):
                with self.assertRaises(ValidationError):
                    self.repo.add(bad_id, "alice", "текст")


class GetByIdTests(RepositoryTestCase):
    def test_get_by_id_returns_existing_record(self) -> None:
        self.add_sample(42, "carol", "<p>Текст</p>")

        record = self.repo.get_by_id(42)
        self.assertEqual(
            record, {"id": 42, "name": "carol", "message": "<p>Текст</p>"}
        )

    def test_get_by_id_returns_none_for_missing_record(self) -> None:
        self.assertIsNone(self.repo.get_by_id(999))

    def test_get_by_id_rejects_invalid_type(self) -> None:
        with self.assertRaises(ValidationError):
            self.repo.get_by_id("1")  # type: ignore[arg-type]


class GetByNameTests(RepositoryTestCase):
    def test_get_by_name_returns_all_records_in_id_order(self) -> None:
        self.add_sample(3, "alice", "третий")
        self.add_sample(1, "alice", "первый")
        self.add_sample(2, "bob", "чужой")

        records = self.repo.get_by_name("alice")
        self.assertEqual([record["id"] for record in records], [1, 3])
        self.assertEqual([record["message"] for record in records], ["первый", "третий"])

    def test_get_by_name_returns_empty_list_for_unknown_user(self) -> None:
        self.add_sample(1, "alice")
        self.assertEqual(self.repo.get_by_name("nobody"), [])

    def test_get_by_name_is_case_sensitive(self) -> None:
        self.add_sample(1, "Alice")
        self.assertEqual(self.repo.get_by_name("alice"), [])
        self.assertEqual(len(self.repo.get_by_name("Alice")), 1)

    def test_get_by_name_rejects_non_string(self) -> None:
        with self.assertRaises(ValidationError):
            self.repo.get_by_name(None)  # type: ignore[arg-type]


class UpdateTests(RepositoryTestCase):
    def test_update_changes_existing_message(self) -> None:
        self.add_sample(1, "alice", "старый текст")

        self.assertTrue(self.repo.update(1, "новый <i>текст</i>"))

        record = self.repo.get_by_id(1)
        self.assertEqual(record["message"], "новый <i>текст</i>")
        # Остальные поля не меняются.
        self.assertEqual(record["name"], "alice")

    def test_update_missing_id_returns_false(self) -> None:
        self.assertFalse(self.repo.update(12345, "текст"))
        self.assertEqual(self.repo.get_by_name("alice"), [])

    def test_update_rejects_too_long_message(self) -> None:
        self.add_sample(1)
        with self.assertRaises(ValidationError):
            self.repo.update(1, "x" * (MAX_MESSAGE_LENGTH + 1))
        self.assertEqual(self.repo.get_by_id(1)["message"], "Привет, <b>мир</b>!")

    def test_update_rejects_wrong_types(self) -> None:
        self.add_sample(1)
        with self.assertRaises(ValidationError):
            self.repo.update(1, 42)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            self.repo.update("1", "текст")  # type: ignore[arg-type]


class DeleteTests(RepositoryTestCase):
    def test_delete_removes_existing_record(self) -> None:
        self.add_sample(1)

        self.assertTrue(self.repo.delete(1))
        self.assertIsNone(self.repo.get_by_id(1))

    def test_delete_missing_id_returns_false(self) -> None:
        self.assertFalse(self.repo.delete(777))

    def test_delete_does_not_touch_other_records(self) -> None:
        self.add_sample(1, "alice")
        self.add_sample(2, "bob")

        self.assertTrue(self.repo.delete(1))
        self.assertIsNone(self.repo.get_by_id(1))
        self.assertIsNotNone(self.repo.get_by_id(2))

    def test_delete_twice_returns_false_second_time(self) -> None:
        self.add_sample(1)
        self.assertTrue(self.repo.delete(1))
        self.assertFalse(self.repo.delete(1))


class StorageTests(unittest.TestCase):
    def test_schema_enforces_length_limits_at_sql_level(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "forum.db"
            with DatabaseRepository(db_file):
                pass

            connection = sqlite3.connect(db_file)
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "INSERT INTO comments (id, name, message) VALUES (?, ?, ?)",
                        (1, "a" * (MAX_NAME_LENGTH + 1), "текст"),
                    )
            finally:
                connection.close()

    def test_data_survives_reconnect_to_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "nested" / "forum.db"

            with DatabaseRepository(db_file) as repo:
                repo.add(10, "alice", "сохранённый текст")

            with DatabaseRepository(db_file) as repo:
                record = repo.get_by_id(10)
                self.assertEqual(record["message"], "сохранённый текст")

    def test_context_manager_closes_connection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DatabaseRepository(Path(tmp) / "forum.db") as repo:
                repo.add(1, "alice", "текст")

            with self.assertRaises(sqlite3.ProgrammingError):
                repo.get_by_id(1)


if __name__ == "__main__":
    unittest.main()
