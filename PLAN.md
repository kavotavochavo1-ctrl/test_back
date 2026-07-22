# План реализации — Backend-сервис (тестовое задание)

> Backend-ориентированное тестовое. Фокус: качество кода, архитектура, обработка ошибок, AI-интеграция, безопасность.
> Дедлайн: **24 июля, 12:00 МСК**.

---

## 1. Стек и обоснование

| Слой | Выбор | Почему именно так |
|------|-------|-------------------|
| Framework | **FastAPI + Pydantic** | Swagger `/docs` из коробки (требование ТЗ), валидация встроена в Pydantic, async. |
| AI | **OpenRouter**, один вызов | Один API-ключ, стоимость — центы. Модель `openai/gpt-4.1-mini`. Гибкая смена модели без смены кода. |
| Email | stdlib **smtplib** + `BackgroundTasks` | Два письма, ноль зависимостей. Mailtrap для демонстрации. Отправка в фоне — ответ не блокируется. |
| Rate limiting | **своя реализация** (JSON, sliding window по IP) | ТЗ прямо просит «файловое кеширование», оценивается «понимание механики». Готовая библиотека спрятала бы логику. ~30 строк. |
| Хранение | JSON (логи/метрики/rate-limit) + stdlib **sqlite3** (история обращений) | «БД = плюс», но без SQLAlchemy — голого `sqlite3` достаточно для истории. |
| Логирование | stdlib `logging` + `RotatingFileHandler` | Ноль зависимостей, ротация файлов. |
| CORS | `CORSMiddleware` | Явный список origins из `.env`, без `*` c credentials. |
| Frontend | **1 статичный `index.html` (vanilla JS + CSS)**, отдаёт сам backend | Показывает frontend↔backend взаимодействие (важно по вакансии) без React/Tailwind. Один деплой, без build-шага. Каждую строку можно объяснить на собесе. |
| Deploy | **Render** (free), один сервис | Отдаёт и API, и статичную страницу. Один URL, без второго деплоя. |

**Ключевые решения против «максимализма»:**
- **Один AI-вызов** возвращает весь JSON (sentiment + category + priority + reply), а не три отдельных запроса → дешевле и проще.
- **Без SQLAlchemy / slowapi** — stdlib закрывает задачу, меньше зависимостей.
- **Без React/Tailwind** — их нет в требованиях вакансии (ключевые: JS, PHP, HTML, MySQL). Vanilla-страница честнее: показывает то же взаимодействие, но её реально защитить.

**Про выбор Python (в вакансии стек PHP/MySQL):** ТЗ явно разрешает PHP *или* Python. Выбран Python/FastAPI ради скорости сборки и Swagger из коробки под сжатый дедлайн. В README это обосновывается прямо; сам подход (слои, обработка ошибок, REST, безопасность) переносится на PHP один-в-один.

---

## 2. Архитектура (слоистая)

```
backend/
  app/
    main.py                 # FastAPI app, CORS, регистрация роутеров и error handlers
    config.py               # pydantic-settings, чтение .env
    routers/                # Controllers — тонкие
      contact.py            # POST /api/contact
      health.py             # GET /api/health, GET /api/metrics
    services/               # Бизнес-логика
      contact_service.py    # оркестрация полного цикла
      ai_service.py         # OpenRouter + graceful fallback
      email_service.py      # письмо владельцу + копия пользователю
    repositories/           # Хранение
      submission_repo.py    # sqlite3 — история обращений
      metrics_repo.py       # JSON — счётчики
      rate_limit_repo.py    # JSON — sliding window
    schemas/
      contact.py            # Pydantic-модели вход/выход
    core/
      logging.py            # настройка RotatingFileHandler
      errors.py             # классы исключений + обработчики
      rate_limit.py         # dependency для rate limit
  static/                   # (если фронт кладём внутрь; при отдельном Vercel — не нужен)
  logs/                     # .gitignore
  data/                     # .gitignore (sqlite + json)
  .env.example
  requirements.txt
  README.md
```

**Поток данных:** Router (тонкий) → Service (логика) → Repository (хранение).
Паттерны: Repository, Dependency Injection (через `Depends`), Service Layer, Global Error Handler.

---

## 3. Полный цикл `POST /api/contact`

```
1. rate_limit dependency        → 429 если лимит превышен (Retry-After в заголовке)
2. Pydantic-валидация           → 422 (имя, телефон regex, email, комментарий)
3. лог запроса в файл           (метод, IP, время)
4. ai_service.analyze()         → graceful fallback при ошибке/таймауте
5. submission_repo.save()       + metrics_repo.bump()
6. email через BackgroundTasks  → владельцу + копия пользователю (фейл логируется, не роняет ответ)
7. return 200                   { status, submission_id, ai:{...}, ai_available, email_sent }
```

Это и есть требуемый «полный цикл: запрос → валидация → бизнес-логика → AI → отправка → ответ».

---

## 4. AI-интеграция

**Три функции в одном вызове.** Промпт требует вернуть строго JSON:

```json
{
  "sentiment": "positive | negative | neutral",
  "category":  "Complaint | Question | Praise | Spam | Business | Employment",
  "priority":  "low | normal | high",
  "reply":     "краткий вежливый ответ на обращение"
}
```

Системный промпт (черновик):
```
Ты — ассистент службы поддержки. Проанализируй обращение и верни ТОЛЬКО валидный JSON
без markdown-обёртки со схемой: {sentiment, category, priority, reply}.
sentiment: positive|negative|neutral. category: Complaint|Question|Praise|Spam|Business|Employment.
priority: low|normal|high (жалобы и срочные баги = high). reply: 1-2 предложения на языке обращения.
```

**Graceful fallback** — при любом исключении/таймауте сервис продолжает работать:
```python
try:
    ai = ai_service.analyze(comment)
    ai_available = True
except Exception as e:
    log.warning("AI unavailable: %s", e)
    ai = {"sentiment": "unknown", "category": "unknown",
          "priority": "normal", "reply": "Спасибо за обращение, скоро ответим."}
    ai_available = False
```
Ответ содержит `ai_available: false` → фронт показывает «⚠ AI недоступен, использован fallback».

---

## 5. Где НЕ упрощаем (это оценивается напрямую)

- **Валидация + санитизация:** телефон regex, email-формат, длины полей, `trim`, экранирование пользовательских данных в HTML-письмах (защита от инъекций).
- **Global error handler:** `RequestValidationError` → 422, свой `AppError` → 4xx, catch-all → 500 с логированием. Секреты и стек-трейсы не утекают в ответ клиенту.
- **Rate limiter:** sliding window по IP в JSON, заголовок `Retry-After`, статус 429.
- **Логирование:** каждый запрос пишется в файл, ротация по размеру.
- **CORS:** явный список origins из `.env`.
- **Секреты:** только через `.env`, в репозитории лежит `.env.example` (пустые значения), реальный `.env` — в `.gitignore`. Ключ OpenRouter живёт только на backend, в браузер/ответы/логи не попадает. **Перед `git push` проверить, что `git status` не показывает `.env`** — это и означает «на гитхабе только код».

---

## 6. Дополнительные эндпоинты

- `GET /api/health` → `{ "status": "ok", "ai": "up|down", "uptime_seconds": N }`
- `GET /api/metrics` → счётчики из JSON (всего, по sentiment/category/priority, ошибки AI, последние обращения).

---

## 7. Хранение данных

| Что | Где | Формат |
|-----|-----|--------|
| Логи запросов | `logs/app.log` | текст, ротация `RotatingFileHandler` |
| Метрики / статистика | `data/metrics.json` | JSON-счётчики |
| Rate-limit окна | `data/rate_limit.json` | `{ ip: [timestamps] }`, sliding window |
| История обращений | `data/submissions.db` | sqlite3 (id, name, email, phone, comment, sentiment, category, priority, created_at) |

---

## 8. Таймлайн

- **День 1 (полностью backend):** скелет → config → logging → error handler → schemas → CORS → `POST /api/contact` сквозь все слои → ai_service + fallback → email_service → rate limiter → repositories → health/metrics. Backend закончить сегодня — фронт на нерабочий API не проверить.
- **День 2 AM:** приём готового `index.html` (vanilla, из Claude Design) в `backend/static/`, монтирование в FastAPI (`StaticFiles`), стык с API локально.
- **День 2 late AM:** деплой на Render (один сервис отдаёт API + страницу), README (7 разделов ТЗ), Postman-коллекция + curl-примеры, e2e-тест. **Сдать до 12:00.**

**Гоча Render free:** холодный старт ~50 сек после сна. Первый запрос со страницы висит → нужен loading-state «сервер просыпается» (заложено в ТЗ фронта).

---

## 9. Что положить в репозиторий (по ТЗ)

- Чистая структура (см. раздел 2).
- README с 7 разделами: запуск, стек, архитектура, API, AI-интеграция, что сделано с помощью AI + промпты, хранение данных.
- Примеры запросов: Postman-коллекция + curl.
- Ссылка на рабочий API (Render) + `/docs` (Swagger).
- `.env.example`.
