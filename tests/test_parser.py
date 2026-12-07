import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.database import DatabaseRepository
from src.parser import ForumParser

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class ForumParserTestCase(unittest.TestCase):
    """Тесты извлечения данных и сохранения результата."""

    def setUp(self) -> None:
        self.parser = ForumParser()
        self.comments_html = (FIXTURES_DIR / "habr_comments.html").read_text(
            encoding="utf-8"
        )
        self.legacy_html = (FIXTURES_DIR / "habr_legacy_comments.html").read_text(
            encoding="utf-8"
        )

    def test_parse_html_extracts_id_name_and_message(self) -> None:
        """Из фикстуры извлекаются все комментарии с ID и логинами."""
        comments = self.parser.parse_html(self.comments_html)

        self.assertEqual([comment["id"] for comment in comments], [1001, 1002, 1003])
        self.assertEqual(
            [comment["name"] for comment in comments],
            ["alice", "bob", "charlie"],
        )
        self.assertTrue(all(comment["message"] for comment in comments))

    def test_parse_html_preserves_internal_markup(self) -> None:
        """В message сохраняются теги, ссылки и переносы строк."""
        comments = self.parser.parse_html(self.comments_html)
        by_id = {comment["id"]: comment for comment in comments}

        self.assertIn("<strong>комментарий</strong>", by_id[1001]["message"])
        self.assertIn(
            '<a href="https://example.com">Ссылка</a>',
            by_id[1001]["message"],
        )
        self.assertIn("<em>Боба</em>", by_id[1002]["message"])
        self.assertIn("<br", by_id[1003]["message"])

    def test_parse_html_supports_legacy_markup(self) -> None:
        """Парсер понимает старую разметку комментариев Habr."""
        comments = self.parser.parse_html(self.legacy_html)

        self.assertEqual([comment["id"] for comment in comments], [2001, 2002])
        self.assertEqual(comments[0]["name"], "legacy_user")
        self.assertIn("Старый <i>формат</i>", comments[0]["message"])

    def test_parse_html_skips_duplicate_ids_and_service_blocks(self) -> None:
        """Дубли ID отбрасываются, служебные comment_* блоки игнорируются."""
        html = """
        <html><body>
          <article class="tm-comment-thread__comment" id="42">
            <a class="tm-user-info__username">first</a>
            <div class="tm-comment__body-content">Первый</div>
          </article>
          <article class="tm-comment-thread__comment" id="42">
            <a class="tm-user-info__username">second</a>
            <div class="tm-comment__body-content">Дубликат</div>
          </article>
          <div id="comment_notice">Служебный блок без номера</div>
        </body></html>
        """

        comments = self.parser.parse_html(html)

        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["id"], 42)
        self.assertEqual(comments[0]["name"], "first")

    def test_save_to_db_writes_parsed_comments(self) -> None:
        """save_to_db передаёт все комментарии в DatabaseRepository."""
        comments = self.parser.parse_html(self.comments_html)
        repo = DatabaseRepository(":memory:")
        self.addCleanup(repo.close)

        saved = self.parser.save_to_db(comments, repo)

        self.assertEqual(saved, 3)
        self.assertEqual(len(repo.get_by_name("alice")), 1)
        self.assertEqual(
            repo.get_by_id(1001)["message"],
            {comment["id"]: comment for comment in comments}[1001]["message"],
        )

    def test_parse_page_sends_headers(self) -> None:
        """parse_page скачивает HTML через requests с User-Agent."""
        response = Mock()
        response.text = self.comments_html
        response.encoding = "utf-8"
        response.raise_for_status.return_value = None

        with patch("src.parser.requests.get", return_value=response) as mock_get:
            comments = self.parser.parse_page(
                "https://habr.com/ru/articles/123/comments/"
            )

        self.assertEqual(len(comments), 3)
        mock_get.assert_called_once()
        url = mock_get.call_args.args[0]
        headers = mock_get.call_args.kwargs["headers"]
        self.assertEqual(url, "https://habr.com/ru/articles/123/comments/")
        self.assertIn("User-Agent", headers)
        self.assertEqual(headers["User-Agent"], ForumParser.DEFAULT_HEADERS["User-Agent"])

    def test_parse_page_falls_back_to_comments_page(self) -> None:
        """Если в статье нет комментариев, запрашивается /comments/."""
        empty_article_html = "<html><body><h1>Статья без комментариев</h1></body></html>"

        with patch.object(
            self.parser,
            "fetch_html",
            side_effect=[empty_article_html, self.comments_html],
        ) as mock_fetch:
            comments = self.parser.parse_page(
                "https://habr.com/ru/articles/123/"
            )

        self.assertEqual(len(comments), 3)
        self.assertEqual(
            [call.args[0] for call in mock_fetch.call_args_list],
            [
                "https://habr.com/ru/articles/123/",
                "https://habr.com/ru/articles/123/comments/",
            ],
        )


if __name__ == "__main__":
    unittest.main()
