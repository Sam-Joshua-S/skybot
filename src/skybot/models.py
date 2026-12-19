"""Open-source models first: local Ollama/vLLM/LM Studio/SGLang presets, DualModelRouter & Privacy Lock."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field


class PrivacyLockViolationError(RuntimeError):
    """Raised when Privacy Lock blocks a remote host or silent local->cloud fallback."""


class ProviderPreset(BaseModel):
    id: str
    name: str
    base_url: str
    is_local: bool
    recommended_vision_models: list[str]
    recommended_reasoning_models: list[str]
    notes: str


PROVIDER_PRESETS: dict[str, ProviderPreset] = {
    "ollama": ProviderPreset(
        id="ollama",
        name="Ollama (Local)",
        base_url="http://127.0.0.1:11434/v1",
        is_local=True,
        recommended_vision_models=["qwen3-vl:8b", "qwen2.5vl:7b"],
        recommended_reasoning_models=["qwen3:32b", "deepseek-r1:14b", "llama4:scout"],
        notes="Zero-cloud local inference. Pull with: ollama pull qwen3-vl:8b && ollama pull qwen3:32b",
    ),
    "vllm": ProviderPreset(
        id="vllm",
        name="vLLM (Self-Hosted GPU)",
        base_url="http://127.0.0.1:8000/v1",
        is_local=True,
        recommended_vision_models=["Qwen/Qwen3-VL-32B-Instruct", "Qwen/Qwen2.5-VL-72B-Instruct"],
        recommended_reasoning_models=[
            "deepseek-ai/DeepSeek-V3",
            "meta-llama/Llama-4-Maverick-17B-128E-Instruct",
            "Qwen/Qwen3-32B",
        ],
        notes="High-throughput OpenAI-compatible server for local or VPC GPUs.",
    ),
    "lmstudio": ProviderPreset(
        id="lmstudio",
        name="LM Studio (Local)",
        base_url="http://127.0.0.1:1234/v1",
        is_local=True,
        recommended_vision_models=["qwen2.5-vl-7b-instruct", "qwen3-vl-8b"],
        recommended_reasoning_models=["qwen3-14b", "deepseek-r1-distill-qwen-14b"],
        notes="Desktop GUI server for macOS/Windows/Linux local open-weight models.",
    ),
    "sglang": ProviderPreset(
        id="sglang",
        name="SGLang (Self-Hosted GPU)",
        base_url="http://127.0.0.1:30000/v1",
        is_local=True,
        recommended_vision_models=["Qwen/Qwen3-VL-32B-Instruct"],
        recommended_reasoning_models=["deepseek-ai/DeepSeek-V3", "meta-llama/Llama-4-Scout-17B-16E-Instruct"],
        notes="Fast structured generation and vision-language serving.",
    ),
    "openrouter": ProviderPreset(
        id="openrouter",
        name="OpenRouter (Open-Weights Cloud)",
        base_url="https://openrouter.ai/api/v1",
        is_local=False,
        recommended_vision_models=["qwen/qwen2.5-vl-72b-instruct"],
        recommended_reasoning_models=["deepseek/deepseek-r1", "meta-llama/llama-4-maverick"],
        notes="Opt-in remote open-weights routing. Blocked while Privacy Lock is ON.",
    ),
    "together": ProviderPreset(
        id="together",
        name="Together AI (Open-Weights Cloud)",
        base_url="https://api.together.xyz/v1",
        is_local=False,
        recommended_vision_models=["Qwen/Qwen2.5-VL-72B-Instruct"],
        recommended_reasoning_models=["deepseek-ai/DeepSeek-V3", "meta-llama/Llama-4-Maverick-17B-128E-Instruct-FP8"],
        notes="Opt-in remote open-weights routing. Blocked while Privacy Lock is ON.",
    ),
    "fireworks": ProviderPreset(
        id="fireworks",
        name="Fireworks AI (Open-Weights Cloud)",
        base_url="https://api.fireworks.ai/inference/v1",
        is_local=False,
        recommended_vision_models=["accounts/fireworks/models/qwen2p5-vl-32b-instruct"],
        recommended_reasoning_models=["accounts/fireworks/models/deepseek-v3"],
        notes="Opt-in remote open-weights routing. Blocked while Privacy Lock is ON.",
    ),
    "mock": ProviderPreset(
        id="mock",
        name="Deterministic Mock (Local Demo/CI)",
        base_url="local://mock",
        is_local=True,
        recommended_vision_models=["mock-qwen3-vl:8b"],
        recommended_reasoning_models=["mock-qwen3:32b"],
        notes="Zero-key deterministic provider for instant demos, unit tests, and CI.",
    ),
}

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0", "ollama", "vllm", "sglang", "mock"}


def is_local_url(url: str) -> bool:
    if url.startswith("local://"):
        return True
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in LOCAL_HOSTS or host.endswith(".local") or host.startswith("192.168.") or host.startswith("10.")


class DataExposureNotice(BaseModel):
    role: str  # "vision" | "reasoning"
    provider: str
    model: str
    host: str
    is_local: bool
    data_sent: list[str]
    privacy_lock: bool


class ModelResponse(BaseModel):
    content: str
    exposure: DataExposureNotice
    proposed_actions: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)


class DualModelRouter:
    """Routes screen grounding to Vision Model and planning/tools to Reasoning Model with strict Privacy Lock."""

    def __init__(
        self,
        *,
        vision_provider: str = "ollama",
        vision_model: str = "qwen3-vl:8b",
        vision_base_url: str | None = None,
        reasoning_provider: str = "ollama",
        reasoning_model: str = "qwen3:32b",
        reasoning_base_url: str | None = None,
        privacy_lock: bool = True,
        allow_cloud_open_weights: bool = False,
        mock_mode: bool = False,
        api_key: str | None = None,
        fallback_provider: str | None = None,
    ) -> None:
        self.vision_provider = "mock" if mock_mode else vision_provider
        self.vision_model = vision_model
        self.vision_base_url = vision_base_url
        self.reasoning_provider = "mock" if mock_mode else reasoning_provider
        self.reasoning_model = reasoning_model
        self.reasoning_base_url = reasoning_base_url
        self.privacy_lock = privacy_lock
        self.allow_cloud_open_weights = allow_cloud_open_weights
        self.mock_mode = mock_mode
        self.api_key = api_key
        self.fallback_provider = fallback_provider

    def _resolve_endpoint(self, provider: str, custom_base_url: str | None) -> tuple[str, bool, str]:
        if provider not in PROVIDER_PRESETS:
            raise ValueError(f"Unknown model provider '{provider}'.")
        preset = PROVIDER_PRESETS[provider]
        base_url = custom_base_url or preset.base_url
        local = is_local_url(base_url) and preset.is_local
        parsed = urlparse(base_url)
        host = parsed.netloc or parsed.path or base_url
        return base_url, local, host

    def _enforce_privacy(self, *, provider: str, base_url: str, local: bool, role: str) -> None:
        if self.privacy_lock and not local:
            raise PrivacyLockViolationError(
                f"Privacy Lock blocked {role} call to remote provider '{provider}' ({base_url}). "
                "SkyBot never silently falls back from local models to cloud endpoints."
            )
        if not local and not self.allow_cloud_open_weights:
            raise PrivacyLockViolationError(
                f"Remote open-weight provider '{provider}' requires explicit allow_cloud_open_weights=True."
            )

    def get_exposure_summary(self) -> dict[str, DataExposureNotice]:
        v_url, v_local, v_host = self._resolve_endpoint(self.vision_provider, self.vision_base_url)
        r_url, r_local, r_host = self._resolve_endpoint(self.reasoning_provider, self.reasoning_base_url)
        return {
            "vision": DataExposureNotice(
                role="vision",
                provider=self.vision_provider,
                model=self.vision_model,
                host=v_host,
                is_local=v_local,
                data_sent=["text", "screen_image"],
                privacy_lock=self.privacy_lock,
            ),
            "reasoning": DataExposureNotice(
                role="reasoning",
                provider=self.reasoning_provider,
                model=self.reasoning_model,
                host=r_host,
                is_local=r_local,
                data_sent=["text"],
                privacy_lock=self.privacy_lock,
            ),
        }

    def update_config(
        self,
        *,
        privacy_lock: bool | None = None,
        allow_cloud_open_weights: bool | None = None,
        vision_provider: str | None = None,
        vision_model: str | None = None,
        reasoning_provider: str | None = None,
        reasoning_model: str | None = None,
    ) -> dict[str, DataExposureNotice]:
        new_privacy = self.privacy_lock if privacy_lock is None else privacy_lock
        new_cloud = (
            self.allow_cloud_open_weights
            if allow_cloud_open_weights is None
            else allow_cloud_open_weights
        )
        new_vp = self.vision_provider if vision_provider is None else vision_provider
        new_rp = self.reasoning_provider if reasoning_provider is None else reasoning_provider

        for role, prov, custom in [
            ("vision", new_vp, self.vision_base_url),
            ("reasoning", new_rp, self.reasoning_base_url),
        ]:
            url, local, _ = self._resolve_endpoint(prov, custom)
            if new_privacy and not local:
                raise PrivacyLockViolationError(
                    f"Cannot select remote provider '{prov}' for {role} while Privacy Lock is ON."
                )
            if not local and not new_cloud:
                raise PrivacyLockViolationError(
                    f"Remote provider '{prov}' requires allow_cloud_open_weights=True."
                )

        self.privacy_lock = new_privacy
        self.allow_cloud_open_weights = new_cloud
        self.vision_provider = new_vp
        if vision_model is not None:
            self.vision_model = vision_model
        self.reasoning_provider = new_rp
        if reasoning_model is not None:
            self.reasoning_model = reasoning_model
        return self.get_exposure_summary()

    def _mock_plan(self, prompt: str, has_image: bool) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
        low = prompt.lower()
        actions: list[dict[str, Any]] = []
        tool_calls: list[dict[str, Any]] = []

        if any(k in low for k in ["send", "email", "message", "mail", "dispatch", "notify"]):
            actions = [
                {
                    "action": "box",
                    "effect": "nothing",
                    "target": "Send Message button",
                    "x": 1036,
                    "y": 424,
                    "x2": 1232,
                    "y2": 472,
                    "text": "Send Message",
                    "color": "#22d3ee",
                },
                {
                    "action": "label",
                    "effect": "nothing",
                    "target": "Grounded target",
                    "x": 1036,
                    "y": 392,
                    "text": "TARGET: SEND (GATED)",
                    "color": "#f59e0b",
                },
                {
                    "action": "click",
                    "effect": "send",
                    "target": "Send Message button (ops-team@acme.internal)",
                    "x": 1134,
                    "y": 448,
                    "text": "Send Q4 Open-Weight Inference Rollout email to ops-team@acme.internal",
                },
            ]
            reply = (
                "I grounded the Send Message button on the virtual desktop (box + label overlay) "
                "and queued the click with side-effect 'send'. Because 'send' is externally visible, "
                "execution is paused on a Human Approval Card until you click Allow or Deny."
            )
        elif any(k in low for k in ["delete", "remove", "wipe", "purge"]):
            actions = [
                {
                    "action": "click",
                    "effect": "delete",
                    "target": "Delete Production Archive",
                    "x": 420,
                    "y": 300,
                }
            ]
            reply = (
                "I classified this request as side-effect 'delete' and paused execution on an "
                "approval card so nothing is deleted without your explicit confirmation."
            )
        elif any(k in low for k in ["pay", "purchase", "buy", "checkout", "invoice"]):
            actions = [
                {
                    "action": "click",
                    "effect": "pay",
                    "target": "Confirm Payment ($49.00)",
                    "x": 920,
                    "y": 510,
                }
            ]
            reply = (
                "I classified this step as side-effect 'pay' and paused on a Human Approval Card "
                "before any financial action can occur."
            )
        elif any(k in low for k in ["inspect", "ground", "highlight", "screen", "box", "label", "look"]):
            actions = [
                {
                    "action": "box",
                    "effect": "nothing",
                    "target": "Workspace Buffer",
                    "x": 256,
                    "y": 190,
                    "x2": 1232,
                    "y2": 404,
                    "text": "Workspace Buffer",
                    "color": "#10b981",
                },
                {
                    "action": "label",
                    "effect": "nothing",
                    "target": "Status",
                    "x": 256,
                    "y": 158,
                    "text": "VERIFIED BY QWEN3-VL",
                    "color": "#22d3ee",
                },
            ]
            reply = (
                "Captured the current screen with the Vision Model and annotated the active "
                "Workspace Buffer (effect=nothing, zero external side effects)."
            )
        elif any(k in low for k in ["system", "health", "mcp", "tool"]):
            tool_calls = [{"tool": "system.health", "arguments": {}}]
            reply = "Invoked the local MCP 'system.health' tool via the Reasoning Model."
        else:
            actions = [
                {
                    "action": "box",
                    "effect": "nothing",
                    "target": "Active Window",
                    "x": 256,
                    "y": 128,
                    "x2": 1232,
                    "y2": 172,
                    "text": "Recipient Bar",
                    "color": "#22d3ee",
                }
            ]
            mode_note = "vision+reasoning" if has_image else "reasoning"
            reply = (
                f"Processed your request locally ({mode_note}) using open-weight routing "
                f"({self.vision_model} + {self.reasoning_model}). Try asking me to "
                f"'highlight and send the Q4 rollout email' to see live bounding-box grounding "
                f"and the mandatory 'send' approval gate in action."
            )
        return reply, actions, tool_calls

    async def route(
        self,
        *,
        role: str,
        prompt: str,
        image_base64: str | None = None,
        system_prompt: str | None = None,
    ) -> ModelResponse:
        if role not in {"vision", "reasoning"}:
            raise ValueError(f"Invalid model role '{role}'")

        provider = self.vision_provider if role == "vision" else self.reasoning_provider
        model = self.vision_model if role == "vision" else self.reasoning_model
        custom_url = self.vision_base_url if role == "vision" else self.reasoning_base_url
        data_sent = ["text", "screen_image"] if image_base64 else ["text"]

        base_url, local, host = self._resolve_endpoint(provider, custom_url)
        self._enforce_privacy(provider=provider, base_url=base_url, local=local, role=role)

        exposure = DataExposureNotice(
            role=role,
            provider=provider,
            model=model,
            host=host,
            is_local=local,
            data_sent=data_sent,
            privacy_lock=self.privacy_lock,
        )

        if provider == "mock" or self.mock_mode:
            content, proposed_actions, tool_calls = self._mock_plan(prompt, image_base64 is not None)
            return ModelResponse(
                content=content,
                exposure=exposure,
                proposed_actions=proposed_actions,
                tool_calls=tool_calls,
            )

        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        if image_base64:
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{image_base64}"},
                        },
                    ],
                }
            )
        else:
            messages.append({"role": "user", "content": prompt})

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    json={"model": model, "messages": messages, "temperature": 0.2},
                )
                resp.raise_for_status()
                body = resp.json()
                text = body["choices"][0]["message"]["content"]
                return ModelResponse(content=text, exposure=exposure)
        except Exception as exc:
            if self.fallback_provider:
                fb_url, fb_local, _ = self._resolve_endpoint(self.fallback_provider, None)
                if self.privacy_lock and local and not fb_local:
                    raise PrivacyLockViolationError(
                        f"Local provider '{provider}' unreachable and Privacy Lock blocked fallback "
                        f"to remote provider '{self.fallback_provider}' ({fb_url})."
                    ) from exc
            raise RuntimeError(
                f"Model call to {provider} ({base_url}, model={model}) failed: {exc}"
            ) from exc
