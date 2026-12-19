"""Tamper-evident SHA-256 hash-chained SQLite audit log."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

GENESIS_HASH = "0" * 64


class AuditEntry(BaseModel):
    id: str
    seq: int
    timestamp: str
    event_type: str
    actor: str
    action: str
    effect: str
    target: str
    payload: dict[str, Any]
    outcome: str
    prev_hash: str
    entry_hash: str


class AuditVerificationResult(BaseModel):
    valid: bool
    total_entries: int
    broken_seq: int | None = None
    reason: str = "ok"
    head_hash: str = GENESIS_HASH


def _compute_entry_hash(
    *,
    seq: int,
    timestamp: str,
    event_type: str,
    actor: str,
    action: str,
    effect: str,
    target: str,
    payload_json: str,
    outcome: str,
    prev_hash: str,
) -> str:
    canonical = "|".join(
        [
            str(seq),
            timestamp,
            event_type,
            actor,
            action,
            effect,
            target,
            payload_json,
            outcome,
            prev_hash,
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditLog:
    """Append-only hash-chained audit ledger persisted in SQLite."""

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
                CREATE TABLE IF NOT EXISTS audit_log (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    effect TEXT NOT NULL,
                    target TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record(
        self,
        *,
        event_type: str,
        actor: str,
        action: str,
        effect: str = "nothing",
        target: str = "",
        payload: dict[str, Any] | None = None,
        outcome: str = "ok",
    ) -> AuditEntry:
        payload_dict = payload or {}
        payload_json = json.dumps(payload_dict, sort_keys=True, separators=(",", ":"))
        timestamp = datetime.now(UTC).isoformat()
        entry_id = f"aud_{uuid.uuid4().hex[:12]}"

        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT seq, entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            next_seq = (int(row["seq"]) + 1) if row else 1
            prev_hash = str(row["entry_hash"]) if row else GENESIS_HASH

            entry_hash = _compute_entry_hash(
                seq=next_seq,
                timestamp=timestamp,
                event_type=event_type,
                actor=actor,
                action=action,
                effect=effect,
                target=target,
                payload_json=payload_json,
                outcome=outcome,
                prev_hash=prev_hash,
            )

            conn.execute(
                """
                INSERT INTO audit_log
                (seq, id, timestamp, event_type, actor, action, effect, target,
                 payload_json, outcome, prev_hash, entry_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    next_seq,
                    entry_id,
                    timestamp,
                    event_type,
                    actor,
                    action,
                    effect,
                    target,
                    payload_json,
                    outcome,
                    prev_hash,
                    entry_hash,
                ),
            )
            conn.commit()

        return AuditEntry(
            id=entry_id,
            seq=next_seq,
            timestamp=timestamp,
            event_type=event_type,
            actor=actor,
            action=action,
            effect=effect,
            target=target,
            payload=payload_dict,
            outcome=outcome,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )

    def list_entries(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        event_type: str | None = None,
    ) -> list[AuditEntry]:
        with self._connect() as conn:
            if event_type:
                rows = conn.execute(
                    """
                    SELECT * FROM audit_log
                    WHERE event_type = ?
                    ORDER BY seq DESC
                    LIMIT ? OFFSET ?
                    """,
                    (event_type, limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM audit_log ORDER BY seq DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        return [
            AuditEntry(
                id=r["id"],
                seq=int(r["seq"]),
                timestamp=r["timestamp"],
                event_type=r["event_type"],
                actor=r["actor"],
                action=r["action"],
                effect=r["effect"],
                target=r["target"],
                payload=json.loads(r["payload_json"]),
                outcome=r["outcome"],
                prev_hash=r["prev_hash"],
                entry_hash=r["entry_hash"],
            )
            for r in rows
        ]

    def verify_chain(self) -> AuditVerificationResult:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM audit_log ORDER BY seq ASC").fetchall()

        expected_prev = GENESIS_HASH
        expected_seq = 1
        head_hash = GENESIS_HASH

        for r in rows:
            seq = int(r["seq"])
            if seq != expected_seq:
                return AuditVerificationResult(
                    valid=False,
                    total_entries=len(rows),
                    broken_seq=seq,
                    reason=f"Sequence gap detected: expected {expected_seq}, got {seq}",
                    head_hash=head_hash,
                )
            if r["prev_hash"] != expected_prev:
                return AuditVerificationResult(
                    valid=False,
                    total_entries=len(rows),
                    broken_seq=seq,
                    reason=f"Broken prev_hash link at seq {seq}",
                    head_hash=head_hash,
                )
            recomputed = _compute_entry_hash(
                seq=seq,
                timestamp=r["timestamp"],
                event_type=r["event_type"],
                actor=r["actor"],
                action=r["action"],
                effect=r["effect"],
                target=r["target"],
                payload_json=r["payload_json"],
                outcome=r["outcome"],
                prev_hash=r["prev_hash"],
            )
            if recomputed != r["entry_hash"]:
                return AuditVerificationResult(
                    valid=False,
                    total_entries=len(rows),
                    broken_seq=seq,
                    reason=f"Hash mismatch (tampered entry) at seq {seq}",
                    head_hash=head_hash,
                )
            expected_prev = recomputed
            head_hash = recomputed
            expected_seq += 1

        return AuditVerificationResult(
            valid=True,
            total_entries=len(rows),
            broken_seq=None,
            reason="ok",
            head_hash=head_hash,
        )
