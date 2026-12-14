# Электронная библиотека

Веб-библиотека на Vue и FastAPI. В каталоге можно искать книги и читать отзывы. После регистрации доступны управление каталогом, личный список, оценки и рекомендации.

## Оглавление

- [Запуск через Docker Compose](#запуск-через-docker-compose)
- [Локальный запуск](#локальный-запуск)
- [Стек и устройство проекта](#стек-и-устройство-проекта)
- [Данные и связи](#данные-и-связи)
- [Как рассчитываются рекомендации](#как-рассчитываются-рекомендации)
- [Маршруты API](#маршруты-api)
- [Пример сеанса](#пример-сеанса)
- [Тестирование](#тестирование)

## Запуск через Docker Compose

В корне проекта выполните

```sh
docker compose up --build
```

Чтобы заполнить пустой каталог, зарегистрируйтесь, создайте автора и категорию в редакторе и добавьте книгу. [Открыть библиотеку](http://localhost:8080)

При запуске приложение применяет миграции Alembic до начала обработки запросов. Именованный том `library-data`, подключённый к `/app/data`, сохраняет файл SQLite и автоматически созданный ключ JWT при пересоздании контейнера. Для остановки используйте `docker compose down`, для повторного запуска — `docker compose up -d`.

Swagger UI доступен по адресу [http://localhost:8000/docs](http://localhost:8000/docs), схема API — по адресу [http://localhost:8000/openapi.json](http://localhost:8000/openapi.json). В Swagger можно выполнить `POST /api/auth/login`, скопировать значение `access_token` и вставить его в поле **Authorize**.

## Локальный запуск

Понадобится Python 3.12. Команды для Linux и macOS выполняются из корня проекта.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Локальная база по умолчанию создаётся в `data/library.sqlite3`. Локальный запуск и запуск в Docker используют одну цепочку миграций.

Чтобы запустить интерфейс в режиме разработки, установите Node.js 22.12 или новее и выполните команды во втором терминале.

```sh
cd frontend
npm ci
npm run dev
```

Vite выводит адрес интерфейса в терминал. По умолчанию это `http://localhost:5173`. Запросы к `/api` проходят через прокси Vite к FastAPI на порту 8000. Для проверки типов TypeScript и сборки выполните `npm run build` в каталоге `frontend`.

| Переменная окружения | Назначение |
|---|---|
| `PORT` | Локальный порт Docker Compose, по умолчанию 8000. При изменении укажите выбранный порт в адресе Swagger и запросах. |
| `FRONTEND_PORT` | Порт веб-интерфейса в Docker Compose, по умолчанию 8080. |
| `DATABASE_URL` | URL файла SQLite с драйвером `sqlite+aiosqlite`. Относительный путь отсчитывается от рабочей директории приложения. |
| `JWT_SECRET` | Ключ подписи JWT длиной от 32 символов. При пустом значении приложение один раз генерирует случайный ключ в файле `.jwt-secret` рядом с базой. |
| `ACCESS_MINUTES` | Срок жизни access-токена в минутах. По умолчанию 15. |
| `REFRESH_DAYS` | Срок жизни refresh-токена в днях. По умолчанию 7. |

Для локального процесса установите нужные переменные командой `export` до запуска Uvicorn. Для Compose можно скопировать `.env.example` в `.env` и изменить значения.

## Стек и устройство проекта

API работает на FastAPI, SQLAlchemy Async и SQLite. Схему обновляет Alembic. Интерфейс написан на Vue 3 и TypeScript. В Docker nginx отдаёт сборку Vite и проксирует запросы к API.

```text
frontend/       интерфейс Vue, конфигурация Vite и контейнер nginx
app/
  api/          маршруты и зависимости FastAPI
  core/         настройки, хеширование паролей и JWT
  db/           асинхронный движок и сессии SQLite
  models/       ORM-модели
  schemas/      схемы запросов и ответов
  services/     операции с каталогом и пользовательскими данными
  main.py       создание приложения и применение миграций
alembic/        конфигурация окружения и ревизии схемы
tests/          функциональные тесты и проверки базы данных
examples/       сквозной тест через HTTP
```

## Данные и связи

| Таблица | Поля | Что определяет запись |
|---|---|---|
| `users` | `id, first_name, last_name, username, password_hash` | Читатель с уникальным логином |
| `authors` | `id, full_name, birth_year` | Автор с уникальной парой «имя и год рождения» |
| `categories` | `id, name` | Категория с уникальным названием |
| `books` | `id, title, description, publication_year, author_id, category_id` | Издание с уникальным сочетанием названия, автора и года |
| `favorites` | `id, user_id, book_id, reading_status` | Статус книги конкретного читателя |
| `reviews` | `id, user_id, book_id, rating, text` | Оценка и отзыв конкретного читателя о книге |

Автор и категория связаны с книгами отношением «один ко многим». Таблицы избранного и отзывов связывают читателей с книгами и имеют ограничение `UNIQUE(user_id, book_id)`. Поэтому два одновременных запроса сохраняют максимум одну запись данного типа для пары читатель–книга. Оценка принимает целые значения от 1 до 5. Статус прочтения принимает значения `not_started`, `reading` и `completed`.

Автора или категорию можно удалить после переназначения либо удаления связанных книг. Удаление книги или пользователя также удаляет связанные отзывы и записи избранного.

## Как рассчитываются рекомендации

Алгоритм использует записи избранного текущего читателя со статусом `completed`. Для каждой книги-кандидата он складывает число прочитанных книг того же автора и число прочитанных книг той же категории. Например, если читатель закончил две книги интересующего автора и три книги интересующей категории, кандидат с обоими признаками получит `score = 5`.

Из выдачи исключаются завершённые книги и кандидаты с нулевой оценкой совпадения. Остальные сортируются по убыванию `score`, при равенстве — по возрастанию `id`. Читатель без завершённых книг получает пустой список. Оценки из отзывов влияют на рейтинг каталога, а для рекомендаций используется история чтения.

## Маршруты API

Все пути в таблице начинаются с `/api`. Защищённые запросы передают заголовок `Authorization: Bearer <access_token>`.

| Метод и путь | Действие | Доступ |
|---|---|---|
| `POST /auth/register`, `POST /auth/login` | Создать аккаунт, получить пару JWT | Открытый |
| `POST /auth/refresh` | Получить новую пару JWT | По refresh-токену в JSON |
| `GET /auth/me`, `PATCH /auth/password` | Посмотреть профиль, сменить пароль | По access-токену |
| `GET /authors`, `GET /authors/{id}` | Список и карточка автора с категориями его книг | Открытый |
| `GET /categories`, `GET /categories/{id}` | Список и карточка категории | Открытый |
| `GET /books`, `GET /books/{id}` | Каталог с рейтингами и карточка с описанием и отзывами | Открытый |
| `POST /authors`, `POST /categories`, `POST /books` | Создать запись каталога | По access-токену |
| `PATCH` или `DELETE` для `/authors/{id}`, `/categories/{id}`, `/books/{id}` | Изменить переданные поля или удалить запись | По access-токену |
| `POST /favorites`, `GET /favorites` | Добавить книгу в личный список, посмотреть избранное | По access-токену |
| `PATCH /favorites/{favorite_id}`, `DELETE /favorites/{favorite_id}` | Изменить статус или удалить свою запись избранного | По access-токену |
| `PUT /books/{id}/review` | Создать или заменить свой отзыв с оценкой | По access-токену |
| `GET /books/{id}/reviews` | Получить отзывы книги | Открытый |
| `GET /recommendations` | Посмотреть книги по истории чтения | По access-токену |

Списки принимают `offset` от 0 и `limit` от 1 до 100. По умолчанию возвращаются первые 20 записей. В каталоге можно сочетать поиск подстроки `search` с фильтрами `author_id`, `category_id`, `publication_year`. Поиск сравнивает строки без учёта регистра через Unicode casefold и воспринимает символы `%` и `_` буквально. Для избранного доступен фильтр `reading_status`.

Обычный ответ имеет код `200`, создание через POST — `201`, успешное удаление и смена пароля — `204` без тела. Неверные учётные данные или токен дают `401`, изменение чужой записи избранного — `403`, отсутствующий ресурс — `404`, дубликат или конфликт связей — `409`. Ошибка схемы, пустой PATCH каталога или оценка вне диапазона дают `422`.

## Пример сеанса

Пример рассчитан на запущенный сервер и новый логин. Команды используют curl и Python из виртуального окружения. Идентификаторы берутся из ответов API.

```sh
API=http://localhost:8000/api
field() { python -c 'import json, sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }

curl -fsS "$API/auth/register" -H 'Content-Type: application/json' \
  -d '{"username":"reader1","password":"read-with-me","first_name":"Анна","last_name":"Иванова"}'
TOKEN=$(curl -fsS "$API/auth/login" -H 'Content-Type: application/json' \
  -d '{"username":"reader1","password":"read-with-me"}' | field access_token)
AUTH="Authorization: Bearer $TOKEN"
JSON='Content-Type: application/json'

AUTHOR=$(curl -fsS "$API/authors" -H "$AUTH" -H "$JSON" \
  -d '{"full_name":"Антон Чехов","birth_year":1860}' | field id)
CATEGORY=$(curl -fsS "$API/categories" -H "$AUTH" -H "$JSON" \
  -d '{"name":"Рассказы"}' | field id)
BOOK=$(curl -fsS "$API/books" -H "$AUTH" -H "$JSON" \
  -d "{\"title\":\"Каштанка\",\"description\":\"Рассказ о собаке.\",\"publication_year\":1887,\"author_id\":$AUTHOR,\"category_id\":$CATEGORY}" | field id)
curl -fsSG "$API/books" --data-urlencode 'search=каштан' \
  --data-urlencode "author_id=$AUTHOR" --data-urlencode 'limit=5'

FAVORITE=$(curl -fsS "$API/favorites" -H "$AUTH" -H "$JSON" \
  -d "{\"book_id\":$BOOK}" | field id)
curl -fsS -X PATCH "$API/favorites/$FAVORITE" -H "$AUTH" -H "$JSON" \
  -d '{"reading_status":"completed"}'
curl -fsS -X PUT "$API/books/$BOOK/review" -H "$AUTH" -H "$JSON" \
  -d '{"rating":5,"text":"Перечитаю ещё раз."}'
curl -fsS "$API/books/$BOOK"
curl -fsS "$API/recommendations" -H "$AUTH"
```

Если каталог содержит только созданную в примере книгу, рекомендации вернут `[]`. Добавление второй книги того же автора и категории сделает её кандидатом с `score = 2`.

## Тестирование

В активном Python-окружении выполните команды из корня проекта.

```sh
# Все функциональные тесты, включая проверку ограничений базы
python -m pytest tests

# Функциональное покрытие приложения с порогом 90%
python -m pytest tests --cov=app --cov-report=term-missing --cov-fail-under=90

# Реальный HTTP-сценарий с запуском Uvicorn
python -m pytest examples/test_e2e.py

# Весь набор одной командой
python -m pytest
```
