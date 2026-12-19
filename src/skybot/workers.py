"""Async background task workers with status tracking and Emergency STOP integration."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel

from skybot.safety import EmergencyStop

TaskStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class BackgroundTaskItem(BaseModel):
    id: str
    title: str
    status: TaskStatus
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    result: Any = None
    error: str | None = None


class BackgroundWorkerPool:
    """Tracks and runs async background tasks with instant Emergency STOP cancellation."""

    def __init__(self, emergency_stop: EmergencyStop) -> None:
        self.emergency_stop = emergency_stop
        self._items: dict[str, BackgroundTaskItem] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def list(self) -> list[BackgroundTaskItem]:
        return sorted(self._items.values(), key=lambda x: x.created_at, reverse=True)

    def get(self, task_id: str) -> BackgroundTaskItem | None:
        return self._items.get(task_id)

    def submit(
        self,
        *,
        title: str,
        coro_factory: Callable[[], Awaitable[Any]],
    ) -> BackgroundTaskItem:
        self.emergency_stop.assert_not_stopped()
        item = BackgroundTaskItem(
            id=f"tsk_{uuid.uuid4().hex[:10]}",
            title=title,
            status="queued",
            created_at=datetime.now(UTC).isoformat(),
        )
        self._items[item.id] = item

        async def _runner() -> None:
            if self.emergency_stop.is_stopped:
                item.status = "cancelled"
                item.finished_at = datetime.now(UTC).isoformat()
                item.error = "Halted by Emergency STOP"
                return
            item.status = "running"
            item.started_at = datetime.now(UTC).isoformat()
            try:
                res = await coro_factory()
                if self.emergency_stop.is_stopped:
                    item.status = "cancelled"
                    item.error = "Halted by Emergency STOP"
                else:
                    item.status = "completed"
                    item.result = res
            except asyncio.CancelledError:
                item.status = "cancelled"
                item.error = "Cancelled by Emergency STOP"
                raise
            except Exception as exc:
                item.status = "failed"
                item.error = str(exc)
            finally:
                item.finished_at = datetime.now(UTC).isoformat()

        task = asyncio.create_task(_runner(), name=f"skybot-{item.id}")
        self._tasks[item.id] = task
        return item

    def cancel_all(self, reason: str = "Emergency STOP") -> int:
        cancelled = 0
        for tid, task in list(self._tasks.items()):
            if not task.done():
                task.cancel()
                cancelled += 1
                item = self._items.get(tid)
                if item and item.status in {"queued", "running"}:
                    item.status = "cancelled"
                    item.error = reason
                    item.finished_at = datetime.now(UTC).isoformat()
        return cancelled
