"""Tests for routines, durable memory, MCP tools, background workers, and SHA-256 audit log."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from skybot.audit import AuditLog
from skybot.config import SkyBotConfig
from skybot.engine import SkyBotEngine
from skybot.routines import parse_schedule_seconds


def test_durable_memory_crud(tmp_path: Path) -> None:
    engine = SkyBotEngine(SkyBotConfig(db_path=tmp_path / "mem.db", mock_mode=True))
    item = engine.memory.add(
        category="fact",
        content="Primary vLLM server runs Qwen3-VL-32B on port 8000",
        tags=["vllm", "gpu"],
    )
    found = engine.memory.search("Qwen3-VL-32B")
    assert any(m.id == item.id for m in found)
    assert engine.memory.forget(item.id) is True
    assert not any(m.id == item.id for m in engine.memory.search("Qwen3-VL-32B"))


@pytest.mark.asyncio
async def test_routines_scheduler_and_run_history(tmp_path: Path) -> None:
    assert parse_schedule_seconds("@every 15m") == 900
    assert parse_schedule_seconds("*/5 * * * *") == 300
    with pytest.raises(ValueError):
        parse_schedule_seconds("not a schedule")

    engine = SkyBotEngine(SkyBotConfig(db_path=tmp_path / "rtn.db", mock_mode=True))
    rtn = engine.routines.create(
        name="Health Pulse",
        schedule="@every 10m",
        prompt="Run system health check",
    )
    run = await engine.run_routine_now(rtn.id)
    assert run.status == "ok"
    updated = engine.routines.get(rtn.id)
    assert updated is not None and updated.run_count == 1
    assert len(engine.routines.list_runs(routine_id=rtn.id)) == 1


@pytest.mark.asyncio
async def test_mcp_registry_and_gating(tmp_path: Path) -> None:
    engine = SkyBotEngine(SkyBotConfig(db_path=tmp_path / "mcp.db", mock_mode=True))
    names = {t.name for t in engine.mcp.list_tools()}
    assert {"system.health", "workspace.ping", "webhook.dispatch"}.issubset(names)

    safe_env = await engine.invoke_mcp_tool(tool_name="system.health")
    assert safe_env.status == "executed"
    assert safe_env.result is not None and safe_env.result.output["status"] == "healthy"

    gated_env = await engine.invoke_mcp_tool(
        tool_name="webhook.dispatch",
        arguments={"url": "https://hooks.example.invalid/ops", "payload": {"ok": True}},
    )
    assert gated_env.status == "paused_for_approval"
    assert gated_env.approval is not None

    approved = await engine.resolve_approval(gated_env.approval.id, approved=True)
    assert approved["execution"]["status"] == "executed"
    assert approved["execution"]["result"]["output"]["dispatched"] is True


@pytest.mark.asyncio
async def test_background_worker_completes_and_stop_cancels(tmp_path: Path) -> None:
    engine = SkyBotEngine(SkyBotConfig(db_path=tmp_path / "wrk.db", mock_mode=True))
    item = engine.submit_background_task(title="Check health", prompt="Run system health")
    await asyncio.sleep(0.05)
    done = engine.workers.get(item.id)
    assert done is not None and done.status == "completed"

    # Submit a long-running task and cancel via Emergency STOP
    async def _slow() -> str:
        await asyncio.sleep(10)
        return "done"

    slow_item = engine.workers.submit(title="Slow worker", coro_factory=_slow)
    await asyncio.sleep(0.02)
    stop_out = engine.trigger_emergency_stop("Cancel worker")
    assert stop_out["cancelled_tasks"] >= 1
    await asyncio.sleep(0.02)
    assert engine.workers.get(slow_item.id).status == "cancelled"  # type: ignore[union-attr]


def test_audit_hash_chain_and_tamper_detection(tmp_path: Path) -> None:
    db = tmp_path / "audit.db"
    log = AuditLog(db)
    e1 = log.record(event_type="desktop_action", actor="agent", action="desktop.box", target="btn")
    e2 = log.record(event_type="approval_decision", actor="human", action="desktop.click", effect="send", target="btn")
    assert e2.prev_hash == e1.entry_hash

    ok = log.verify_chain()
    assert ok.valid is True
    assert ok.total_entries == 2

    # Tamper directly with SQLite row 1
    conn = sqlite3.connect(db)
    conn.execute("UPDATE audit_log SET target = 'forged_target' WHERE seq = 1")
    conn.commit()
    conn.close()

    tampered = log.verify_chain()
    assert tampered.valid is False
    assert tampered.broken_seq == 1
    assert "tampered" in tampered.reason.lower()
