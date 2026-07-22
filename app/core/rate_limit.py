"""Rate limiting как FastAPI-зависимость. Данные — в файле (см. RateLimitRepo)."""
from fastapi import Request

from app.core.errors import AppError


def _client_ip(request: Request) -> str:
    # За прокси (Render) реальный IP — в X-Forwarded-For.
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def enforce_rate_limit(request: Request) -> str:
    settings = request.app.state.settings
    repo = request.app.state.rate_limit_repo
    ip = _client_ip(request)
    allowed, retry_after = repo.check(ip, settings.rate_limit_max, settings.rate_limit_window)
    if not allowed:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message=f"Слишком много запросов. Повторите через {retry_after} c.",
            extra={"retry_after": retry_after},
        )
    return ip
