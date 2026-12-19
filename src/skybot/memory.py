"""Durable SQLite memory store for facts, preferences, and workstreams."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

MemoryCategory = Literal["fact", "preference", "workstream"]


class MemoryItem(BaseModel):
    id: str
    category: MemoryCategory
    content: str
    tags: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str


class MemoryStore:
    """Persistent memory store supporting add, search, list, and forget."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _row_to_model(self, row: sqlite3.Row) -> MemoryItem:
        return MemoryItem(
            id=row["id"],
            category=row["category"],
            content=row["content"],
            tags=json.loads(row["tags_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def add(
        self,
        *,
        content: str,
        category: MemoryCategory = "fact",
        tags: list[str] | None = None,
    ) -> MemoryItem:
        clean = content.strip()
        if not clean:
            raise ValueError("Memory content cannot be empty.")
        now = datetime.now(UTC).isoformat()
        item = MemoryItem(
            id=f"mem_{uuid.uuid4().hex[:10]}",
            category=category,
            content=clean,
            tags=tags or [],
            created_at=now,
            updated_at=now,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memories (id, category, content, tags_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    item.category,
                    item.content,
                    json.dumps(item.tags),
                    item.created_at,
                    item.updated_at,
                ),
            )
            conn.commit()
        return item

    def list(self, *, category: MemoryCategory | None = None, limit: int = 100) -> list[MemoryItem]:
        with self._connect() as conn:
            if category:
                rows = conn.execute(
                    "SELECT * FROM memories WHERE category = ? ORDER BY updated_at DESC LIMIT ?",
                    (category, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_model(r) for r in rows]

    def search(self, query: str, *, limit: int = 25) -> list[MemoryItem]:
        q = f"%{query.strip().lower()}%"
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM memories
                WHERE lower(content) LIKE ? OR lower(tags_json) LIKE ? OR lower(category) LIKE ?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (q, q, q, limit),
            ).fetchall()
        return [self._row_to_model(r) for r in rows]

    def forget(self, memory_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            conn.commit()
            return cur.rowcount > 0
