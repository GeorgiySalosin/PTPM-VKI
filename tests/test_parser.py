"""Тесты модуля 2: ForumParser."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from src.database import DatabaseRepository
from src.parser import ForumParser, UNKNOWN_AUTHOR

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_response(html: str = "", status_code: int = 200) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.text = html
    response.encoding = "utf-8"
    response.apparent_encoding = "utf-8"
    response.raise_for_status.return_value = None
    return response


class ParseHtmlTests(unittest.TestCase):
    """Проверка разбора сохранённого HTML-слепка (без сети)."""

    def setUp(self) -> None:
        self.parser = ForumParser()
        self.comments = self.parser.parse_html(read_fixture("forum_page.html"))

    def test_extracts_all_comments_in_page_order(self) -> None:
        self.assertEqual([comment["id"] for comment in self.comments], [101, 102, 103])

    def test_extracts_author_names(self) -> None:
        self.assertEqual(
            [comment["name"] for comment in self.comments],
            ["alice", "bob", "carol"],
        )

    def test_extracts_message_with_inner_html(self) -> None:
        first, second, third = self.comments

        self.assertIn("<strong>BeautifulSoup</strong>", first["message"])
        self.assertIn('<code>soup.select("div.post")</code>', first["message"])
        self.assertIn("<em>динамическими</em>", second["message"])
        self.assertIn('<a href="/rules">правила</a>', second["message"])
        self.assertIn("<blockquote", third["message"])
        self.assertIn("Selenium или Playwright", third["message"])

    def test_does_not_mix_author_into_message(self) -> None:
        first = self.comments[0]
        self.assertNotIn("alice", first["message"])
        self.assertTrue(first["message"].startswith("<p>"))

    def test_ignores_elements_that_only_look_like_posts(self) -> None:
        ids = [comment["id"] for comment in self.comments]
        # .comment-count и ссылка из сайдбара не должны стать комментариями.
        self.assertNotIn(999, ids)
        self.assertEqual(len(ids), 3)

    def test_empty_page_returns_empty_list(self) -> None:
        comments = self.parser.parse_html(read_fixture("forum_page_empty.html"))
        self.assertEqual(comments, [])

    def test_skips_posts_without_id_and_uses_author_fallback(self) -> None:
        comments = self.parser.parse_html(read_fixture("forum_page_invalid.html"))

        self.assertEqual([comment["id"] for comment in comments], [201, 202])
        self.assertEqual(comments[0]["name"], UNKNOWN_AUTHOR)
        self.assertIn("Валидное сообщение", comments[0]["message"])
        self.assertEqual(comments[1]["name"], "dave")
        self.assertEqual(comments[1]["message"], "")

    def test_rejects_non_string_html(self) -> None:
        with self.assertRaises(TypeError):
            self.parser.parse_html(None)  # type: ignore[arg-type]

    def test_custom_parser_backend(self) -> None:
        parser = ForumParser(parser="html.parser")
        comments = parser.parse_html(read_fixture("forum_page.html"))
        self.assertEqual([comment["id"] for comment in comments], [101, 102, 103])


class ParsePageTests(unittest.TestCase):
    """Проверка сетевого слоя через mock (сеть не используется)."""

    URL = "https://forum.example.com/topic/42"

    def setUp(self) -> None:
        self.parser = ForumParser()
        self.html = read_fixture("forum_page.html")

    @patch("requests.Session.get")
    def test_parse_page_returns_comments_and_sends_headers(
        self, mock_get: MagicMock
    ) -> None:
        mock_get.return_value = make_response(self.html)

        comments = self.parser.parse_page(self.URL)

        self.assertEqual([comment["id"] for comment in comments], [101, 102, 103])
        mock_get.assert_called_once()
        args, kwargs = mock_get.call_args
        self.assertEqual(args[0], self.URL)
        self.assertIn("User-Agent", kwargs["headers"])
        self.assertIn("Mozilla", kwargs["headers"]["User-Agent"])
        self.assertEqual(kwargs["timeout"], self.parser.timeout)

    @patch("requests.Session.get")
    def test_parse_page_merges_custom_headers(self, mock_get: MagicMock) -> None:
        mock_get.return_value = make_response(self.html)
        parser = ForumParser(headers={"X-Lab": "parser"}, timeout=5)

        parser.parse_page(self.URL)

        _, kwargs = mock_get.call_args
        self.assertEqual(kwargs["headers"]["X-Lab"], "parser")
        self.assertIn("User-Agent", kwargs["headers"])
        self.assertEqual(kwargs["timeout"], 5)

    @patch("requests.Session.get")
    def test_parse_page_propagates_http_error(self, mock_get: MagicMock) -> None:
        response = make_response(status_code=404)
        response.raise_for_status.side_effect = requests.HTTPError("404 Client Error")
        mock_get.return_value = response

        with self.assertRaises(requests.HTTPError):
            self.parser.parse_page(self.URL)

    def test_parse_page_rejects_invalid_url(self) -> None:
        for url in ("", "not-a-url", "ftp://forum.example.com/topic/1", "https://"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    self.parser.parse_page(url)

    @patch("requests.Session.get")
    def test_parse_page_uses_apparent_encoding(self, mock_get: MagicMock) -> None:
        response = make_response(self.html)
        response.encoding = "ISO-8859-1"
        response.apparent_encoding = "utf-8"
        mock_get.return_value = response

        comments = self.parser.parse_page(self.URL)

        self.assertEqual(comments[0]["name"], "alice")
        self.assertEqual(response.encoding, "utf-8")


class SaveToDbTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = DatabaseRepository(":memory:")
        self.addCleanup(self.repo.close)
        self.parser = ForumParser()
        self.comments = self.parser.parse_html(read_fixture("forum_page.html"))

    def test_saves_all_parsed_comments(self) -> None:
        saved = self.parser.save_to_db(self.comments, self.repo)

        self.assertEqual(saved, 3)
        record = self.repo.get_by_id(101)
        self.assertEqual(record["name"], "alice")
        self.assertIn("<strong>BeautifulSoup</strong>", record["message"])
        self.assertEqual(len(self.repo.get_by_name("bob")), 1)

    def test_repeated_save_does_not_create_duplicates(self) -> None:
        self.assertEqual(self.parser.save_to_db(self.comments, self.repo), 3)
        self.assertEqual(self.parser.save_to_db(self.comments, self.repo), 0)

        self.assertEqual(len(self.repo.get_by_name("alice")), 1)
        self.assertEqual(len(self.repo.get_by_name("bob")), 1)
        self.assertEqual(len(self.repo.get_by_name("carol")), 1)

    def test_accepts_single_record(self) -> None:
        saved = self.parser.save_to_db(
            {"id": 500, "name": "eve", "message": "<p>Один</p>"}, self.repo
        )

        self.assertEqual(saved, 1)
        self.assertEqual(self.repo.get_by_id(500)["name"], "eve")

    def test_rejects_incomplete_record(self) -> None:
        with self.assertRaises(ValueError):
            self.parser.save_to_db({"id": 1}, self.repo)

    def test_does_not_save_invalid_parsed_record(self) -> None:
        comments = self.parser.parse_html(read_fixture("forum_page_invalid.html"))
        saved = self.parser.save_to_db(comments, self.repo)

        # Запись без ID отброшена парсером, остальные две сохранены.
        self.assertEqual(saved, 2)
        self.assertEqual(self.repo.get_by_id(201)["name"], UNKNOWN_AUTHOR)
        self.assertEqual(self.repo.get_by_id(202)["name"], "dave")


if __name__ == "__main__":
    unittest.main()
