from __future__ import annotations

import sys

import pytest

from desktop_notes.platform_win.autostart import startup_command
from desktop_notes.platform_win.hotkeys import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    HotkeyError,
    HotkeyManager,
    parse_hotkey,
)

pytestmark = pytest.mark.usefixtures("qapp")


def test_parse_default_hotkeys():
    spec = parse_hotkey("Ctrl+Alt+D")
    assert spec.text == "Ctrl+Alt+D"
    assert spec.modifiers & MOD_CONTROL
    assert spec.modifiers & MOD_ALT
    assert spec.virtual_key == ord("D")


def test_parse_win_and_shift():
    spec = parse_hotkey("Meta+Shift+F5")
    assert spec.modifiers & MOD_WIN
    assert spec.modifiers & MOD_SHIFT
    assert spec.virtual_key == 0x74


def test_reject_hotkey_without_modifier():
    with pytest.raises(HotkeyError):
        parse_hotkey("D")
    with pytest.raises(HotkeyError):
        parse_hotkey("")


def test_reject_invalid_sequence():
    with pytest.raises(HotkeyError):
        parse_hotkey("Ctrl+Alt+NotAKey")
    with pytest.raises(HotkeyError):
        parse_hotkey("Ctrl+Alt+D, Ctrl+Alt+F")


def test_manager_unavailable_offscreen(qapp):
    manager = HotkeyManager(qapp)
    assert manager.available is False
    assert manager.rebind({"annotate": "Ctrl+Alt+D"}, {}) == []
    with pytest.raises(HotkeyError):
        manager.register("annotate", "Ctrl+Alt+D", lambda: None)
    manager.shutdown()


def test_autostart_command_quotes_paths():
    command = startup_command()
    assert command.startswith('"')
    if not getattr(sys, "frozen", False):
        assert "main.py" in command
        assert "--silent" in command
