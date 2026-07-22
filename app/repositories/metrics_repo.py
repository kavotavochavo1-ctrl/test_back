"""Счётчики статистики обращений. Хранение — JSON-файл."""
import json
import os
import threading


def _empty() -> dict:
    return {
        "total": 0,
        "by_sentiment": {},
        "by_category": {},
        "by_priority": {},
        "ai_failures": 0,
    }


class MetricsRepo:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return _empty()

    def _save(self, data: dict) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def record(self, sentiment: str, category: str, priority: str, ai_available: bool) -> None:
        with self._lock:
            d = self._load()
            d["total"] = d.get("total", 0) + 1
            for bucket, key in (
                ("by_sentiment", sentiment),
                ("by_category", category),
                ("by_priority", priority),
            ):
                if key:
                    d[bucket][key] = d[bucket].get(key, 0) + 1
            if not ai_available:
                d["ai_failures"] = d.get("ai_failures", 0) + 1
            self._save(d)

    def snapshot(self) -> dict:
        with self._lock:
            return self._load()
