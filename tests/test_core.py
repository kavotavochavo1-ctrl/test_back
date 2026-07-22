"""Быстрые проверки нетривиальной логики: нормализация AI, rate limit, валидация.

Запуск:  pytest -q
Сеть не требуется.
"""
import pytest
from pydantic import ValidationError

from app.repositories.rate_limit_repo import RateLimitRepo
from app.schemas.contact import ContactIn
from app.services.ai_service import AIService


def test_ai_normalize_coerces_bad_values():
    out = AIService._normalize(
        {"sentiment": "VERY GOOD", "category": "banana", "priority": "urgent", "reply": ""}
    )
    assert out["sentiment"] == "neutral"
    assert out["category"] == "Question"
    assert out["priority"] == "normal"
    assert out["reply"]  # пустой reply заменяется на fallback


def test_ai_normalize_keeps_valid_values():
    out = AIService._normalize(
        {"sentiment": "positive", "category": "praise", "priority": "high", "reply": "ok"}
    )
    assert out == {"sentiment": "positive", "category": "Praise", "priority": "high", "reply": "ok"}


def test_rate_limit_blocks_after_max(tmp_path):
    repo = RateLimitRepo(str(tmp_path / "rl.json"))
    for _ in range(3):
        allowed, _ = repo.check("1.1.1.1", max_requests=3, window=60)
        assert allowed
    allowed, retry = repo.check("1.1.1.1", max_requests=3, window=60)
    assert not allowed
    assert retry > 0


def test_rate_limit_is_per_key(tmp_path):
    repo = RateLimitRepo(str(tmp_path / "rl.json"))
    repo.check("a", 1, 60)
    blocked, _ = repo.check("a", 1, 60)
    allowed, _ = repo.check("b", 1, 60)
    assert not blocked
    assert allowed


def test_contact_validation_ok():
    m = ContactIn(name="Иван", email="a@b.com", comment="привет", phone="+7 916 123-45-67")
    assert m.phone == "+7 916 123-45-67"


def test_contact_validation_rejects_bad_input():
    with pytest.raises(ValidationError):
        ContactIn(name="", email="a@b.com", comment="hi")
    with pytest.raises(ValidationError):
        ContactIn(name="Иван", email="not-an-email", comment="hi")
    with pytest.raises(ValidationError):
        ContactIn(name="Иван", email="a@b.com", comment="hi", phone="abc")
