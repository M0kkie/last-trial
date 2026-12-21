# Последнее испытание (Last Trial)

Онлайн-викторина на выживание: 8 игроков + ведущий, 7 раундов, затем босс.

Механики сервера и клиента взяты из исходного прототипа без изменения формул. Добавлены WebSocket, кэш списка комнат, Postgres/Redis и пиксельный UI.

## Локально (SQLite, без Docker)

```
py -3 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python wsgi.py
```

Открой http://127.0.0.1:5000

## Docker (Postgres + Redis + nginx)

```
docker compose up --build
```

Сайт: http://localhost

Для 10k CCU нужны несколько инстансов `app` с общим Redis (`REDIS_URL`) и Postgres; nginx уже использует `ip_hash` для Socket.IO.
