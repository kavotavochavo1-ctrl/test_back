"""Файловый rate limiter: sliding window по ключу (IP), хранение в JSON."""
import json
import os
import threading
import time


class RateLimitRepo:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save(self, data: dict) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)  # атомарная запись

    def check(self, key: str, max_requests: int, window: int) -> tuple[bool, int]:
        """Разрешён ли запрос. Возвращает (allowed, retry_after_seconds).

        ponytail: глобальный threading.Lock + перезапись всего файла на каждый
        запрос. Для single-worker демо этого хватает; при нескольких воркерах
        заменить на Redis/общий стор.
        """
        now = time.time()
        with self._lock:
            data = self._load()
            hits = [t for t in data.get(key, []) if now - t < window]
            if len(hits) >= max_requests:
                retry = int(window - (now - hits[0])) + 1
                data[key] = hits
                self._save(data)
                return False, max(retry, 1)
            hits.append(now)
            data[key] = hits
            # попутная чистка протухших ключей
            data = {k: v for k, v in data.items() if any(now - t < window for t in v)}
            self._save(data)
            return True, 0
