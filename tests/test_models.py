"""Tests for open-weight model presets, dual-model routing, and deterministic mock."""

from __future__ import annotations

import pytest

from skybot.models import PROVIDER_PRESETS, DualModelRouter, PrivacyLockViolationError


def test_open_source_presets_present() -> None:
    for local_id in ("ollama", "vllm", "lmstudio", "sglang", "mock"):
        assert local_id in PROVIDER_PRESETS
        assert PROVIDER_PRESETS[local_id].is_local is True
    for cloud_id in ("openrouter", "together", "fireworks"):
        assert cloud_id in PROVIDER_PRESETS
        assert PROVIDER_PRESETS[cloud_id].is_local is False


@pytest.mark.asyncio
async def test_dual_model_routing_and_exposure() -> None:
    router = DualModelRouter(
        vision_provider="ollama",
        vision_model="qwen3-vl:8b",
        reasoning_provider="vllm",
        reasoning_model="deepseek-ai/DeepSeek-V3",
        privacy_lock=True,
        mock_mode=True,
    )
    v_resp = await router.route(role="vision", prompt="Highlight the send button", image_base64="AAAA")
    assert v_resp.exposure.role == "vision"
    assert v_resp.exposure.is_local is True
    assert "screen_image" in v_resp.exposure.data_sent
    assert len(v_resp.proposed_actions) >= 1

    r_resp = await router.route(role="reasoning", prompt="Check system health")
    assert r_resp.exposure.role == "reasoning"
    assert r_resp.exposure.data_sent == ["text"]
    assert r_resp.tool_calls == [{"tool": "system.health", "arguments": {}}]


def test_update_config_enforces_privacy_lock() -> None:
    router = DualModelRouter(privacy_lock=True, allow_cloud_open_weights=False)
    with pytest.raises(PrivacyLockViolationError):
        router.update_config(reasoning_provider="together")

    # Explicit opt-in works
    summary = router.update_config(
        privacy_lock=False,
        allow_cloud_open_weights=True,
        reasoning_provider="together",
        reasoning_model="deepseek-ai/DeepSeek-V3",
    )
    assert summary["reasoning"].provider == "together"
    assert summary["reasoning"].is_local is False
