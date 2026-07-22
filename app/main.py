"""Точка входа FastAPI: сборка приложения, DI через app.state, CORS, статика."""
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import setup_logging
from app.repositories.metrics_repo import MetricsRepo
from app.repositories.rate_limit_repo import RateLimitRepo
from app.repositories.submission_repo import SubmissionRepo
from app.routers import contact, health
from app.services.ai_service import AIService
from app.services.contact_service import ContactService
from app.services.email_service import EmailService

STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")


def create_app() -> FastAPI:
    settings = get_settings()
    logger = setup_logging(settings.log_dir)

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Backend-сервис обратной связи с AI-анализом обращений "
        "(тональность, категория, приоритет, авто-ответ).",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Dependency wiring (простой DI через app.state) ---
    app.state.settings = settings
    app.state.submission_repo = SubmissionRepo(os.path.join(settings.data_dir, "submissions.db"))
    app.state.metrics_repo = MetricsRepo(os.path.join(settings.data_dir, "metrics.json"))
    app.state.rate_limit_repo = RateLimitRepo(os.path.join(settings.data_dir, "rate_limit.json"))
    app.state.ai_service = AIService(
        settings.openrouter_api_key, settings.ai_model, settings.ai_base_url, settings.ai_timeout
    )
    app.state.email_service = EmailService(
        settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password,
        settings.smtp_from, settings.owner_email, settings.smtp_use_tls,
    )
    app.state.contact_service = ContactService(
        app.state.ai_service, app.state.email_service,
        app.state.submission_repo, app.state.metrics_repo,
    )

    register_error_handlers(app)

    app.include_router(contact.router)
    app.include_router(health.router)

    # --- Логирование всех запросов в файл ---
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        response = await call_next(request)
        xff = request.headers.get("x-forwarded-for")
        ip = xff.split(",")[0].strip() if xff else (request.client.host if request.client else "-")
        logger.info("%s %s -> %s | ip=%s", request.method, request.url.path, response.status_code, ip)
        return response

    # --- Отдаём фронтенд (тот же origin, что и API) ---
    if os.path.isdir(STATIC_DIR):
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

        @app.get("/", include_in_schema=False)
        async def index():
            return FileResponse(os.path.join(STATIC_DIR, "index.html"))

    logger.info("Приложение запущено: %s", settings.app_name)
    return app


app = create_app()
