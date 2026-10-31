"""System-wide hotkeys through Win32 RegisterHotKey."""

from __future__ import annotations

import contextlib
import ctypes
import logging
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass

from PySide6.QtCore import QAbstractNativeEventFilter, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import QWidget

logger = logging.getLogger("desktop_notes.hotkeys")

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_VK_SPECIAL = {
    int(Qt.Key.Key_Space): 0x20,
    int(Qt.Key.Key_Escape): 0x1B,
    int(Qt.Key.Key_Tab): 0x09,
    int(Qt.Key.Key_Backspace): 0x08,
    int(Qt.Key.Key_Return): 0x0D,
    int(Qt.Key.Key_Enter): 0x0D,
    int(Qt.Key.Key_Insert): 0x2D,
    int(Qt.Key.Key_Delete): 0x2E,
    int(Qt.Key.Key_Home): 0x24,
    int(Qt.Key.Key_End): 0x23,
    int(Qt.Key.Key_PageUp): 0x21,
    int(Qt.Key.Key_PageDown): 0x22,
    int(Qt.Key.Key_Left): 0x25,
    int(Qt.Key.Key_Up): 0x26,
    int(Qt.Key.Key_Right): 0x27,
    int(Qt.Key.Key_Down): 0x28,
    int(Qt.Key.Key_Print): 0x2C,
    int(Qt.Key.Key_Pause): 0x13,
    int(Qt.Key.Key_CapsLock): 0x14,
    int(Qt.Key.Key_NumLock): 0x90,
    int(Qt.Key.Key_ScrollLock): 0x91,
    int(Qt.Key.Key_Comma): 0xBC,
    int(Qt.Key.Key_Period): 0xBE,
    int(Qt.Key.Key_Slash): 0xBF,
    int(Qt.Key.Key_Semicolon): 0xBA,
    int(Qt.Key.Key_Apostrophe): 0xDE,
    int(Qt.Key.Key_BracketLeft): 0xDB,
    int(Qt.Key.Key_BracketRight): 0xDD,
    int(Qt.Key.Key_Backslash): 0xDC,
    int(Qt.Key.Key_Minus): 0xBD,
    int(Qt.Key.Key_Equal): 0xBB,
    int(Qt.Key.Key_QuoteLeft): 0xC0,
}


@dataclass(frozen=True)
class HotkeySpec:
    text: str
    modifiers: int
    virtual_key: int


class HotkeyError(Exception):
    pass


def _key_to_vk(key: int) -> int | None:
    if 0x41 <= key <= 0x5A or 0x30 <= key <= 0x39:
        return key
    if int(Qt.Key.Key_F1) <= key <= int(Qt.Key.Key_F24):
        return 0x70 + (key - int(Qt.Key.Key_F1))
    return _VK_SPECIAL.get(key)


def parse_hotkey(text: str) -> HotkeySpec:
    text = (text or "").strip()
    sequence = QKeySequence(text)
    if sequence.count() != 1:
        raise HotkeyError("Enter a single key combination")
    combination = sequence[0]
    key = int(combination.key())
    virtual_key = _key_to_vk(key)
    if virtual_key is None:
        raise HotkeyError("That key is not supported")
    modifiers = 0
    qt_modifiers = combination.keyboardModifiers()
    if qt_modifiers & Qt.KeyboardModifier.ControlModifier:
        modifiers |= MOD_CONTROL
    if qt_modifiers & Qt.KeyboardModifier.AltModifier:
        modifiers |= MOD_ALT
    if qt_modifiers & Qt.KeyboardModifier.ShiftModifier:
        modifiers |= MOD_SHIFT
    if qt_modifiers & Qt.KeyboardModifier.MetaModifier:
        modifiers |= MOD_WIN
    if modifiers == 0:
        raise HotkeyError("Hotkeys must contain Ctrl, Alt, Shift or Win")
    normalized = sequence.toString(QKeySequence.SequenceFormat.PortableText)
    if not normalized:
        raise HotkeyError("Invalid hotkey")
    return HotkeySpec(normalized, modifiers, virtual_key)


def _is_windows_gui() -> bool:
    return QGuiApplication.platformName().lower() == "windows"


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, manager: HotkeyManager) -> None:
        super().__init__()
        self._manager = manager

    def nativeEventFilter(self, event_type: object, message: object) -> tuple[bool, int]:
        try:
            raw_type = bytes(event_type) if not isinstance(event_type, bytes) else event_type
        except Exception:
            raw_type = b""
        if raw_type not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return False, 0
        try:
            msg = _MSG.from_address(int(message))
        except Exception:
            return False, 0
        if msg.message != WM_HOTKEY:
            return False, 0
        callback = self._manager._callbacks.get(int(msg.wParam))
        if callback is not None:
            QTimer.singleShot(0, callback)
            return True, 0
        return False, 0


class HotkeyManager:
    def __init__(self, app: QGuiApplication) -> None:
        self._app = app
        self._available = _is_windows_gui()
        self._user32: ctypes.WinDLL | None = None
        self._hwnd = 0
        self._window: QWidget | None = None
        self._next_id = 0x4E00
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._registrations: dict[str, tuple[int, HotkeySpec, Callable[[], None]]] = {}
        self._filter: _HotkeyFilter | None = None
        if self._available:
            self._init_win32()

    @property
    def available(self) -> bool:
        return self._available

    def _init_win32(self) -> None:
        try:
            self._user32 = ctypes.WinDLL("user32", use_last_error=True)
            self._user32.RegisterHotKey.argtypes = [
                wintypes.HWND,
                ctypes.c_int,
                wintypes.UINT,
                wintypes.UINT,
            ]
            self._user32.RegisterHotKey.restype = wintypes.BOOL
            self._user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            self._user32.UnregisterHotKey.restype = wintypes.BOOL
            self._window = QWidget()
            self._window.setObjectName("hotkey-host")
            self._hwnd = int(self._window.winId())
            self._filter = _HotkeyFilter(self)
            self._app.installNativeEventFilter(self._filter)
        except Exception:
            logger.exception("Could not initialise Win32 hotkeys")
            self._available = False
            self._user32 = None
            self._hwnd = 0

    def register(self, name: str, sequence: str, callback: Callable[[], None]) -> None:
        if not self._available or self._user32 is None:
            raise HotkeyError("Global hotkeys are only available on Windows")
        spec = parse_hotkey(sequence)
        if name in self._registrations:
            self.unregister(name)
        hotkey_id = self._next_id
        self._next_id += 1
        ok = self._user32.RegisterHotKey(
            wintypes.HWND(self._hwnd),
            hotkey_id,
            spec.modifiers | MOD_NOREPEAT,
            spec.virtual_key,
        )
        if not ok:
            error = ctypes.get_last_error()
            raise HotkeyError(f"RegisterHotKey failed (error {error}) for {spec.text}")
        self._registrations[name] = (hotkey_id, spec, callback)
        self._callbacks[hotkey_id] = callback

    def unregister(self, name: str) -> None:
        registration = self._registrations.pop(name, None)
        if registration is None:
            return
        hotkey_id, _spec, _callback = registration
        self._callbacks.pop(hotkey_id, None)
        if self._available and self._user32 is not None and self._hwnd:
            self._user32.UnregisterHotKey(wintypes.HWND(self._hwnd), hotkey_id)

    def unregister_all(self) -> None:
        for name in list(self._registrations):
            self.unregister(name)

    def current(self) -> dict[str, str]:
        return {name: spec.text for name, (_id, spec, _cb) in self._registrations.items()}

    def rebind(self, specs: dict[str, str], callbacks: dict[str, Callable[[], None]]) -> list[str]:
        if not self._available:
            return []
        normalized: dict[str, HotkeySpec] = {}
        errors: list[str] = []
        for name, sequence in specs.items():
            try:
                normalized[name] = parse_hotkey(sequence)
            except HotkeyError as exc:
                errors.append(f"{name}: {exc}")
        if errors:
            return errors
        seen: set[str] = set()
        for spec in normalized.values():
            if spec.text in seen:
                return ["Hotkeys must be unique."]
            seen.add(spec.text)

        old = dict(self._registrations)
        self.unregister_all()
        try:
            for name, spec in normalized.items():
                callback = callbacks[name]
                hotkey_id = self._next_id
                self._next_id += 1
                ok = self._user32.RegisterHotKey(
                    wintypes.HWND(self._hwnd),
                    hotkey_id,
                    spec.modifiers | MOD_NOREPEAT,
                    spec.virtual_key,
                )
                if not ok:
                    error = ctypes.get_last_error()
                    raise HotkeyError(f"{spec.text} (error {error})")
                self._registrations[name] = (hotkey_id, spec, callback)
                self._callbacks[hotkey_id] = callback
        except HotkeyError as exc:
            self.unregister_all()
            for name, (hotkey_id, spec, callback) in old.items():
                ok = self._user32.RegisterHotKey(
                    wintypes.HWND(self._hwnd),
                    hotkey_id,
                    spec.modifiers | MOD_NOREPEAT,
                    spec.virtual_key,
                )
                if ok:
                    self._registrations[name] = (hotkey_id, spec, callback)
                    self._callbacks[hotkey_id] = callback
            return [str(exc)]
        return []

    def shutdown(self) -> None:
        self.unregister_all()
        if self._filter is not None:
            with contextlib.suppress(Exception):
                self._app.removeNativeEventFilter(self._filter)
            self._filter = None
        self._window = None
