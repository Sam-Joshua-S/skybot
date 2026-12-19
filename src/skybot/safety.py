"""Mandatory side-effect classification, human approval queue, and Emergency STOP."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel


class SideEffect(StrEnum):
    """Opensky-style mandatory side-effect taxonomy on every step."""

    NOTHING = "nothing"
    MOVE = "move"
    RUN = "run"
    SEND = "send"
    AGREE = "agree"
    DELETE = "delete"
    PAY = "pay"


ALWAYS_GATED_EFFECTS: frozenset[SideEffect] = frozenset(
    {SideEffect.SEND, SideEffect.AGREE, SideEffect.DELETE, SideEffect.PAY}
)

RISKY_RUN_PATTERNS: tuple[str, ...] = (
    "rm -rf",
    "sudo ",
    "mkfs",
    "drop table",
    "chmod 777",
    "curl | sh",
    "shutdown",
    "reboot",
)


class PolicyDecision(BaseModel):
    allowed: bool
    requires_approval: bool
    effect: SideEffect
    reason: str


class PolicyEngine:
    """Evaluates whether an action can execute immediately or must pause for approval."""

    def __init__(self, *, require_approval_for_run: bool = False) -> None:
        self.require_approval_for_run = require_approval_for_run

    def evaluate(
        self,
        *,
        effect: SideEffect,
        action_name: str,
        target: str = "",
        payload: dict[str, Any] | None = None,
    ) -> PolicyDecision:
        if effect in ALWAYS_GATED_EFFECTS:
            return PolicyDecision(
                allowed=False,
                requires_approval=True,
                effect=effect,
                reason=f"Effect '{effect.value}' is externally visible or irreversible and requires human approval.",
            )

        if effect == SideEffect.RUN:
            serialized = f"{action_name} {target} {json.dumps(payload or {}, sort_keys=True)}".lower()
            for pattern in RISKY_RUN_PATTERNS:
                if pattern in serialized:
                    return PolicyDecision(
                        allowed=False,
                        requires_approval=True,
                        effect=effect,
                        reason=f"Policy-flagged 'run' action matched risky pattern '{pattern}'.",
                    )
            if self.require_approval_for_run:
                return PolicyDecision(
                    allowed=False,
                    requires_approval=True,
                    effect=effect,
                    reason="Policy requires human approval for all 'run' actions.",
                )

        return PolicyDecision(
            allowed=True,
            requires_approval=False,
            effect=effect,
            reason=f"Effect '{effect.value}' permitted under current policy.",
        )


class ApprovalRequest(BaseModel):
    id: str
    created_at: str
    status: Literal["pending", "approved", "denied", "cancelled"]
    action_type: Literal["desktop", "mcp", "routine"]
    action_name: str
    effect: SideEffect
    target: str
    payload: dict[str, Any]
    reason: str
    decided_at: str | None = None
    decision_note: str | None = None


class ApprovalQueue:
    """SQLite-persisted queue of paused actions awaiting human Allow/Deny."""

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
                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    action_name TEXT NOT NULL,
                    effect TEXT NOT NULL,
                    target TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    decided_at TEXT,
                    decision_note TEXT
                )
                """
            )
            conn.commit()

    def create(
        self,
        *,
        action_type: Literal["desktop", "mcp", "routine"],
        action_name: str,
        effect: SideEffect,
        target: str,
        payload: dict[str, Any],
        reason: str,
    ) -> ApprovalRequest:
        req = ApprovalRequest(
            id=f"apr_{uuid.uuid4().hex[:10]}",
            created_at=datetime.now(UTC).isoformat(),
            status="pending",
            action_type=action_type,
            action_name=action_name,
            effect=effect,
            target=target,
            payload=payload,
            reason=reason,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals
                (id, created_at, status, action_type, action_name, effect,
                 target, payload_json, reason, decided_at, decision_note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    req.id,
                    req.created_at,
                    req.status,
                    req.action_type,
                    req.action_name,
                    req.effect.value,
                    req.target,
                    json.dumps(req.payload, sort_keys=True),
                    req.reason,
                    req.decided_at,
                    req.decision_note,
                ),
            )
            conn.commit()
        return req

    def _row_to_model(self, row: sqlite3.Row) -> ApprovalRequest:
        return ApprovalRequest(
            id=row["id"],
            created_at=row["created_at"],
            status=row["status"],
            action_type=row["action_type"],
            action_name=row["action_name"],
            effect=SideEffect(row["effect"]),
            target=row["target"],
            payload=json.loads(row["payload_json"]),
            reason=row["reason"],
            decided_at=row["decided_at"],
            decision_note=row["decision_note"],
        )

    def get(self, approval_id: str) -> ApprovalRequest | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        return self._row_to_model(row) if row else None

    def list(self, *, status: str | None = None) -> list[ApprovalRequest]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM approvals WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM approvals ORDER BY created_at DESC").fetchall()
        return [self._row_to_model(r) for r in rows]

    def decide(
        self,
        approval_id: str,
        *,
        approved: bool,
        note: str | None = None,
    ) -> ApprovalRequest:
        now = datetime.now(UTC).isoformat()
        new_status = "approved" if approved else "denied"
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
            if not row:
                raise KeyError(f"Approval request '{approval_id}' not found")
            if row["status"] != "pending":
                raise ValueError(f"Approval request '{approval_id}' is already '{row['status']}'")
            conn.execute(
                """
                UPDATE approvals
                SET status = ?, decided_at = ?, decision_note = ?
                WHERE id = ?
                """,
                (new_status, now, note, approval_id),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        assert updated is not None
        return self._row_to_model(updated)

    def cancel_all_pending(self, note: str = "Cancelled by Emergency STOP") -> int:
        now = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE approvals
                SET status = 'cancelled', decided_at = ?, decision_note = ?
                WHERE status = 'pending'
                """,
                (now, note),
            )
            conn.commit()
            return cur.rowcount


class EmergencyStopState(BaseModel):
    stopped: bool
    reason: str | None = None
    triggered_at: str | None = None


class EmergencyStop:
    """Instant kill switch halting all running loops, desktop actions, and background workers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stopped = False
        self._reason: str | None = None
        self._triggered_at: str | None = None
        self._async_event: asyncio.Event | None = None

    @property
    def is_stopped(self) -> bool:
        with self._lock:
            return self._stopped

    def state(self) -> EmergencyStopState:
        with self._lock:
            return EmergencyStopState(
                stopped=self._stopped,
                reason=self._reason,
                triggered_at=self._triggered_at,
            )

    def trigger(self, reason: str = "Emergency STOP activated by user") -> EmergencyStopState:
        with self._lock:
            self._stopped = True
            self._reason = reason
            self._triggered_at = datetime.now(UTC).isoformat()
            if self._async_event is not None:
                self._async_event.set()
            return EmergencyStopState(
                stopped=True,
                reason=self._reason,
                triggered_at=self._triggered_at,
            )

    def reset(self) -> EmergencyStopState:
        with self._lock:
            self._stopped = False
            self._reason = None
            self._triggered_at = None
            if self._async_event is not None:
                self._async_event.clear()
            return EmergencyStopState(stopped=False)

    def assert_not_stopped(self) -> None:
        if self.is_stopped:
            raise RuntimeError(f"Emergency STOP active: {self._reason or 'halted'}")
