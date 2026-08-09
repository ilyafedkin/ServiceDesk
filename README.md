# ServiceDesk MVP (Этап 1)

Self-hosted MVP Service Desk на FastAPI + PostgreSQL с Docker Compose.

## Что реализовано сейчас
- Базовый API `/api/v1` для:
  - клиентов,
  - пользователей,
  - заявок,
  - комментариев,
  - статусов SLA.
- Ролевая модель (RBAC) на уровне API через заголовок `X-Role`.
- Изоляция по клиенту для роли клиента (`client_representative`).
- Внутренние комментарии скрываются для клиентских ролей.
- Audit log (журнал ключевых действий API).
- OpenAPI/Swagger (`/docs`).
- Docker Compose для локального запуска.

## Быстрый старт
```bash
docker compose up --build
```

API: `http://localhost:8000/docs`

## Ограничения текущего шага
Это стартовая реализация MVP: без email-коллектора, Telegram, очередей и расширенной автоматизации.
