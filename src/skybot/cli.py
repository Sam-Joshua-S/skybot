"""Typer CLI for SkyBot."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

import typer
import uvicorn

from skybot import __version__
from skybot.api import create_app
from skybot.audit import AuditLog
from skybot.config import SkyBotConfig
from skybot.engine import SkyBotEngine
from skybot.models import PROVIDER_PRESETS

app = typer.Typer(
    name="skybot",
    help="SkyBot: Open-source GrokBot + Opensky Hybrid powered by open-weight models.",
    no_args_is_help=True,
)
audit_app = typer.Typer(help="Inspect and verify the SHA-256 hash-chained audit log.")
models_app = typer.Typer(help="Inspect open-weight model presets and privacy routing.")
app.add_typer(audit_app, name="audit")
app.add_typer(models_app, name="models")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(8420, help="Bind port"),
    driver: Literal["virtual", "system"] = typer.Option("virtual", help="Desktop driver"),
    mock: bool = typer.Option(False, "--mock", help="Use deterministic zero-key mock models"),
    privacy_lock: bool = typer.Option(True, help="Enforce strict local-only Privacy Lock"),
    db_path: Path = typer.Option(Path(".skybot/skybot.db"), help="SQLite database path"),
) -> None:
    """Start the SkyBot REST/WebSocket API and Command Center UI."""
    cfg = SkyBotConfig(
        host=host,
        port=port,
        desktop_driver=driver,
        mock_mode=mock,
        privacy_lock=privacy_lock,
        db_path=db_path,
    )
    fastapi_app = create_app(cfg)
    typer.echo(
        f"SkyBot v{__version__} listening on http://{host}:{port} "
        f"(driver={driver}, mock={mock}, privacy_lock={privacy_lock})"
    )
    uvicorn.run(fastapi_app, host=host, port=port, log_level="info")


@audit_app.command("verify")
def audit_verify(
    db_path: Path = typer.Option(Path(".skybot/skybot.db"), help="SQLite database path"),
) -> None:
    """Verify the SHA-256 hash chain integrity of the audit ledger."""
    log = AuditLog(db_path)
    res = log.verify_chain()
    if res.valid:
        typer.echo(f"OK: {res.total_entries} audit entries verified (head={res.head_hash[:16]}...)")
    else:
        typer.echo(f"TAMPER DETECTED at seq {res.broken_seq}: {res.reason}", err=True)
        raise typer.Exit(code=1)


@models_app.command("list")
def models_list() -> None:
    """List open-source model provider presets."""
    for preset in PROVIDER_PRESETS.values():
        scope = "LOCAL (Privacy-Locked)" if preset.is_local else "CLOUD (Opt-In Only)"
        typer.echo(f"- {preset.id:12s} | {scope:22s} | {preset.base_url}")
        typer.echo(f"    vision:    {', '.join(preset.recommended_vision_models)}")
        typer.echo(f"    reasoning: {', '.join(preset.recommended_reasoning_models)}")


@app.command()
def demo(
    db_path: Path = typer.Option(Path(".skybot/demo.db"), help="Demo SQLite path"),
) -> None:
    """Run a quick local mock demonstration of grounding, approval gating, and audit verification."""

    async def _run() -> None:
        engine = SkyBotEngine(SkyBotConfig(db_path=db_path, mock_mode=True, desktop_driver="virtual"))
        turn = await engine.chat("Highlight the Send Message button and send the rollout email")
        typer.echo(f"Reply: {turn.reply}")
        typer.echo(f"Executed safe steps: {len(turn.executed_actions)}")
        typer.echo(f"Paused for approval: {len(turn.pending_approvals)}")
        if turn.pending_approvals:
            apr = turn.pending_approvals[0]
            typer.echo(f"Approving {apr.id} ({apr.effect.value} -> {apr.target})...")
            await engine.resolve_approval(apr.id, approved=True, note="Approved in CLI demo")
        ver = engine.audit.verify_chain()
        typer.echo(f"Audit chain valid={ver.valid}, entries={ver.total_entries}, head={ver.head_hash[:16]}...")

    asyncio.run(_run())


if __name__ == "__main__":
    app()
