"""Модуль 2. Парсер страниц форума."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup, FeatureNotFound

from .database import CommentRecord, DatabaseRepository

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
}

UNKNOWN_AUTHOR = "Аноним"

#: Элементы, которые могут быть контейнером одного сообщения.
POST_SELECTORS = (
    "[data-comment-id]",
    "[data-post-id]",
    "[data-message-id]",
    "[id^='comment-']",
    "[id^='post-']",
    "article.post",
    "div.post",
    "article.comment",
    "div.comment",
    "li.comment",
    "li.post",
)

_AUTHOR_SELECTORS = (
    "[itemprop='author']",
    ".post-author",
    ".comment-author",
    ".author-name",
    ".author",
    ".username",
    ".user-name",
    ".nickname",
    "a[rel='author']",
)

_MESSAGE_SELECTORS = (
    "[itemprop='text']",
    ".post-message",
    ".comment-message",
    ".comment-text",
    ".comment-content",
    ".post-content",
    ".post-body",
    ".message-body",
    ".message",
    ".content",
    ".text",
    ".body",
)

_ID_ATTRIBUTES = ("data-comment-id", "data-post-id", "data-message-id", "data-id")

#: Ссылка-ярлык на конкретное сообщение: "#comment-12", "/comment/12", "?post=12".
_PERMALINK_RE = re.compile(
    r"(?:comment|post|message|reply|showpost)[^0-9]{0,4}(\d+)", re.IGNORECASE
)

_PROFILE_MARKERS = (
    "/user/",
    "/users/",
    "/member/",
    "/members/",
    "/profile/",
    "/u/",
)


class ForumParser:
    """Извлекает сообщения со страниц форумов.

    Основная логика вынесена в :meth:`parse_html`, поэтому её можно
    проверять на сохранённых HTML-слепках без обращения к сети.
    """

    def __init__(
        self,
        headers: Mapping[str, str] | None = None,
        timeout: float = 15.0,
        session: requests.Session | None = None,
        parser: str = "lxml",
    ) -> None:
        self.headers = {**DEFAULT_HEADERS, **dict(headers or {})}
        self.timeout = timeout
        self.session = session if session is not None else requests.Session()
        self.parser = parser

    # ------------------------------------------------------------------
    # Публичный интерфейс
    # ------------------------------------------------------------------
    def parse_page(self, url: str) -> list[CommentRecord]:
        """Скачать страницу и извлечь из неё комментарии.

        :raises ValueError: URL не является http(s)-адресом.
        :raises requests.RequestException: сетевая ошибка или ответ 4xx/5xx.
        """
        self._validate_url(url)
        response = self.session.get(url, headers=self.headers, timeout=self.timeout)
        response.raise_for_status()
        return self.parse_html(self._response_text(response))

    def parse_html(self, html: str) -> list[CommentRecord]:
        """Извлечь комментарии из готового HTML-кода.

        Возвращает список словарей ``{"id", "name", "message"}`` в порядке
        появления на странице. Сообщения без ID пропускаются, повторяющиеся
        ID дедуплицируются. В ``message`` сохраняется внутренняя HTML-разметка.
        """
        if not isinstance(html, str):
            raise TypeError("html должен быть строкой")

        soup = self._make_soup(html)
        comments: list[CommentRecord] = []
        seen_ids: set[int] = set()

        for post in soup.select(", ".join(POST_SELECTORS)):
            comment_id = self._extract_id(post)
            if comment_id is None or comment_id in seen_ids:
                continue
            seen_ids.add(comment_id)
            comments.append(
                {
                    "id": comment_id,
                    "name": self._extract_author(post),
                    "message": self._extract_message(post),
                }
            )
        return comments

    def save_to_db(
        self,
        parsed_data: Mapping[str, Any] | Iterable[Mapping[str, Any]],
        repository: DatabaseRepository,
    ) -> int:
        """Сохранить разобранные комментарии в репозиторий.

        Уже существующие ID пропускаются, поэтому повторный вызов не создаёт
        дубликатов. Возвращает количество добавленных записей.
        """
        if isinstance(parsed_data, Mapping):
            records: list[Mapping[str, Any]] = [parsed_data]
        else:
            records = list(parsed_data)

        saved = 0
        for record in records:
            try:
                comment_id = record["id"]
                name = record["name"]
                message = record["message"]
            except (KeyError, TypeError) as exc:
                raise ValueError(
                    f"Некорректная запись комментария: {record!r}"
                ) from exc

            if repository.get_by_id(comment_id) is not None:
                continue
            repository.add(comment_id, name, message)
            saved += 1
        return saved

    def parse_and_save(self, url: str, repository: DatabaseRepository) -> int:
        """Скачать страницу, разобрать её и сохранить новые записи."""
        return self.save_to_db(self.parse_page(url), repository)

    # ------------------------------------------------------------------
    # Внутренние помощники
    # ------------------------------------------------------------------
    @staticmethod
    def _validate_url(url: object) -> str:
        if not isinstance(url, str):
            raise ValueError(f"URL должен быть строкой, получено {type(url).__name__}")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"Некорректный URL: {url!r}")
        return url

    def _make_soup(self, html: str) -> BeautifulSoup:
        try:
            return BeautifulSoup(html, self.parser)
        except FeatureNotFound:
            # Если lxml не установлен, остаёмся работоспособными.
            return BeautifulSoup(html, "html.parser")

    @staticmethod
    def _response_text(response: requests.Response) -> str:
        # requests по умолчанию ставит ISO-8859-1, если charset не указан.
        encoding = (response.encoding or "").lower()
        if not encoding or encoding == "iso-8859-1":
            response.encoding = response.apparent_encoding or "utf-8"
        return response.text

    @staticmethod
    def _extract_id(post: Any) -> int | None:
        for attribute in _ID_ATTRIBUTES:
            value = post.get(attribute)
            if value:
                match = re.search(r"\d+", str(value))
                if match:
                    return int(match.group())

        element_id = (post.get("id") or "").strip()
        if element_id:
            match = re.search(r"(\d+)$", element_id)
            if match:
                return int(match.group(1))

        for anchor in post.select("a[href]"):
            match = _PERMALINK_RE.search(anchor.get("href") or "")
            if match:
                return int(match.group(1))
        return None

    @staticmethod
    def _extract_author(post: Any) -> str:
        for attribute in ("data-author", "data-username", "data-user"):
            value = post.get(attribute)
            if value and str(value).strip():
                return _normalize_space(str(value))

        for selector in _AUTHOR_SELECTORS:
            node = post.select_one(selector)
            if node is not None:
                text = _normalize_space(node.get_text(" ", strip=True))
                if text:
                    return text

        # Запасной вариант: ссылка на профиль пользователя.
        for anchor in post.select("a[href]"):
            href = (anchor.get("href") or "").lower()
            if any(marker in href for marker in _PROFILE_MARKERS):
                text = _normalize_space(anchor.get_text(" ", strip=True))
                if text:
                    return text
        return UNKNOWN_AUTHOR

    @staticmethod
    def _extract_message(post: Any) -> str:
        for selector in _MESSAGE_SELECTORS:
            node = post.select_one(selector)
            if node is None:
                continue
            content = node.decode_contents().strip()
            if content:
                return content
        return ""


def _normalize_space(text: str) -> str:
    return " ".join(text.split())
