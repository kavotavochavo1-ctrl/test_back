"""Контроллер формы обратной связи. Тонкий: валидация -> сервис -> ответ."""
from fastapi import APIRouter, BackgroundTasks, Depends, Request

from app.core.rate_limit import enforce_rate_limit
from app.schemas.contact import ContactIn, ContactOut

router = APIRouter(prefix="/api", tags=["contact"])


@router.post(
    "/contact",
    response_model=ContactOut,
    summary="Отправить обращение из формы обратной связи",
    responses={
        422: {"description": "Ошибка валидации входных данных"},
        429: {"description": "Превышен лимит запросов (rate limit)"},
    },
)
async def create_contact(
    payload: ContactIn,
    request: Request,
    background_tasks: BackgroundTasks,
    _ip: str = Depends(enforce_rate_limit),
) -> ContactOut:
    service = request.app.state.contact_service
    result = await service.handle(payload.model_dump(), background_tasks)
    return result
