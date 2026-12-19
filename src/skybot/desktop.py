"""Vision-grounded desktop control with 14 bounded actions and PIL-rendered VirtualDesktopDriver."""

from __future__ import annotations

import base64
import io
import platform
import shutil
import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

from skybot.safety import SideEffect


class DesktopActionType(StrEnum):
    """The 14 bounded Opensky desktop actions."""

    OPEN = "open"
    MOVE = "move"
    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    SCROLL = "scroll"
    PRESS = "press"
    TYPE = "type"
    LABEL = "label"
    BOX = "box"
    LINE = "line"
    COPY_REGION = "copy_region"
    RECORD = "record"
    WAIT = "wait"


ALL_DESKTOP_ACTIONS: tuple[DesktopActionType, ...] = tuple(DesktopActionType)

MAX_TYPE_LENGTH = 2000
MAX_LABEL_LENGTH = 120
MAX_WAIT_SECONDS = 30.0
MAX_SCROLL_DELTA = 2000
MAX_RECORD_SECONDS = 60.0


class DesktopAction(BaseModel):
    """A single bounded desktop action carrying a mandatory SideEffect classification."""

    action: DesktopActionType
    effect: SideEffect
    target: str = ""
    x: int | None = None
    y: int | None = None
    x2: int | None = None
    y2: int | None = None
    text: str | None = None
    key: str | None = None
    dx: int = 0
    dy: int = 0
    color: str = "#22d3ee"
    duration: float = 0.25
    app: str | None = None


class DesktopActionResult(BaseModel):
    ok: bool
    action: DesktopActionType
    effect: SideEffect
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class DesktopOverlay(BaseModel):
    kind: str  # "box" | "label" | "line"
    x: int
    y: int
    x2: int | None = None
    y2: int | None = None
    text: str = ""
    color: str = "#22d3ee"


class DesktopState(BaseModel):
    driver: str
    width: int
    height: int
    cursor_x: int
    cursor_y: int
    active_app: str
    open_apps: list[str]
    typed_buffer: str
    scroll_offset: int
    overlays: list[DesktopOverlay]
    last_action: str | None = None
    recordings: list[dict[str, Any]] = Field(default_factory=list)


def validate_action_bounds(action: DesktopAction, *, width: int, height: int) -> None:
    """Enforce coordinate, text-length, scroll, wait, and region bounds."""

    def _check_xy(px: int | None, py: int | None, name: str = "point") -> None:
        if px is None or py is None:
            raise ValueError(f"Action '{action.action.value}' requires {name} coordinates (x, y).")
        if not (0 <= px <= width) or not (0 <= py <= height):
            raise ValueError(
                f"Coordinates ({px}, {py}) out of desktop bounds ({width}x{height})."
            )

    act = action.action
    if act == DesktopActionType.OPEN:
        if not (action.app or action.target):
            raise ValueError("Action 'open' requires 'app' or 'target'.")
    elif act in {
        DesktopActionType.MOVE,
        DesktopActionType.CLICK,
        DesktopActionType.DOUBLE_CLICK,
        DesktopActionType.RIGHT_CLICK,
    }:
        _check_xy(action.x, action.y)
    elif act == DesktopActionType.SCROLL:
        if action.x is not None or action.y is not None:
            _check_xy(action.x, action.y)
        if abs(action.dx) > MAX_SCROLL_DELTA or abs(action.dy) > MAX_SCROLL_DELTA:
            raise ValueError(f"Scroll delta exceeds bound ±{MAX_SCROLL_DELTA}.")
    elif act == DesktopActionType.PRESS:
        if not action.key or len(action.key) > 64:
            raise ValueError("Action 'press' requires a non-empty 'key' (<= 64 chars).")
    elif act == DesktopActionType.TYPE:
        if action.text is None or len(action.text) == 0:
            raise ValueError("Action 'type' requires non-empty 'text'.")
        if len(action.text) > MAX_TYPE_LENGTH:
            raise ValueError(f"Typed text exceeds max length {MAX_TYPE_LENGTH}.")
    elif act == DesktopActionType.LABEL:
        _check_xy(action.x, action.y)
        if not action.text or len(action.text) > MAX_LABEL_LENGTH:
            raise ValueError(f"Action 'label' requires 'text' (1..{MAX_LABEL_LENGTH} chars).")
    elif act in {DesktopActionType.BOX, DesktopActionType.COPY_REGION}:
        _check_xy(action.x, action.y, "top-left")
        _check_xy(action.x2, action.y2, "bottom-right")
        assert action.x is not None and action.x2 is not None
        assert action.y is not None and action.y2 is not None
        if action.x >= action.x2 or action.y >= action.y2:
            raise ValueError("Region requires x < x2 and y < y2.")
    elif act == DesktopActionType.LINE:
        _check_xy(action.x, action.y, "start")
        _check_xy(action.x2, action.y2, "end")
    elif act == DesktopActionType.RECORD:
        if not (0.1 <= action.duration <= MAX_RECORD_SECONDS):
            raise ValueError(f"Record duration must be between 0.1 and {MAX_RECORD_SECONDS}s.")
    elif act == DesktopActionType.WAIT:
        if not (0.0 <= action.duration <= MAX_WAIT_SECONDS):
            raise ValueError(f"Wait duration must be between 0 and {MAX_WAIT_SECONDS}s.")


class DesktopDriver(ABC):
    """Pluggable interface for real OS drivers and headless VirtualDesktopDriver."""

    width: int
    height: int

    @abstractmethod
    def execute(self, action: DesktopAction) -> DesktopActionResult:
        """Execute a validated desktop action."""

    @abstractmethod
    def capture_png(self) -> bytes:
        """Capture current desktop frame as PNG bytes."""

    def capture_base64(self) -> str:
        return base64.b64encode(self.capture_png()).decode("ascii")

    @abstractmethod
    def get_state(self) -> DesktopState:
        """Return structured current desktop state."""

    @abstractmethod
    def clear_overlays(self) -> None:
        """Remove visual annotations."""


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


class VirtualDesktopDriver(DesktopDriver):
    """Headless PIL-rendered desktop environment for Linux/CI/demos with real overlays."""

    def __init__(self, *, width: int = 1280, height: int = 800, fast_wait: bool = True) -> None:
        self.width = width
        self.height = height
        self.fast_wait = fast_wait
        self.cursor_x = width // 2
        self.cursor_y = height // 2
        self.active_app = "Mail & Ops Workspace"
        self.open_apps: list[str] = ["Mail & Ops Workspace", "Terminal", "Docs"]
        self.typed_buffer = "Draft: Q4 Open-Weight Inference Rollout — all 3 Ollama nodes healthy."
        self.scroll_offset = 0
        self.overlays: list[DesktopOverlay] = []
        self.last_action: str | None = None
        self.recordings: list[dict[str, Any]] = []
        self.event_log: list[str] = [
            "19:40  Ollama local endpoint verified (127.0.0.1:11434)",
            "19:41  Vision grounder: qwen3-vl:8b ready",
            "19:42  Workspace opened: Mail & Ops Workspace",
        ]

    def clear_overlays(self) -> None:
        self.overlays.clear()

    def get_state(self) -> DesktopState:
        return DesktopState(
            driver="virtual",
            width=self.width,
            height=self.height,
            cursor_x=self.cursor_x,
            cursor_y=self.cursor_y,
            active_app=self.active_app,
            open_apps=list(self.open_apps),
            typed_buffer=self.typed_buffer,
            scroll_offset=self.scroll_offset,
            overlays=list(self.overlays),
            last_action=self.last_action,
            recordings=list(self.recordings),
        )

    def execute(self, action: DesktopAction) -> DesktopActionResult:
        validate_action_bounds(action, width=self.width, height=self.height)
        act = action.action
        data: dict[str, Any] = {}

        if act == DesktopActionType.OPEN:
            app_name = action.app or action.target
            self.active_app = app_name
            if app_name not in self.open_apps:
                self.open_apps.append(app_name)
            summary = f"Opened application '{app_name}'"
            data = {"active_app": app_name}

        elif act == DesktopActionType.MOVE:
            assert action.x is not None and action.y is not None
            self.cursor_x, self.cursor_y = action.x, action.y
            summary = f"Moved cursor to ({self.cursor_x}, {self.cursor_y})"
            data = {"x": self.cursor_x, "y": self.cursor_y}

        elif act == DesktopActionType.CLICK:
            assert action.x is not None and action.y is not None
            self.cursor_x, self.cursor_y = action.x, action.y
            summary = f"Clicked at ({self.cursor_x}, {self.cursor_y})"
            if action.target:
                summary += f" [{action.target}]"
            data = {"x": self.cursor_x, "y": self.cursor_y, "target": action.target}

        elif act == DesktopActionType.DOUBLE_CLICK:
            assert action.x is not None and action.y is not None
            self.cursor_x, self.cursor_y = action.x, action.y
            summary = f"Double-clicked at ({self.cursor_x}, {self.cursor_y})"
            data = {"x": self.cursor_x, "y": self.cursor_y}

        elif act == DesktopActionType.RIGHT_CLICK:
            assert action.x is not None and action.y is not None
            self.cursor_x, self.cursor_y = action.x, action.y
            summary = f"Right-clicked at ({self.cursor_x}, {self.cursor_y})"
            data = {"x": self.cursor_x, "y": self.cursor_y}

        elif act == DesktopActionType.SCROLL:
            if action.x is not None and action.y is not None:
                self.cursor_x, self.cursor_y = action.x, action.y
            self.scroll_offset = max(0, self.scroll_offset + action.dy)
            summary = f"Scrolled (dx={action.dx}, dy={action.dy}) -> offset {self.scroll_offset}"
            data = {"dx": action.dx, "dy": action.dy, "scroll_offset": self.scroll_offset}

        elif act == DesktopActionType.PRESS:
            assert action.key is not None
            summary = f"Pressed key '{action.key}'"
            if action.key.lower() in {"enter", "return"}:
                self.typed_buffer += "\n"
            data = {"key": action.key}

        elif act == DesktopActionType.TYPE:
            assert action.text is not None
            self.typed_buffer = action.text
            summary = f"Typed {len(action.text)} characters"
            data = {"length": len(action.text), "preview": action.text[:80]}

        elif act == DesktopActionType.LABEL:
            assert action.x is not None and action.y is not None and action.text is not None
            self.overlays.append(
                DesktopOverlay(
                    kind="label",
                    x=action.x,
                    y=action.y,
                    text=action.text,
                    color=action.color,
                )
            )
            summary = f"Placed label '{action.text}' at ({action.x}, {action.y})"
            data = {"overlay_count": len(self.overlays)}

        elif act == DesktopActionType.BOX:
            assert (
                action.x is not None
                and action.y is not None
                and action.x2 is not None
                and action.y2 is not None
            )
            self.overlays.append(
                DesktopOverlay(
                    kind="box",
                    x=action.x,
                    y=action.y,
                    x2=action.x2,
                    y2=action.y2,
                    text=action.text or action.target,
                    color=action.color,
                )
            )
            summary = (
                f"Drew bounding box ({action.x},{action.y})->({action.x2},{action.y2})"
            )
            data = {"overlay_count": len(self.overlays)}

        elif act == DesktopActionType.LINE:
            assert (
                action.x is not None
                and action.y is not None
                and action.x2 is not None
                and action.y2 is not None
            )
            self.overlays.append(
                DesktopOverlay(
                    kind="line",
                    x=action.x,
                    y=action.y,
                    x2=action.x2,
                    y2=action.y2,
                    text=action.text or "",
                    color=action.color,
                )
            )
            summary = f"Drew line ({action.x},{action.y})->({action.x2},{action.y2})"
            data = {"overlay_count": len(self.overlays)}

        elif act == DesktopActionType.COPY_REGION:
            assert (
                action.x is not None
                and action.y is not None
                and action.x2 is not None
                and action.y2 is not None
            )
            full_img = self._render_image()
            cropped = full_img.crop((action.x, action.y, action.x2, action.y2))
            buf = io.BytesIO()
            cropped.save(buf, format="PNG")
            encoded = base64.b64encode(buf.getvalue()).decode("ascii")
            summary = f"Copied region ({action.x},{action.y})->({action.x2},{action.y2})"
            data = {
                "width": action.x2 - action.x,
                "height": action.y2 - action.y,
                "png_base64": encoded,
            }

        elif act == DesktopActionType.RECORD:
            rec = {
                "started_at": datetime.now(UTC).isoformat(),
                "duration_s": action.duration,
                "frames": max(2, int(action.duration * 4)),
                "resolution": f"{self.width}x{self.height}",
            }
            self.recordings.append(rec)
            summary = f"Recorded {rec['frames']} frames ({action.duration:.1f}s)"
            data = rec

        elif act == DesktopActionType.WAIT:
            if not self.fast_wait and action.duration > 0:
                time.sleep(min(action.duration, 2.0))
            summary = f"Waited {action.duration:.2f}s"
            data = {"duration": action.duration}

        else:
            raise ValueError(f"Unsupported desktop action: {act}")

        self.last_action = summary
        self.event_log.append(f"{datetime.now(UTC).strftime('%H:%M:%S')}  {summary}")
        self.event_log = self.event_log[-10:]
        return DesktopActionResult(ok=True, action=act, effect=action.effect, summary=summary, data=data)

    def _render_image(self) -> Image.Image:
        img = Image.new("RGB", (self.width, self.height), "#0b1120")
        draw = ImageDraw.Draw(img)
        font_sm = _load_font(13)
        font_md = _load_font(16)
        font_lg = _load_font(22)

        # Subtle background grid
        for gx in range(0, self.width, 40):
            draw.line([(gx, 44), (gx, self.height)], fill="#111a2e", width=1)
        for gy in range(44, self.height, 40):
            draw.line([(0, gy), (self.width, gy)], fill="#111a2e", width=1)

        # Top OS bar
        draw.rectangle([0, 0, self.width, 44], fill="#0f172a")
        draw.line([(0, 44), (self.width, 44)], fill="#1e293b", width=1)
        draw.ellipse([16, 14, 30, 28], fill="#10b981")
        draw.text((40, 12), f"SkyBot Virtual Desktop  •  {self.active_app}", fill="#e2e8f0", font=font_md)
        draw.text((self.width - 260, 14), f"1280x800  |  scroll:{self.scroll_offset}", fill="#94a3b8", font=font_sm)

        # Left dock / app switcher
        draw.rectangle([16, 64, 210, self.height - 24], fill="#111827", outline="#1e293b", width=2)
        draw.text((32, 80), "OPEN APPS", fill="#64748b", font=font_sm)
        for idx, app_name in enumerate(self.open_apps[:6]):
            y0 = 110 + idx * 46
            is_active = app_name == self.active_app
            fill = "#1e293b" if is_active else "#0f172a"
            outline = "#22d3ee" if is_active else "#1e293b"
            draw.rounded_rectangle([28, y0, 198, y0 + 36], radius=8, fill=fill, outline=outline, width=1)
            draw.text((40, y0 + 10), app_name[:18], fill="#f8fafc" if is_active else "#94a3b8", font=font_sm)

        # Main application window
        wx1, wy1, wx2, wy2 = 232, 64, self.width - 24, self.height - 24
        draw.rounded_rectangle([wx1, wy1, wx2, wy2], radius=12, fill="#0f172a", outline="#334155", width=2)
        draw.rounded_rectangle([wx1, wy1, wx2, wy1 + 42], radius=12, fill="#1e293b")
        draw.ellipse([wx1 + 16, wy1 + 14, wx1 + 28, wy1 + 26], fill="#ef4444")
        draw.ellipse([wx1 + 36, wy1 + 14, wx1 + 48, wy1 + 26], fill="#f59e0b")
        draw.ellipse([wx1 + 56, wy1 + 14, wx1 + 68, wy1 + 26], fill="#10b981")
        draw.text((wx1 + 88, wy1 + 12), f"{self.active_app} — Active Window", fill="#f1f5f9", font=font_md)

        # Recipient / Address bar
        draw.rounded_rectangle([wx1 + 24, wy1 + 64, wx2 - 24, wy1 + 108], radius=8, fill="#0b1120", outline="#334155", width=1)
        draw.text((wx1 + 40, wy1 + 78), "To: ops-team@acme.internal   |   Subject: Q4 Open-Weight Inference Rollout", fill="#cbd5e1", font=font_sm)

        # Editor / Compose pane
        draw.rounded_rectangle([wx1 + 24, wy1 + 126, wx2 - 24, wy1 + 340], radius=10, fill="#0b1120", outline="#1e293b", width=1)
        draw.text((wx1 + 40, wy1 + 142), "Workspace Buffer", fill="#38bdf8", font=font_md)
        lines = self.typed_buffer.splitlines() or [""]
        for i, line in enumerate(lines[:6]):
            draw.text((wx1 + 40, wy1 + 178 + i * 24), line[:92], fill="#e2e8f0", font=font_sm)

        # Action bar with interactive target buttons (groundable by vision model)
        draw.rounded_rectangle([wx1 + 24, wy1 + 360, wx1 + 184, wy1 + 408], radius=8, fill="#1e293b", outline="#475569", width=1)
        draw.text((wx1 + 58, wy1 + 375), "Save Draft", fill="#e2e8f0", font=font_md)

        bx1, by1, bx2, by2 = wx2 - 220, wy1 + 360, wx2 - 24, wy1 + 408
        draw.rounded_rectangle([bx1, by1, bx2, by2], radius=8, fill="#0ea5e9", outline="#38bdf8", width=2)
        draw.text((bx1 + 34, by1 + 14), "Send Message", fill="#082f49", font=font_md)

        # Bottom live telemetry console inside desktop
        draw.rounded_rectangle([wx1 + 24, wy1 + 432, wx2 - 24, wy2 - 20], radius=10, fill="#060a14", outline="#1e293b", width=1)
        draw.text((wx1 + 40, wy1 + 446), "Desktop Event Stream", fill="#10b981", font=font_sm)
        for idx, ev in enumerate(self.event_log[-6:]):
            draw.text((wx1 + 40, wy1 + 474 + idx * 24), ev[:95], fill="#94a3b8", font=font_sm)

        # Draw visual overlays (box, label, line)
        for ov in self.overlays:
            if ov.kind == "box" and ov.x2 is not None and ov.y2 is not None:
                draw.rectangle([ov.x, ov.y, ov.x2, ov.y2], outline=ov.color, width=3)
                if ov.text:
                    tag_w = max(90, len(ov.text) * 8 + 20)
                    tag_y = max(46, ov.y - 26)
                    draw.rectangle([ov.x, tag_y, ov.x + tag_w, tag_y + 24], fill=ov.color)
                    draw.text((ov.x + 8, tag_y + 4), ov.text, fill="#04111d", font=font_sm)
            elif ov.kind == "label":
                tag_w = max(80, len(ov.text) * 8 + 22)
                draw.rounded_rectangle(
                    [ov.x, ov.y, ov.x + tag_w, ov.y + 28],
                    radius=6,
                    fill=ov.color,
                    outline="#f8fafc",
                    width=1,
                )
                draw.text((ov.x + 10, ov.y + 6), ov.text, fill="#04111d", font=font_sm)
            elif ov.kind == "line" and ov.x2 is not None and ov.y2 is not None:
                draw.line([(ov.x, ov.y), (ov.x2, ov.y2)], fill=ov.color, width=3)
                draw.ellipse([ov.x2 - 5, ov.y2 - 5, ov.x2 + 5, ov.y2 + 5], fill=ov.color)

        # Cursor crosshair
        cx, cy = self.cursor_x, self.cursor_y
        draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], outline="#f43f5e", width=2)
        draw.line([(cx - 16, cy), (cx + 16, cy)], fill="#f43f5e", width=2)
        draw.line([(cx, cy - 16), (cx, cy + 16)], fill="#f43f5e", width=2)

        # Watermark badge
        draw.text((32, self.height - 54), "OPENSKY 14-ACTION", fill="#334155", font=font_lg)
        return img

    def capture_png(self) -> bytes:
        img = self._render_image()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


class SystemDesktopDriver(DesktopDriver):
    """OS-native driver interface for X11/Wayland/macOS/Windows desktops."""

    def __init__(self, *, width: int = 1280, height: int = 800) -> None:
        self.width = width
        self.height = height
        self.system = platform.system()
        self.backend = self._detect_backend()

    def _detect_backend(self) -> str:
        if self.system == "Linux":
            if shutil.which("ydotool"):
                return "wayland-ydotool"
            if shutil.which("xdotool"):
                return "x11-xdotool"
            return "linux-unavailable"
        if self.system == "Darwin":
            return "macos-quartz"
        if self.system == "Windows":
            return "windows-win32"
        return "unsupported"

    def execute(self, action: DesktopAction) -> DesktopActionResult:
        validate_action_bounds(action, width=self.width, height=self.height)
        raise RuntimeError(
            f"SystemDesktopDriver ({self.backend}) requires an active GUI session and OS input "
            "permissions. Use --driver virtual for headless Linux/CI or install xdotool/ydotool."
        )

    def capture_png(self) -> bytes:
        raise RuntimeError(
            f"SystemDesktopDriver ({self.backend}) cannot capture frames without an active display."
        )

    def get_state(self) -> DesktopState:
        return DesktopState(
            driver=f"system:{self.backend}",
            width=self.width,
            height=self.height,
            cursor_x=0,
            cursor_y=0,
            active_app="system",
            open_apps=[],
            typed_buffer="",
            scroll_offset=0,
            overlays=[],
        )

    def clear_overlays(self) -> None:
        return None
