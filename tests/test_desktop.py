"""Tests for all 14 bounded desktop actions and PIL VirtualDesktopDriver."""

from __future__ import annotations

import base64

import pytest

from skybot.desktop import (
    ALL_DESKTOP_ACTIONS,
    DesktopAction,
    DesktopActionType,
    VirtualDesktopDriver,
)
from skybot.safety import SideEffect


def test_all_14_desktop_actions_execute() -> None:
    assert len(ALL_DESKTOP_ACTIONS) == 14
    drv = VirtualDesktopDriver(width=1280, height=800, fast_wait=True)

    actions = [
        DesktopAction(action=DesktopActionType.OPEN, effect=SideEffect.RUN, app="Terminal"),
        DesktopAction(action=DesktopActionType.MOVE, effect=SideEffect.MOVE, x=200, y=150),
        DesktopAction(action=DesktopActionType.CLICK, effect=SideEffect.MOVE, x=300, y=220, target="Save"),
        DesktopAction(action=DesktopActionType.DOUBLE_CLICK, effect=SideEffect.MOVE, x=320, y=240),
        DesktopAction(action=DesktopActionType.RIGHT_CLICK, effect=SideEffect.MOVE, x=340, y=260),
        DesktopAction(action=DesktopActionType.SCROLL, effect=SideEffect.MOVE, dx=0, dy=120),
        DesktopAction(action=DesktopActionType.PRESS, effect=SideEffect.MOVE, key="Enter"),
        DesktopAction(action=DesktopActionType.TYPE, effect=SideEffect.MOVE, text="Hello SkyBot"),
        DesktopAction(action=DesktopActionType.LABEL, effect=SideEffect.NOTHING, x=100, y=100, text="Target"),
        DesktopAction(action=DesktopActionType.BOX, effect=SideEffect.NOTHING, x=100, y=120, x2=400, y2=300, text="Box1"),
        DesktopAction(action=DesktopActionType.LINE, effect=SideEffect.NOTHING, x=100, y=120, x2=400, y2=300),
        DesktopAction(action=DesktopActionType.COPY_REGION, effect=SideEffect.NOTHING, x=100, y=100, x2=250, y2=200),
        DesktopAction(action=DesktopActionType.RECORD, effect=SideEffect.NOTHING, duration=1.5),
        DesktopAction(action=DesktopActionType.WAIT, effect=SideEffect.NOTHING, duration=0.1),
    ]
    assert {a.action for a in actions} == set(ALL_DESKTOP_ACTIONS)

    for act in actions:
        res = drv.execute(act)
        assert res.ok is True
        assert res.action == act.action
        if act.action == DesktopActionType.COPY_REGION:
            raw = base64.b64decode(res.data["png_base64"])
            assert raw.startswith(b"\x89PNG")

    state = drv.get_state()
    assert state.active_app == "Terminal"
    assert len(state.overlays) == 3
    assert len(state.recordings) == 1
    png = drv.capture_png()
    assert png.startswith(b"\x89PNG")
    assert len(png) > 5000


@pytest.mark.parametrize(
    "bad_action",
    [
        DesktopAction(action=DesktopActionType.CLICK, effect=SideEffect.MOVE, x=2000, y=100),
        DesktopAction(action=DesktopActionType.MOVE, effect=SideEffect.MOVE, x=-5, y=100),
        DesktopAction(action=DesktopActionType.TYPE, effect=SideEffect.MOVE, text="a" * 2001),
        DesktopAction(action=DesktopActionType.WAIT, effect=SideEffect.NOTHING, duration=99.0),
        DesktopAction(action=DesktopActionType.SCROLL, effect=SideEffect.MOVE, dy=5000),
        DesktopAction(action=DesktopActionType.BOX, effect=SideEffect.NOTHING, x=400, y=400, x2=200, y2=500),
        DesktopAction(action=DesktopActionType.RECORD, effect=SideEffect.NOTHING, duration=120.0),
        DesktopAction(action=DesktopActionType.LABEL, effect=SideEffect.NOTHING, x=10, y=10, text="x" * 121),
    ],
)
def test_action_bounds_rejected(bad_action: DesktopAction) -> None:
    drv = VirtualDesktopDriver(width=1280, height=800)
    with pytest.raises(ValueError):
        drv.execute(bad_action)
