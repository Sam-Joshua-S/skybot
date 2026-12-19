"""Tests for side-effect gating, approval Allow/Deny, Emergency STOP, and Privacy Lock."""

from __future__ import annotations

from pathlib import Path

import pytest

from skybot.config import SkyBotConfig
from skybot.desktop import DesktopAction, DesktopActionType
from skybot.engine import SkyBotEngine
from skybot.models import DualModelRouter, PrivacyLockViolationError
from skybot.safety import SideEffect


@pytest.mark.asyncio
async def test_risky_effects_pause_allow_and_deny(tmp_path: Path) -> None:
    engine = SkyBotEngine(SkyBotConfig(db_path=tmp_path / "test.db", mock_mode=True))

    # 1. SEND pauses, then Allow executes
    send_act = DesktopAction(
        action=DesktopActionType.CLICK,
        effect=SideEffect.SEND,
        target="Send Email",
        x=1100,
        y=440,
    )
    env = engine.execute_desktop_action(send_act)
    assert env.status == "paused_for_approval"
    assert env.approval is not None
    assert env.approval.effect == SideEffect.SEND

    resolved = await engine.resolve_approval(env.approval.id, approved=True, note="Confirmed")
    assert resolved["approval"]["status"] == "approved"
    assert resolved["execution"]["status"] == "executed"
    assert engine.desktop.get_state().cursor_x == 1100

    # 2. PAY and DELETE pause, Deny blocks execution
    for eff in (SideEffect.PAY, SideEffect.DELETE, SideEffect.AGREE):
        act = DesktopAction(
            action=DesktopActionType.CLICK,
            effect=eff,
            target=f"Action {eff.value}",
            x=100,
            y=100,
        )
        paused = engine.execute_desktop_action(act)
        assert paused.status == "paused_for_approval"
        assert paused.approval is not None
        denied = await engine.resolve_approval(paused.approval.id, approved=False, note="Blocked")
        assert denied["approval"]["status"] == "denied"
        assert denied["execution"] is None

    # 3. Policy-flagged risky RUN pauses
    risky_run = DesktopAction(
        action=DesktopActionType.TYPE,
        effect=SideEffect.RUN,
        target="terminal",
        text="rm -rf /tmp/data",
    )
    paused_run = engine.execute_desktop_action(risky_run)
    assert paused_run.status == "paused_for_approval"


def test_emergency_stop_halts_actions_and_resets(tmp_path: Path) -> None:
    engine = SkyBotEngine(SkyBotConfig(db_path=tmp_path / "stop.db", mock_mode=True))

    # Create a pending approval before STOP
    env = engine.execute_desktop_action(
        DesktopAction(action=DesktopActionType.CLICK, effect=SideEffect.PAY, target="Checkout", x=200, y=200)
    )
    assert env.status == "paused_for_approval"

    stop_res = engine.trigger_emergency_stop("User pressed STOP")
    assert stop_res["state"]["stopped"] is True
    assert stop_res["cancelled_approvals"] == 1

    with pytest.raises(RuntimeError, match="Emergency STOP"):
        engine.execute_desktop_action(
            DesktopAction(action=DesktopActionType.MOVE, effect=SideEffect.MOVE, x=10, y=10)
        )

    engine.reset_emergency_stop()
    res = engine.execute_desktop_action(
        DesktopAction(action=DesktopActionType.MOVE, effect=SideEffect.MOVE, x=10, y=10)
    )
    assert res.status == "executed"


@pytest.mark.asyncio
async def test_privacy_lock_blocks_remote_and_silent_fallback() -> None:
    # Direct cloud route blocked when privacy_lock=True
    router = DualModelRouter(
        vision_provider="openrouter",
        vision_model="qwen/qwen2.5-vl-72b-instruct",
        privacy_lock=True,
        allow_cloud_open_weights=True,
        mock_mode=False,
    )
    with pytest.raises(PrivacyLockViolationError):
        await router.route(role="vision", prompt="Inspect screen")

    # Local unreachable provider must NEVER silently fall back to cloud endpoint!
    local_router = DualModelRouter(
        vision_provider="ollama",
        vision_model="qwen3-vl:8b",
        vision_base_url="http://127.0.0.1:19999/v1",
        privacy_lock=True,
        allow_cloud_open_weights=True,
        mock_mode=False,
        fallback_provider="openrouter",
    )
    with pytest.raises(PrivacyLockViolationError, match="blocked fallback"):
        await local_router.route(role="vision", prompt="Inspect screen")
