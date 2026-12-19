# SkyBot

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Cloudflare%20Workers-F38020?logo=cloudflare&logoColor=white)](https://sam-ai-suite.samjoshua.workers.dev)

> 🚀 **Live Demo:** Try the interactive browser demo (ModelPulse + SkyBot) at **[sam-ai-suite.samjoshua.workers.dev](https://sam-ai-suite.samjoshua.workers.dev)** — no install required.

**Open-source GrokBot × Opensky Hybrid powered by open-weight models.**

SkyBot combines **Opensky's** vision-grounded desktop control, mandatory side-effect gating, Emergency STOP, and strict Privacy Lock with **GrokBot's** autonomous multi-surface brain (CLI, FastAPI REST/WebSocket API, Web Command Center, MCP tool client, scheduled routines, durable memory, background task workers, and a tamper-evident SHA-256 hash-chained audit ledger).

---

## Architecture

```text
┌──────────────────────────────────────────────────────────────────────────┐
│                        SkyBot Web Command Center                         │
│   Live Desktop Viewport • Autonomous Chat • Approval Cards • Audit UI    │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ REST + WebSocket
┌───────────────────────────────▼──────────────────────────────────────────┐
│                         SkyBotEngine (FastAPI)                           │
│  ┌─────────────────────────┐    ┌─────────────────────────────────────┐  │
│  │  Dual-Model Router      │    │  Mandatory Side-Effect Policy Gate  │  │
│  │  • Vision: qwen3-vl:8b  │    │  {nothing, move, run, send, agree,  │  │
│  │  • Reason: qwen3:32b    │    │   delete, pay} + Emergency STOP     │  │
│  │  • Strict Privacy Lock  │    │  + Human Approval Queue             │  │
│  └────────────┬────────────┘    └──────────────────┬──────────────────┘  │
│               │                                    │                     │
│  ┌────────────▼────────────┐    ┌──────────────────▼──────────────────┐  │
│  │  Foreground Desktop     │    │  Background Autonomous Brain        │  │
│  │  14 Bounded Actions     │    │  • MCP Tool Client (JSON-RPC 2.0)   │  │
│  │  VirtualDesktopDriver   │    │  • Routines (cron / @every)         │  │
│  │  SystemDesktopDriver    │    │  • Durable Memory Store (SQLite)    │  │
│  └─────────────────────────┘    │  • Async Background Task Workers    │  │
│                                 └──────────────────┬──────────────────┘  │
│                                                    │                     │
│                    ┌───────────────────────────────▼──────────────────┐  │
│                    │  Tamper-Evident SHA-256 Hash-Chained Audit Log   │  │
│                    └──────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## Key Capabilities

### 1. Opensky 14 Bounded Desktop Actions
Every action validates coordinate, text-length, scroll, region, and duration bounds before execution:

`open` · `move` · `click` · `double_click` · `right_click` · `scroll` · `press` · `type` · `label` · `box` · `line` · `copy_region` · `record` · `wait`

- Includes a working PIL-rendered **`VirtualDesktopDriver`** for headless Linux, CI, and instant local demos with real visual `box`/`label`/`line` overlays.
- Includes a pluggable **`DesktopDriver`** interface (`SystemDesktopDriver`) for native X11/Wayland/macOS/Windows backends.

### 2. Mandatory Side-Effect Gating & Emergency STOP
Every step must declare `effect ∈ {nothing, move, run, send, agree, delete, pay}`:
- **`send`, `agree`, `delete`, `pay`** (plus policy-flagged `run` commands such as `rm -rf`) automatically pause and emit a **Human Approval Card** showing the exact target and payload.
- Clicking **Allow** executes the exact paused step; **Deny** blocks it cleanly.
- **Emergency STOP** immediately halts running loops, cancels active background workers, and cancels pending approvals.

### 3. Open-Source Models First + Strict Privacy Lock
- **Local Privacy-Locked Presets:** Ollama (`qwen3-vl:8b`, `qwen2.5vl:7b`, `qwen3:32b`, `deepseek-r1:14b`, `llama4:scout`), vLLM (`Qwen/Qwen3-VL-32B-Instruct`, `deepseek-ai/DeepSeek-V3`, `meta-llama/Llama-4-Maverick`), LM Studio, and SGLang.
- **Zero Silent Cloud Fallback:** While `privacy_lock=true` (default), SkyBot blocks any remote host and refuses to silently fall back from a local model to cloud endpoints.
- **Data Destination Transparency:** Every model turn records which host received `text` vs. `text + screen_image`.
- **Opt-In Open-Weights Cloud:** OpenRouter, Together AI, and Fireworks AI can be enabled explicitly when `privacy_lock=false` and `allow_cloud_open_weights=true`.

### 4. Autonomous Brain & Tamper-Evident Audit Log
- **MCP Tool Client:** JSON-RPC 2.0 `tools/list` and `tools/call` over HTTP or stdio, plus built-in policy-checked tools.
- **Routines:** Persistent `@every 15m`, `@hourly`, `@daily`, and 5-field cron schedules with run history.
- **Durable Memory:** SQLite-backed facts, preferences, and workstreams with search and forget.
- **SHA-256 Hash-Chained Audit Log:** Every desktop action, MCP call, approval decision, emergency stop, and model call is hash-chained and verifiable via `skybot audit verify` or the Web UI.

---

## Quickstart

### Instant Local Demo (Zero API Keys)
```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Build the Web Command Center
cd web && npm install && npm run build && cd ..

# Start SkyBot in deterministic mock mode + VirtualDesktopDriver
skybot serve --mock --driver virtual --port 8420
# Open http://127.0.0.1:8420
```

### Run with Local Ollama (Privacy-Locked)
```bash
ollama pull qwen3-vl:8b
ollama pull qwen3:32b

SKYBOT_PRIVACY_LOCK=true \
SKYBOT_VISION_PROVIDER=ollama \
SKYBOT_VISION_MODEL=qwen3-vl:8b \
SKYBOT_REASONING_PROVIDER=ollama \
SKYBOT_REASONING_MODEL=qwen3:32b \
skybot serve --driver virtual --port 8420
```

### Run with Self-Hosted vLLM
```bash
SKYBOT_PRIVACY_LOCK=true \
SKYBOT_VISION_PROVIDER=vllm \
SKYBOT_VISION_MODEL=Qwen/Qwen3-VL-32B-Instruct \
SKYBOT_REASONING_PROVIDER=vllm \
SKYBOT_REASONING_MODEL=deepseek-ai/DeepSeek-V3 \
skybot serve --port 8420
```

### Run with Docker Compose
```bash
docker compose up --build
# Or include the local Ollama container:
docker compose --profile local-gpu up --build
```

### CLI Utilities
```bash
skybot demo                 # Run a local grounding + approval + audit demo
skybot models list          # List open-weight model presets
skybot audit verify         # Verify SHA-256 hash chain integrity
```

---

## License

MIT © 2026 Sam Joshua S
