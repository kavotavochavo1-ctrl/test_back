# Backend Portfolio — сервис обратной связи с AI-анализом

REST API для формы обратной связи: приём обращения → валидация → AI-анализ
(тональность, категория, приоритет, авто-ответ) → email-уведомления → метрики.
К API приложена одностраничная демо-страница, которую отдаёт сам backend.

**Полный цикл:** `запрос → валидация → бизнес-логика → AI → отправка email → ответ`.

---

## 1. Как запустить

### Требования
- Python 3.9+ (разрабатывалось на 3.12)

### Установка и запуск (локально)

```bash
# 1. Зависимости
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate
pip install -r requirements.txt

# 2. Настройка окружения
cp .env.example .env
# затем впишите OPENROUTER_API_KEY (и, при желании, SMTP-данные) в .env

# 3. Запуск
uvicorn app.main:app --reload
```

- Демо-страница: <http://127.0.0.1:8000/>
- Swagger UI: <http://127.0.0.1:8000/docs>
- OpenAPI JSON: <http://127.0.0.1:8000/openapi.json>

### Переменные окружения (`.env`)

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `OPENROUTER_API_KEY` | Ключ OpenRouter для AI. Пусто → всегда fallback | — |
| `AI_MODEL` | Модель | `deepseek/deepseek-v4-flash` |
| `AI_BASE_URL` | Базовый URL AI-провайдера | `https://openrouter.ai/api/v1` |
| `AI_TIMEOUT` | Таймаут AI-запроса, сек | `20` |
| `CORS_ORIGINS` | Разрешённые origins (через запятую) или `*` | `*` |
| `SMTP_HOST/PORT/USER/PASSWORD/FROM` | SMTP. Пусто → email пропускается | — |
| `OWNER_EMAIL` | Куда слать письмо владельцу | — |
| `RATE_LIMIT_MAX` / `RATE_LIMIT_WINDOW` | N запросов за окно (сек) с одного IP | `5` / `60` |
| `DATA_DIR` / `LOG_DIR` | Каталоги данных и логов | `data` / `logs` |

Секреты живут **только на backend**, в браузер/ответы/логи не попадают. `.env` — в `.gitignore`.

### Тесты

```bash
pip install pytest
pytest -q
```

---

## 2. Стек технологий

- **Backend:** Python 3.12, **FastAPI**, **Pydantic v2** (валидация), Uvicorn (ASGI).
- **AI:** **OpenRouter** (OpenAI-совместимый API), модель `deepseek/deepseek-v4-flash`, HTTP-клиент `httpx`.
- **Email:** stdlib `smtplib` (без зависимостей).
- **Хранение:** stdlib `sqlite3` (история) + JSON-файлы (метрики, rate limit).
- **Логи:** stdlib `logging` + `RotatingFileHandler`.
- **Документация:** Swagger UI / OpenAPI из коробки (FastAPI).
- **Frontend:** одностраничник на vanilla JS + CSS (без фреймворков), отдаётся backend-ом.

**Почему так.** ТЗ разрешает PHP или Python. Выбран Python/FastAPI ради скорости
разработки под сжатый срок и бесплатного Swagger/OpenAPI из коробки. Ставка на
стандартную библиотеку (smtplib, sqlite3, logging, json) — меньше зависимостей,
меньше того, что может сломаться, проще ревьюить. Слоистая архитектура при этом
один-в-один переносится и на PHP-стек (Symfony/Slim).

---

## 3. Архитектура

Слоистая структура: **Controller (router) → Service → Repository**. Контроллер
тонкий, вся логика — в сервисах, всё хранение — в репозиториях.

```
app/
  main.py                     # сборка приложения, DI через app.state, CORS, статика, middleware
  config.py                   # pydantic-settings, чтение .env
  routers/                    # Controllers (тонкие)
    contact.py                #   POST /api/contact
    health.py                 #   GET  /api/health, /api/metrics
  services/                   # Бизнес-логика
    contact_service.py        #   оркестрация цикла + graceful fallback AI
    ai_service.py             #   вызов OpenRouter + нормализация ответа
    email_service.py          #   письмо владельцу + копия пользователю
  repositories/               # Хранение
    submission_repo.py        #   sqlite: история обращений
    metrics_repo.py           #   json: счётчики статистики
    rate_limit_repo.py        #   json: sliding-window по IP
  schemas/contact.py          # Pydantic-модели вход/выход
  core/
    logging.py                # RotatingFileHandler
    errors.py                 # AppError + глобальные обработчики
    rate_limit.py             # FastAPI-зависимость rate limiting
static/index.html             # демо-страница (vanilla)
tests/test_core.py            # unit-тесты нетривиальной логики
```

**Паттерны:** Repository, Service Layer, Dependency Injection (через `app.state`
и `Depends`), Global Error Handler, DTO (Pydantic-схемы).

**Поток `POST /api/contact`:**
1. `enforce_rate_limit` (зависимость) → 429 при превышении;
2. Pydantic-валидация тела → 422 при ошибке;
3. `ContactService.handle`: AI-анализ (с fallback) → сохранение в sqlite →
   инкремент метрик → постановка email в фоновую задачу (BackgroundTasks);
4. middleware пишет строку лога по каждому запросу;
5. ответ `200` с результатом AI и статусами.

---

## 4. Реализация API

Базовый префикс: `/api`. Формат ошибок единый: `{"error": "<code>", ...}`.

### `POST /api/contact`
Создать обращение.

**Запрос:**
```json
{
  "name": "Иван Петров",
  "phone": "+79161234567",
  "email": "ivan@example.com",
  "comment": "Я крайне недоволен качеством услуги..."
}
```
Валидация: `name` 2–100 симв; `email` — формат email; `comment` 1–2000 симв;
`phone` — опционально, но при наличии проверяется по regex.

**Ответ `200`:**
```json
{
  "status": "ok",
  "submission_id": "b1f2...uuid",
  "ai": { "sentiment": "negative", "category": "Complaint", "priority": "high",
          "reply": "Приносим извинения..." },
  "ai_available": true,
  "email_sent": false
}
```

| Код | Когда | Тело |
|---|---|---|
| `200` | успех | см. выше |
| `422` | ошибка валидации | `{"error":"validation_error","detail":[{"loc":["body","email"],"msg":"..."}]}` |
| `429` | превышен rate limit | `{"error":"rate_limited","retry_after":30}` + заголовок `Retry-After` |
| `500` | внутренняя ошибка | `{"error":"internal_error"}` (детали — только в логах) |

### `GET /api/health`
`{"status":"ok","ai":"up","uptime_seconds":123}` — `ai:up`, если задан ключ.

### `GET /api/metrics`
```json
{
  "total": 42,
  "by_sentiment": {"positive": 20, "negative": 8, "neutral": 14},
  "by_category":  {"Complaint": 5, "Question": 10, "...": 0},
  "by_priority":  {"low": 15, "normal": 20, "high": 7},
  "ai_failures": 2,
  "last_submissions": [{"name":"Иван","created_at":"...","sentiment":"positive","category":"Praise","comment_preview":"..."}]
}
```

### Примеры (curl)

```bash
# Health
curl http://127.0.0.1:8000/api/health

# Обращение (для кириллицы удобнее файл с телом в UTF-8, см. Windows-заметку ниже)
curl -X POST http://127.0.0.1:8000/api/contact \
  -H "Content-Type: application/json" \
  -d '{"name":"John Doe","phone":"+79161234567","email":"john@example.com","comment":"I want to order MVP development, ready to discuss budget."}'

# Метрики
curl http://127.0.0.1:8000/api/metrics
```

> **Windows/git-bash:** кириллица в `-d '...'` может побиться кодировкой консоли
> (ошибка «error parsing the body»). Положите тело в UTF-8 файл и шлите
> `--data-binary @payload.json`. Это особенность консоли, не API.

Готовая коллекция: [`postman_collection.json`](postman_collection.json).

---

## 5. AI-интеграция

**Три функции в одном вызове.** Один запрос к LLM возвращает и тональность, и
категорию, и приоритет, и авто-ответ — дешевле и проще, чем три отдельных.

Схема ответа модели:
```json
{"sentiment":"positive|negative|neutral",
 "category":"Complaint|Question|Praise|Spam|Business|Employment",
 "priority":"low|normal|high",
 "reply":"1-2 предложения"}
```

**Промпт (system):**
```
Ты — ассистент службы поддержки. Проанализируй обращение пользователя и верни
ТОЛЬКО валидный JSON без markdown по схеме:
{"sentiment":"...","category":"...","priority":"...","reply":"..."}.
sentiment: одно из positive|negative|neutral.
category: одно из Complaint|Question|Praise|Spam|Business|Employment.
priority: одно из low|normal|high (жалобы и срочные проблемы = high, спам = low).
reply: 1-2 вежливых предложения на языке обращения.
```
Ответ запрашивается в режиме `response_format={"type":"json_object"}` и
дополнительно **нормализуется** на бэкенде (`AIService._normalize`): если модель
вернула значение вне списка — оно приводится к безопасному значению по умолчанию.

**Graceful fallback.** Любая ошибка AI (недоступность, таймаут, невалидный JSON,
нет ключа) перехватывается в `ContactService`: подставляется нейтральный ответ,
в ответе `ai_available=false`, счётчик `ai_failures` растёт, запрос **не падает**.
На странице показывается плашка «⚠ AI временно недоступен».

**Настройка OpenRouter (важно для живого AI).** У аккаунта OpenRouter по умолчанию
может стоять строгая data-policy, тогда любой вызов возвращает
`404 No endpoints available matching your guardrail restrictions and data policy`.
Лечится в кабинете: <https://openrouter.ai/settings/privacy> — разрешить провайдеров
(включить обработку промптов). Для платных моделей нужен небольшой баланс; можно
использовать модель с суффиксом `:free`. Без этого сервис работает на fallback.

---

## Email-уведомления

Два письма на обращение: **владельцу** (данные + AI-анализ) и **копия пользователю**
(подтверждение + тип обращения). Формат — plain-text (нет HTML-инъекции).

- **Отправка в фоне** через FastAPI `BackgroundTasks`: ответ не ждёт SMTP, поэтому
  быстрый (~2–3 c). Поле `email_sent` в ответе = «поставлено на отправку».
- **Ретрай с бэкоффом** на временные ошибки SMTP (`421/450/451/452/550`). Бесплатный
  Mailtrap периодически отвечает `550 too many emails per second` — это троттлинг, а
  не отказ; ретрай доводит доставку. Без SMTP-конфига письма пропускаются (`email_sent=false`).
- Для демо используется **Mailtrap** (песочница): письма не уходят реальным адресатам,
  видны в веб-интерфейсе Mailtrap.

---

## 6. Что сделано с помощью AI

Проект — иллюстрация работы с AI-инструментами в процессе разработки.

- **Backend-код** сгенерирован с **Claude (Claude Code)** по заранее написанному
  плану архитектуры (см. [`PLAN.md`](PLAN.md)). Промпты: «спроектируй слоистую
  структуру Controllers→Services→Repositories», «реализуй файловый rate limiter
  sliding-window», «graceful fallback для AI», «глобальный error handler с 422/429/500».
- **Frontend** (`static/index.html`) сгенерирован через **Claude Design** по
  отдельному ТЗ ([`FRONTEND_TZ.md`](FRONTEND_TZ.md)) с явным контрактом API.
- **Правки вручную после генерации:**
  - подобрана рабочая модель и выявлена причина `404` OpenRouter — не код, а
    data-policy аккаунта (диагностировано живым запросом к `/auth/key` и списку моделей);
  - формат `detail` у 422 согласован между backend и фронтом (поле-маппинг ошибок);
  - `email_sent` сделан честным (реальная отправка, а не «поставлено в очередь»);
  - нормализация ответа модели (модель иногда отдаёт значения вне enum);
  - заметка про кодировку кириллицы в curl на Windows.

---

## 7. Хранение данных

Всё в файлах, БД не обязательна (sqlite взят как «плюс» за навык, без ORM).

| Что | Где | Как |
|---|---|---|
| **Логи запросов** | `logs/app.log` | `logging` + `RotatingFileHandler` (1 МБ × 3 файла). Пишется каждый запрос: метод, путь, статус, IP. |
| **Статистика** | `data/metrics.json` | счётчики `total`, `by_sentiment/category/priority`, `ai_failures`. Атомарная запись через временный файл. |
| **Rate limiting** | `data/rate_limit.json` | sliding window: `{ip: [timestamps]}`, окно `RATE_LIMIT_WINDOW`, лимит `RATE_LIMIT_MAX`. |
| **История обращений** | `data/submissions.db` | SQLite (stdlib), таблица `submissions`. Последние 6 отдаются в `/api/metrics`. |

> На бесплатном Render диск эфемерный — файлы данных сбрасываются при рестарте.
> Для демо это ок; для продакшена — вынести в постоянный том или внешнюю БД.

---

## Деплой

Один web-сервис на Render отдаёт и API, и страницу ([`render.yaml`](render.yaml)):

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- В дашборде Render задать секреты: `OPENROUTER_API_KEY` (и SMTP при желании).

Холодный старт free-инстанса ~50 c после простоя — на странице для этого есть
индикатор «Сервер просыпается…».

## Безопасность

Валидация и санитизация на входе (Pydantic + regex, trim, лимиты длины); письма
в plain-text (нет HTML-инъекции); секреты только в `.env` (в `.gitignore`);
глобальный обработчик не отдаёт наружу стек-трейсы; CORS с явным списком origins;
rate limiting от спама.
