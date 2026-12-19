"""SQLite-persisted routines and scheduled automations (cron / @every)."""

from __future__ import annotations

import re
import sqlite3
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

ScheduleKind = Literal["every", "cron"]


def parse_schedule_seconds(schedule: str) -> int:
    """Validate and parse @every / @hourly / @daily / 5-field cron into interval seconds."""
    expr = schedule.strip().lower()
    if expr == "@hourly":
        return 3600
    if expr == "@daily":
        return 86400
    m = re.fullmatch(r"@every\s+(\d+)([smhd])", expr)
    if m:
        val = int(m.group(1))
        unit = m.group(2)
        if val <= 0:
            raise ValueError("Interval must be positive.")
        mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
        return val * mult

    parts = expr.split()
    if len(parts) == 5:
        minute = parts[0]
        if minute.startswith("*/") and minute[2:].isdigit():
            step = int(minute[2:])
            if step <= 0 or step > 59:
                raise ValueError("Cron minute step must be 1..59.")
            return step * 60
        return 3600

    raise ValueError(
        f"Unsupported schedule '{schedule}'. Use '@every 15m', '@hourly', '@daily', or 5-field cron."
    )


class Routine(BaseModel):
    id: str
    name: str
    schedule: str
    prompt: str
    enabled: bool = True
    created_at: str
    last_run_at: str | None = None
    next_run_at: str | None = None
    run_count: int = 0


class RoutineRun(BaseModel):
    id: str
    routine_id: str
    started_at: str
    finished_at: str
    status: Literal["ok", "paused_for_approval", "error", "stopped"]
    summary: str


class RoutineStore:
    """SQLite persistence for scheduled routines and execution history."""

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
                CREATE TABLE IF NOT EXISTS routines (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    schedule TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    last_run_at TEXT,
                    next_run_at TEXT,
                    run_count INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS routine_runs (
                    id TEXT PRIMARY KEY,
                    routine_id TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    summary TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _row_to_routine(self, row: sqlite3.Row) -> Routine:
        return Routine(
            id=row["id"],
            name=row["name"],
            schedule=row["schedule"],
            prompt=row["prompt"],
            enabled=bool(row["enabled"]),
            created_at=row["created_at"],
            last_run_at=row["last_run_at"],
            next_run_at=row["next_run_at"],
            run_count=int(row["run_count"]),
        )

    def create(self, *, name: str, schedule: str, prompt: str, enabled: bool = True) -> Routine:
        interval_s = parse_schedule_seconds(schedule)
        now = datetime.now(UTC)
        next_run = (now + timedelta(seconds=interval_s)).isoformat() if enabled else None
        routine = Routine(
            id=f"rtn_{uuid.uuid4().hex[:10]}",
            name=name.strip(),
            schedule=schedule.strip(),
            prompt=prompt.strip(),
            enabled=enabled,
            created_at=now.isoformat(),
            next_run_at=next_run,
            run_count=0,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO routines
                (id, name, schedule, prompt, enabled, created_at, last_run_at, next_run_at, run_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    routine.id,
                    routine.name,
                    routine.schedule,
                    routine.prompt,
                    int(routine.enabled),
                    routine.created_at,
                    routine.last_run_at,
                    routine.next_run_at,
                    routine.run_count,
                ),
            )
            conn.commit()
        return routine

    def get(self, routine_id: str) -> Routine | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM routines WHERE id = ?", (routine_id,)).fetchone()
        return self._row_to_routine(row) if row else None

    def list(self) -> list[Routine]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM routines ORDER BY created_at DESC").fetchall()
        return [self._row_to_routine(r) for r in rows]

    def set_enabled(self, routine_id: str, enabled: bool) -> Routine:
        routine = self.get(routine_id)
        if not routine:
            raise KeyError(f"Routine '{routine_id}' not found")
        next_run = (
            (datetime.now(UTC) + timedelta(seconds=parse_schedule_seconds(routine.schedule))).isoformat()
            if enabled
            else None
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE routines SET enabled = ?, next_run_at = ? WHERE id = ?",
                (int(enabled), next_run, routine_id),
            )
            conn.commit()
        updated = self.get(routine_id)
        assert updated is not None
        return updated

    def delete(self, routine_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM routines WHERE id = ?", (routine_id,))
            conn.commit()
            return cur.rowcount > 0

    def record_run(
        self,
        routine_id: str,
        *,
        started_at: str,
        status: Literal["ok", "paused_for_approval", "error", "stopped"],
        summary: str,
    ) -> RoutineRun:
        routine = self.get(routine_id)
        if not routine:
            raise KeyError(f"Routine '{routine_id}' not found")
        now = datetime.now(UTC)
        finished_at = now.isoformat()
        next_run = (
            (now + timedelta(seconds=parse_schedule_seconds(routine.schedule))).isoformat()
            if routine.enabled
            else None
        )
        run = RoutineRun(
            id=f"run_{uuid.uuid4().hex[:10]}",
            routine_id=routine_id,
            started_at=started_at,
            finished_at=finished_at,
            status=status,
            summary=summary,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO routine_runs (id, routine_id, started_at, finished_at, status, summary)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run.id, run.routine_id, run.started_at, run.finished_at, run.status, run.summary),
            )
            conn.execute(
                """
                UPDATE routines
                SET last_run_at = ?, next_run_at = ?, run_count = run_count + 1
                WHERE id = ?
                """,
                (finished_at, next_run, routine_id),
            )
            conn.commit()
        return run

    def list_runs(self, *, routine_id: str | None = None, limit: int = 50) -> list[RoutineRun]:
        with self._connect() as conn:
            if routine_id:
                rows = conn.execute(
                    "SELECT * FROM routine_runs WHERE routine_id = ? ORDER BY started_at DESC LIMIT ?",
                    (routine_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM routine_runs ORDER BY started_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            RoutineRun(
                id=r["id"],
                routine_id=r["routine_id"],
                started_at=r["started_at"],
                finished_at=r["finished_at"],
                status=r["status"],
                summary=r["summary"],
            )
            for r in rows
        ]
