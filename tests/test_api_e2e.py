"""End-to-end FastAPI tests for SkyBot Command Center API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from skybot.api import create_app
from skybot.config import SkyBotConfig


def test_full_api_e2e_flow(tmp_path: Path) -> None:
    app = create_app(
        SkyBotConfig(
            db_path=tmp_path / "e2e.db",
            mock_mode=True,
            desktop_driver="virtual",
            privacy_lock=True,
        )
    )
    client = TestClient(app)

    # Health check
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["privacy_lock"] is True
    assert len(health["desktop_actions"]) == 14

    # Chat triggers grounding overlays + paused SEND approval
    chat = client.post(
        "/api/chat",
        json={"message": "Highlight Send Message and send the Q4 rollout email", "use_vision": True},
    )
    assert chat.status_code == 200
    body = chat.json()
    assert len(body["executed_actions"]) == 2  # box + label
    assert len(body["pending_approvals"]) == 1
    apr_id = body["pending_approvals"][0]["id"]

    # Screenshot returns real PNG with overlays
    shot = client.get("/api/desktop/screenshot")
    assert shot.status_code == 200
    assert shot.headers["content-type"] == "image/png"
    assert shot.content.startswith(b"\x89PNG")

    # Approve the paused SEND action
    dec = client.post(f"/api/approvals/{apr_id}/decide", json={"approved": True, "note": "Looks good"})
    assert dec.status_code == 200
    assert dec.json()["approval"]["status"] == "approved"
    assert dec.json()["execution"]["status"] == "executed"

    # Memory & Routines
    mem = client.post("/api/memory", json={"content": "Use qwen3-vl:8b locally", "category": "fact", "tags": ["vlm"]})
    assert mem.status_code == 200
    routines = client.get("/api/routines").json()["routines"]
    assert len(routines) >= 1
    run = client.post(f"/api/routines/{routines[0]['id']}/run")
    assert run.status_code == 200
    assert run.json()["status"] == "ok"

    # Audit chain verification
    ver = client.get("/api/audit/verify").json()
    assert ver["valid"] is True
    assert ver["total_entries"] >= 6

    # Emergency STOP & reset
    stop = client.post("/api/emergency-stop", json={"reason": "E2E test stop"})
    assert stop.status_code == 200
    assert stop.json()["state"]["stopped"] is True
    blocked = client.post("/api/chat", json={"message": "hello"})
    assert blocked.status_code == 423
    reset = client.post("/api/emergency-stop/reset")
    assert reset.status_code == 200
    assert reset.json()["stopped"] is False
