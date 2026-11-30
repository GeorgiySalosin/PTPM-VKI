# Лабораторная работа: парсинг форума и тестирование на Python

Учебный проект по автоматизированному сбору данных и модульному тестированию.
Состоит из трёх независимых слоёв:

1. **`src/database.py`** — репозиторий комментариев поверх встроенного SQLite.
2. **`src/parser.py`** — парсер HTML-страниц форума на `requests` + `BeautifulSoup`.
3. **`tests/`** — 44 автоматических теста на `unittest`, не зависящих от сети.

## 📂 Структура проекта

```
lab_parser_unittest/
├── .gitignore
├── README.md
├── requirements.txt
├── src/
│   ├── __init__.py          # удобные импорты пакета
│   ├── database.py          # DatabaseRepository
│   ├── exceptions.py        # ValidationError, CommentAlreadyExistsError
│   └── parser.py            # ForumParser
└── tests/
    ├── __init__.py
    ├── test_database.py     # тесты репозитория (25)
    ├── test_parser.py       # тесты парсера (19)
    └── fixtures/
        ├── forum_page.html          # слепок страницы с тремя сообщениями
        ├── forum_page_empty.html    # страница без сообщений
        └── forum_page_invalid.html  # битая разметка / отсутствующие поля
```

## 🚀 Установка и запуск

Из корня проекта:

```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Linux / macOS

pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Ожидаемый результат:

```
Ran 44 tests in 0.2s

OK
```

Можно запускать и отдельные модули:

```bash
python -m unittest tests.test_database -v
python -m unittest tests.test_parser -v
```

## 🗄️ Модуль 1. DatabaseRepository

Хранит данные в таблице `comments`:

| Поле      | Тип и ограничения                                  |
|-----------|----------------------------------------------------|
| `id`      | `INTEGER PRIMARY KEY` — ID сообщения на форуме     |
| `name`    | `TEXT NOT NULL`, не длиннее 256 символов           |
| `message` | `TEXT NOT NULL`, не длиннее 8096 символов, HTML    |

Ограничения длины продублированы на двух уровнях: в Python-валидации
(понятные исключения) и в `CHECK`-констрейнтах SQLite (защита от записи
в обход репозитория).

### Интерфейс

| Метод | Поведение |
|-------|-----------|
| `DatabaseRepository(path)` | Путь к файлу БД или `":memory:"` для тестов |
| `get_by_id(comment_id)` | Словарь `{"id", "name", "message"}` или `None` |
| `get_by_name(username)` | Список словарей, отсортированный по `id` |
| `add(comment_id, username, message)` | `True`; при дубликате ID — `CommentAlreadyExistsError` |
| `update(comment_id, new_message)` | `True`, если запись обновлена, `False`, если ID не найден |
| `delete(comment_id)` | `True`, если запись удалена, `False`, если ID не найден |

`add`/`update` бросают `ValidationError` (подкласс `ValueError`) при неверном
типе данных, неположительном ID или превышении длины строки.
`CommentAlreadyExistsError` наследуется от `sqlite3.IntegrityError`, поэтому
его можно ловить и как ошибку SQLite. Репозиторий поддерживает `with`:

```python
from src.database import DatabaseRepository

with DatabaseRepository("forum.db") as repo:
    repo.add(101, "alice", "<p>Привет, <strong>мир</strong>!</p>")
    print(repo.get_by_id(101))
    print(repo.get_by_name("alice"))
```

## 🌐 Модуль 2. ForumParser

- Скачивает страницу через `requests.Session` с обязательным `User-Agent`,
  `Accept` и `Accept-Language`.
- Разбирает HTML через `BeautifulSoup` (`lxml`, с откатом на `html.parser`).
- `parse_page(url)` → список `{"id", "name", "message"}`.
- `parse_html(html)` — тот же разбор без сети: именно его используют тесты
  на сохранённых слепках.
- `save_to_db(parsed_data, repository)` — сохраняет записи через
  `DatabaseRepository.add`, пропуская уже существующие ID, и возвращает
  число добавленных строк.
- `parse_and_save(url, repository)` — скачать, разобрать и сохранить за один вызов.

Парсер не привязан к вёрстке одного сайта. Контейнер сообщения ищется по
набору признаков:

- атрибуты `data-comment-id`, `data-post-id`, `data-message-id`, `data-id`;
- `id` вида `comment-102`, `post-103`;
- классы `post`, `comment` у `article`/`div`/`li`;
- ссылки-ярлыки `#post-101`, `/comment/101`, `?post=101`.

Автор берётся из `data-author`, `itemprop="author"`, классов `.author`,
`.username`, `.nickname` и т.п., а в крайнем случае — из ссылки на профиль.
Если автора нет, подставляется `Аноним`. Текст сообщения сохраняется вместе
с внутренней HTML-разметкой (`decode_contents()`), поэтому `<strong>`, ссылки
и цитаты не теряются. Сообщения без ID пропускаются, повторяющиеся ID
дедуплицируются.

```python
from src.database import DatabaseRepository
from src.parser import ForumParser

parser = ForumParser(timeout=10)
comments = parser.parse_page("https://forum.example.com/topic/42")

for comment in comments:
    print(comment["id"], comment["name"], comment["message"][:60])

with DatabaseRepository("forum.db") as repo:
    added = parser.save_to_db(comments, repo)
    print(f"Добавлено новых сообщений: {added}")
```

> Парсер рассчитан на публичные страницы и учебные песочницы. Перед сбором
> данных с реального сайта проверяйте его правила и `robots.txt`, не создавайте
> лишнюю нагрузку и соблюдайте законодательство о персональных данных.

## ✅ Модуль 3. Тесты

Все тесты изолированы: БД создаётся в памяти или во временном каталоге,
парсер работает с локальными HTML-файлами, а сетевой слой проверяется через
`unittest.mock` (реальные запросы не выполняются).

| Группа | Кол-во | Что проверяется |
|--------|:------:|-----------------|
| `AddTests` | 7 | успешное добавление, дубликат ID, длины 256/8096, типы, неположительный ID |
| `GetByIdTests` | 3 | существующая запись, отсутствующая (`None`), неверный тип |
| `GetByNameTests` | 4 | несколько записей и порядок, пустой результат, регистр, тип |
| `UpdateTests` | 4 | успешное обновление, несуществующий ID, слишком длинный текст, типы |
| `DeleteTests` | 4 | удаление, отсутствующий ID, сохранность соседних записей, повторное удаление |
| `StorageTests` | 3 | `CHECK`-ограничения SQLite, сохранение после переподключения, `close()` |
| `ParseHtmlTests` | 9 | ID/авторы/HTML-текст, порядок, дедупликация, пустая и битая страницы, fallback автора |
| `ParsePageTests` | 5 | заголовки и `User-Agent`, кастомные заголовки, таймаут, HTTP-ошибка, URL, кодировка |
| `SaveToDbTests` | 5 | сохранение всех записей, идемпотентность, одиночная запись, неполные данные |

Итого — **44 теста**, все проходят.

## 🧱 Требования

- Python 3.10+ (проверено на 3.13);
- `requests`, `beautifulsoup4`, `lxml` — версии зафиксированы в `requirements.txt`.
