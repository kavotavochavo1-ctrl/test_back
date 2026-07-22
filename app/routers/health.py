"""Служебные эндпоинты: статус сервиса и статистика обращений."""
import time

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api", tags=["service"])

_START = time.time()


@router.get("/health", summary="Проверка статуса сервиса")
async def health(request: Request) -> dict:
    ai = request.app.state.ai_service
    return {
        "status": "ok",
        "ai": "up" if ai.is_configured() else "down",
        "uptime_seconds": int(time.time() - _START),
    }


@router.get("/metrics", summary="Статистика обращений")
async def metrics(request: Request) -> dict:
    snap = request.app.state.metrics_repo.snapshot()
    snap["last_submissions"] = request.app.state.submission_repo.recent(6)
    return snap
