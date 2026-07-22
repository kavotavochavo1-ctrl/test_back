"""AI-анализ обращения через OpenRouter. Один вызов -> sentiment/category/priority/reply.

Сервис только выполняет вызов и нормализует ответ. Fallback при недоступности
AI реализован на уровне ContactService (чтобы бизнес-цикл не падал).
"""
import json

import httpx

from app.core.logging import get_logger

log = get_logger()

SYSTEM_PROMPT = (
    "Ты — ассистент службы поддержки. Проанализируй обращение пользователя и верни "
    "ТОЛЬКО валидный JSON без markdown по схеме: "
    '{"sentiment": "...", "category": "...", "priority": "...", "reply": "..."}. '
    "sentiment: одно из positive|negative|neutral. "
    "category: одно из Complaint|Question|Praise|Spam|Business|Employment. "
    "priority: одно из low|normal|high (жалобы и срочные проблемы = high, спам = low). "
    "reply: 1-2 вежливых предложения на языке обращения."
)

ALLOWED_SENTIMENT = {"positive", "negative", "neutral"}
ALLOWED_CATEGORY = {"Complaint", "Question", "Praise", "Spam", "Business", "Employment"}
ALLOWED_PRIORITY = {"low", "normal", "high"}


class AIService:
    def __init__(self, api_key: str, model: str, base_url: str, timeout: float):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def analyze(self, comment: str) -> dict:
        """Возвращает нормализованный dict. Бросает исключение при любой ошибке."""
        if not self.api_key:
            raise RuntimeError("AI не сконфигурирован (нет OPENROUTER_API_KEY)")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": comment},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.3,
            "max_tokens": 300,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions", json=payload, headers=headers
            )
            resp.raise_for_status()
            data = resp.json()

        content = data["choices"][0]["message"]["content"]
        return self._normalize(json.loads(content))

    @staticmethod
    def _normalize(p: dict) -> dict:
        """Приводим ответ модели к разрешённым значениям (модель может ошибиться)."""
        sentiment = str(p.get("sentiment", "")).strip().lower()
        raw_cat = str(p.get("category", "")).strip()
        category = raw_cat[:1].upper() + raw_cat[1:].lower() if raw_cat else ""
        priority = str(p.get("priority", "")).strip().lower()
        reply = str(p.get("reply", "")).strip()

        if sentiment not in ALLOWED_SENTIMENT:
            sentiment = "neutral"
        if category not in ALLOWED_CATEGORY:
            category = "Question"
        if priority not in ALLOWED_PRIORITY:
            priority = "normal"
        if not reply:
            reply = "Спасибо за обращение! Мы свяжемся с вами в ближайшее время."

        return {"sentiment": sentiment, "category": category, "priority": priority, "reply": reply}
