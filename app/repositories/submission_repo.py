"""История обращений в SQLite (stdlib sqlite3, без ORM)."""
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone


class SubmissionRepo:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def _init_db(self) -> None:
        with self._conn() as c:
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS submissions (
                    id           TEXT PRIMARY KEY,
                    name         TEXT NOT NULL,
                    phone        TEXT,
                    email        TEXT NOT NULL,
                    comment      TEXT NOT NULL,
                    sentiment    TEXT,
                    category     TEXT,
                    priority     TEXT,
                    ai_available INTEGER,
                    created_at   TEXT NOT NULL
                )
                """
            )

    def save(self, data: dict, ai: dict, ai_available: bool) -> str:
        sid = str(uuid.uuid4())
        created = datetime.now(timezone.utc).isoformat()
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT INTO submissions "
                "(id, name, phone, email, comment, sentiment, category, priority, ai_available, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sid, data["name"], data.get("phone"), data["email"], data["comment"],
                    ai.get("sentiment"), ai.get("category"), ai.get("priority"),
                    1 if ai_available else 0, created,
                ),
            )
        return sid

    def recent(self, limit: int = 6) -> list[dict]:
        with self._conn() as c:
            c.row_factory = sqlite3.Row
            rows = c.execute(
                "SELECT name, comment, sentiment, category, created_at "
                "FROM submissions ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        result = []
        for r in rows:
            comment = r["comment"] or ""
            preview = comment[:60] + ("…" if len(comment) > 60 else "")
            result.append({
                "name": (r["name"] or "").split(" ")[0],
                "created_at": r["created_at"],
                "sentiment": r["sentiment"],
                "category": r["category"],
                "comment_preview": preview,
            })
        return result
