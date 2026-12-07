import re
from typing import Any, Iterable, Optional
from urllib.parse import urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup, Tag



class ForumParser:
    """
    Извлекает комментарии со страниц Habr.

    Результат ``parse_page`` — список словарей с ключами ``id``, ``name`` и
    ``message`` (они совпадают с полями таблицы ``comments``):

    * ``id``      — целочисленный ID комментария;
    * ``name``    — логин автора;
    * ``message`` — текст комментария с внутренней HTML-разметкой.
    """

    DEFAULT_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://habr.com/",
        "Connection": "keep-alive",
    }

    #: Контейнеры комментариев: актуальная вёрстка Habr и запасные варианты.
    COMMENT_SELECTORS = (
        "article.tm-comment-thread__comment",
        "div.comment[id^='comment_']",
        "div.comment",
        "[data-comment-id]",
        "[id^='comment_']",
        "[id^='comment-'][data-comment-body]",
    )

    AUTHOR_SELECTORS = (
        "a.tm-user-info__username",
        ".tm-user-info__username",
        ".comment__author a",
        ".comment__author",
        "a.author",
        "[itemprop='creator']",
    )

    MESSAGE_SELECTORS = (
        ".tm-comment__body-content",
        ".comment__message",
        ".comment__text",
        ".message__text",
        "[itemprop='commentText']",
        ".message",
    )

    def __init__(self, timeout: float = 20.0) -> None:
        """
        :param timeout: таймаут HTTP-запроса в секундах.
        """
        self.timeout = timeout
        # User-Agent и другие заголовки снижают риск блокировки со стороны сайта.
        self.headers = dict(self.DEFAULT_HEADERS)

    def fetch_html(self, url: str) -> str:
        """Скачивает страницу и возвращает её HTML-код."""
        response = requests.get(url, headers=self.headers, timeout=self.timeout)
        response.raise_for_status()

        # Если сервер не указал кодировку, requests может выбрать ISO-8859-1.
        # Для Habr корректной кодировкой является UTF-8.
        if not response.encoding or response.encoding.lower() == "iso-8859-1":
            response.encoding = "utf-8"

        return response.text

    def parse_page(self, url: str) -> list[dict[str, Any]]:
        """
        Скачивает страницу по адресу *url* и возвращает список сообщений.

        На обычной странице статьи Habr комментарии подгружаются отдельно,
        поэтому если в HTML их не оказалось, парсер дополнительно запрашивает
        страницу ``<адрес статьи>/comments/``.
        """
        html = self.fetch_html(url)
        comments = self.parse_html(html)

        if not comments:
            comments_url = self._comments_url(url)
            if comments_url:
                comments = self.parse_html(self.fetch_html(comments_url))

        return comments

    def parse_html(self, html: str) -> list[dict[str, Any]]:
        """
        Разбирает готовый HTML-код и возвращает список сообщений.

        Метод удобно использовать в тестах с сохранёнными HTML-фикстурами.
        """
        soup = BeautifulSoup(html, "lxml")
        comments: list[dict[str, Any]] = []
        seen_ids: set[int] = set()

        for container in self._find_containers(soup):
            comment = self._parse_comment(container)
            if comment is None:
                continue

            comment_id = comment["id"]
            if comment_id in seen_ids:
                continue

            seen_ids.add(comment_id)
            comments.append(comment)

        return comments

    def save_to_db(
        self,
        parsed_data: Iterable[dict[str, Any]],
        repository: Any,
    ) -> int:
        """
        Сохраняет разобранные сообщения через ``DatabaseRepository.add``.

        :param parsed_data: результат ``parse_page`` (список словарей) или
            один словарь с ключами ``id``, ``name``, ``message``.
        :param repository: объект с методом
            ``add(comment_id, username, message)``.
        :return: количество успешно сохранённых записей.
        """
        if isinstance(parsed_data, dict):
            parsed_data = [parsed_data]

        saved = 0
        for item in parsed_data:
            # Основные ключи совпадают с полями БД; альтернативные имена
            # поддержаны на случай другого формата входных данных.
            comment_id = item.get("id", item.get("comment_id"))
            if comment_id is None:
                continue

            username = item.get("name", item.get("author"))
            message = item.get("message", item.get("text"))

            if repository.add(int(comment_id), username, message):
                saved += 1

        return saved

    def _find_containers(self, soup: BeautifulSoup) -> list[Tag]:
        """Находит контейнеры комментариев, не допуская дублей."""
        containers: list[Tag] = []
        seen_nodes: set[int] = set()

        for selector in self.COMMENT_SELECTORS:
            for node in soup.select(selector):
                node_id = id(node)
                if node_id in seen_nodes:
                    continue
                seen_nodes.add(node_id)
                containers.append(node)

        return containers

    def _parse_comment(self, container: Tag) -> Optional[dict[str, Any]]:
        """Извлекает данные одного комментария из его контейнера."""
        author_node = container.select_one(", ".join(self.AUTHOR_SELECTORS))
        message_node = container.select_one(", ".join(self.MESSAGE_SELECTORS))

        # Без текста и автора это не комментарий, а случайно совпавший элемент.
        if message_node is None and author_node is None:
            return None

        comment_id = self._extract_id(container)
        if comment_id is None:
            return None

        name = author_node.get_text(" ", strip=True) if author_node else None
        message = message_node.decode_contents().strip() if message_node else ""

        return {
            "id": comment_id,
            "name": name or None,
            "message": message,
        }

    @staticmethod
    def _extract_id(container: Tag) -> Optional[int]:
        """Достаёт числовой ID комментария из атрибутов или ссылок."""
        # Современная вёрстка: <article id="30709944">, а также
        # id="comment_30709944", data-comment-body="30709944".
        for attribute in ("id", "data-comment-body", "data-comment-id"):
            value = container.get(attribute)
            match = re.search(r"\d+", str(value)) if value else None
            if match:
                return int(match.group(0))

        # Ссылка-якорь внутри контейнера: <a id="comment_30709944">.
        for selector in ("a[id^='comment_']", "a[name^='comment_']"):
            anchor = container.select_one(selector)
            if anchor:
                value = anchor.get("id") or anchor.get("name")
                match = re.search(r"\d+", str(value)) if value else None
                if match:
                    return int(match.group(0))

        # Ссылка на комментарий: href="#comment_30709944".
        link = container.select_one("a[href*='#comment_']")
        if link:
            match = re.search(r"#comment_(\d+)", str(link.get("href", "")))
            if match:
                return int(match.group(1))

        return None

    @staticmethod
    def _comments_url(url: str) -> Optional[str]:
        """
        Возвращает адрес страницы комментариев для статьи Habr.

        Пример: ``/ru/articles/123/`` -> ``/ru/articles/123/comments/``.
        """
        parts = urlsplit(url)
        path = parts.path.rstrip("/")

        if path.endswith("/comments"):
            return None  # Это уже страница комментариев.

        if not re.search(r"/(?:articles|post)/\d+$", path):
            return None

        return urlunsplit(
            (parts.scheme, parts.netloc, f"{path}/comments/", parts.query, "")
        )
