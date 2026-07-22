"""Оркестрация полного цикла обращения: AI -> хранение -> метрики -> email -> ответ.

Здесь же реализован graceful fallback для AI: если анализ упал, подставляем
безопасный ответ и помечаем ai_available=false, но цикл не прерываем.
"""
from app.core.logging import get_logger

log = get_logger()

FALLBACK_AI = {
    "sentiment": "unknown",
    "category": "unknown",
    "priority": "normal",
    "reply": "Спасибо за обращение! Мы свяжемся с вами в ближайшее время.",
}


class ContactService:
    def __init__(self, ai_service, email_service, submission_repo, metrics_repo):
        self.ai = ai_service
        self.email = email_service
        self.submissions = submission_repo
        self.metrics = metrics_repo

    async def handle(self, data: dict, background_tasks) -> dict:
        # 1. AI-анализ с graceful fallback
        try:
            ai = await self.ai.analyze(data["comment"])
            ai_available = True
        except Exception as e:  # noqa: BLE001 — AI не должен ронять запрос
            log.warning("AI недоступен, используем fallback: %s", e)
            ai = dict(FALLBACK_AI)
            ai_available = False

        # 2. Сохранение + метрики
        submission_id = self.submissions.save(data, ai, ai_available)
        self.metrics.record(ai["sentiment"], ai["category"], ai["priority"], ai_available)

        # 3. Email — в фоне (BackgroundTasks): ответ не ждёт SMTP (с ретраями отправка
        #    может занять секунды). email_sent=true означает «поставлено на отправку».
        email_queued = self.email.is_configured()
        if email_queued:
            background_tasks.add_task(self.email.send_notifications, data, ai)

        log.info(
            "Обращение обработано id=%s ai_available=%s category=%s email_queued=%s",
            submission_id, ai_available, ai["category"], email_queued,
        )
        return {
            "status": "ok",
            "submission_id": submission_id,
            "ai": ai,
            "ai_available": ai_available,
            "email_sent": email_queued,
        }
