# Турагентство: заявки на тур

[![pipeline](https://github.com/Sqkel0v3/tour-agency/actions/workflows/pipeline.yml/badge.svg)](https://github.com/Sqkel0v3/tour-agency/actions/workflows/pipeline.yml)

Расчётно-графическое задание по дисциплине «Разработка программных приложений», вариант 21.
Сервис ведёт заявку на тур от подачи клиентом до оформления тура: проверка менеджером,
бронирование у туроператора, оплата и оформление документов.

Стек: Python 3.12, FastAPI, SQLAlchemy 2.x, PostgreSQL 16, Docker, Docker Compose, GitHub Actions.

## Запуск в Docker

1. Создайте в корне репозитория файл `.env` с паролем БД (файл в git не попадает):

   ```
   POSTGRES_PASSWORD=придумайте_пароль
   ```

2. Поднимите окружение:

   ```
   docker compose up -d --build
   ```

   Сначала стартует `db`, после проверки готовности `migrate` создаёт схему БД,
   после его успешного завершения запускается `app` на порту 8000.

3. Проверка и документация API:

   ```
   curl http://localhost:8000/health
   ```

   Swagger UI: http://localhost:8000/docs

4. Остановка: `docker compose down` (с удалением данных: `docker compose down -v`).

## Пример работы с API

Роль передаётся в заголовке `X-Role` (`client`, `manager`, `operator`, `accountant`, `system`),
имя исполнителя — в `X-Actor`. Имя на кириллице передаётся в URL-кодировке.

```
curl -X POST http://localhost:8000/api/v1/tour-requests \
  -H "Content-Type: application/json" -H "X-Role: client" -H "X-Actor: ivanov" \
  -d '{"client_name": "Иванов Иван", "destination": "Турция", "departure_date": "2027-02-01",
       "return_date": "2027-02-10", "travelers_count": 2, "budget": 250000}'

curl http://localhost:8000/api/v1/tour-requests/<id>/actions -H "X-Role: client"
curl -X POST http://localhost:8000/api/v1/tour-requests/<id>/actions/submit \
  -H "X-Role: client" -H "X-Actor: ivanov"
curl http://localhost:8000/api/v1/tour-requests/<id>/history
```

| Метод и путь | Назначение |
|---|---|
| `POST /api/v1/tour-requests` | создать заявку (роль `client`) |
| `GET /api/v1/tour-requests/{id}` | получить заявку |
| `GET /api/v1/tour-requests` | список: `status` (несколько), `created_from`, `created_to`, `destination`, `client_name`, `limit` (≤ 100), `offset` |
| `GET /api/v1/tour-requests/{id}/actions` | действия, доступные роли из `X-Role` |
| `POST /api/v1/tour-requests/{id}/actions/{action}` | выполнить действие |
| `GET /api/v1/tour-requests/{id}/history` | история действий |
| `GET /health` | проверка работоспособности и БД |

Статусы, действия и роли описаны в [docs/transitions.md](docs/transitions.md).

## Локальная разработка и тесты

Нужен запущенный PostgreSQL 16.

```
python -m venv .venv
.venv\Scripts\activate            # Windows; в Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
set POSTGRES_PASSWORD=...         # PowerShell: $env:POSTGRES_PASSWORD="..."
set POSTGRES_HOST=localhost
python -m scripts.create_schema
pytest
ruff check .
```

## Структура

| Путь | Содержимое |
|---|---|
| `docs/` | BPMN-диаграмма (`process.bpmn`, `process.png`), диаграмма состояний (`states.drawio` — исходник для draw.io, `states.png`), таблица переходов (`transitions.md`) |
| `app/` | приложение FastAPI; модель состояний — `app/states.py` |
| `scripts/` | `create_schema.py` — создание схемы БД |
| `tests/` | тесты pytest |
| `Dockerfile` | двухэтапная сборка образа |
| `compose.yaml` | окружение `db`, `migrate`, `app` |
| `.github/workflows/pipeline.yml` | конвейер `lint`, `test`, `build`, `deploy` |

## Конвейер CI/CD

На pull request в `main` и после слияния в `main` параллельно выполняются `lint` (ruff), `test`
(pytest на PostgreSQL 16 в service container) и `build` (сборка образа). После слияния
в `main` и успешных проверок `deploy` поднимает окружение `docker compose up -d --build`
на раннере и выполняет smoke-тест: `/health`, создание заявки и действие `submit`.
Пароль БД хранится в секрете репозитория `POSTGRES_PASSWORD`.
