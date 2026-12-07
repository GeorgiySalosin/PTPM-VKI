"""Интеграционные тесты с реальными HTTP-запросами к habr.com.

Запуск:
    RUN_WEB_TESTS=1 python -m pytest tests/test_web_integration.py -v

Без RUN_WEB_TESTS=1 тесты пропускаются, чтобы не зависеть от сети в CI.
"""

import os
import socket
import unittest

import requests

from src.parser import ForumParser


RUN_WEB_TESTS = os.environ.get("RUN_WEB_TESTS") == "1"


def _has_network(host: str, port: int = 443, timeout: float = 3.0) -> bool:
    """Проверяет, что до хоста вообще можно установить TCP-соединение."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@unittest.skipUnless(
    RUN_WEB_TESTS,
    "Интеграционные тесты запускаются с RUN_WEB_TESTS=1",
)
class ForumParserWebIntegrationTestCase(unittest.TestCase):
    """Реальные запросы к habr.com без моков и фикстур."""

    # Известная статья Habr с большим количеством комментариев.
    # Можно заменить на любую актуальную статью — тест проверяет только
    # контракт, а не конкретные тексты.
    ARTICLE_URL = "https://habr.com/ru/articles/735438/"

    @classmethod
    def setUpClass(cls) -> None:
        if not _has_network("habr.com"):
            raise unittest.SkipTest("Нет доступа к habr.com")

    def setUp(self) -> None:
        # Даём сайту побольше времени: реальный ответ медленнее мока.
        self.parser = ForumParser(timeout=30.0)

    def test_fetch_html_returns_real_utf8_html(self) -> None:
        """fetch_html реально скачивает страницу и возвращает HTML в UTF-8."""
        html = self.parser.fetch_html(self.ARTICLE_URL)

        self.assertIsInstance(html, str)
        # Реальная страница Habr содержит заметный объём разметки.
        self.assertGreater(len(html), 10_000)
        self.assertIn("<html", html.lower())
        self.assertIn("habr", html.lower())
        # Кириллица должна декодироваться корректно (UTF-8, а не Latin-1).
        self.assertRegex(html, r"[А-Яа-я]")

    def test_parse_page_returns_comment_dicts_from_real_site(self) -> None:
        """parse_page на реальной странице возвращает список словарей-комментариев."""
        comments = self.parser.parse_page(self.ARTICLE_URL)

        self.assertIsInstance(comments, list)
        self.assertTrue(
            comments,
            "У выбранной статьи Habr должны быть комментарии",
        )

        ids = [c["id"] for c in comments]
        self.assertEqual(len(ids), len(set(ids)), "ID не должны дублироваться")

        for comment in comments:
            self.assertIsInstance(comment["id"], int)
            self.assertGreater(comment["id"], 0)
            self.assertTrue(
                comment["name"] is None or isinstance(comment["name"], str)
            )
            self.assertIsInstance(comment["message"], str)
            self.assertTrue(comment["message"].strip())

    def test_fetch_html_raises_http_error_for_missing_page(self) -> None:
        """На реальный 404 raise_for_status выбрасывает requests.HTTPError."""
        missing_url = "https://habr.com/ru/this-page-does-not-exist-1234567/"

        with self.assertRaises(requests.HTTPError):
            self.parser.fetch_html(missing_url)