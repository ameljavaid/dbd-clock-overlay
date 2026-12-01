"""Layout-safe global hotkeys using Windows virtual-key codes.

pynput's own hotkey parser compares characters, and Shift+= arrives as "+", so
combos like Shift+= never match. We track virtual-key codes instead, which also
lets players rebind any combo from the menu.

Listening is read-only: keys still reach the game exactly as typed.
"""
from __future__ import annotations

import threading
from typing import Callable

SHIFT, CTRL, ALT, WIN = 0x10, 0x11, 0x12, 0x5B
_MOD_ALIASES = {0xA0: SHIFT, 0xA1: SHIFT, 0x10: SHIFT, 0xA2: CTRL, 0xA3: CTRL, 0x11: CTRL,
                0xA4: ALT, 0xA5: ALT, 0x12: ALT, 0x5B: WIN, 0x5C: WIN}
MODIFIERS = {SHIFT, CTRL, ALT, WIN}

NAMES: dict[str, int] = {"shift": SHIFT, "ctrl": CTRL, "alt": ALT, "win": WIN,
                         "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "space": 0x20, "backspace": 0x08,
                         "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
                         "pageup": 0x21, "pagedown": 0x22,
                         "=": 0xBB, "-": 0xBD, ",": 0xBC, ".": 0xBE, "/": 0xBF, ";": 0xBA,
                         "'": 0xDE, "[": 0xDB, "]": 0xDD, "\\": 0xDC, "`": 0xC0, "#": 0xDE}
NAMES.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
NAMES.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
NAMES.update({str(d): 0x30 + d for d in range(10)})
NAMES.update({f"f{i}": 0x6F + i for i in range(1, 25)})
NAMES.update({f"num{d}": 0x60 + d for d in range(10)})

_DISPLAY = {SHIFT: "Shift", CTRL: "Ctrl", ALT: "Alt", WIN: "Win"}
for _n, _v in NAMES.items():
    if _v not in _DISPLAY:
        _DISPLAY[_v] = _n.upper() if len(_n) == 1 else _n.capitalize() if not _n.startswith("f") else _n.upper()
_DISPLAY[0xDE] = "'"


def normalise_vk(vk: int) -> int:
    return _MOD_ALIASES.get(vk, vk)


def parse(names: list[str]) -> frozenset[int]:
    return frozenset(normalise_vk(NAMES[n.lower() if n.lower() in NAMES else n]) for n in names)


def to_names(combo: frozenset[int]) -> list[str]:
    rev = {}
    for n, v in NAMES.items():
        rev.setdefault(v, n)
    order = sorted(combo, key=lambda v: (v not in MODIFIERS, v))
    return [rev.get(v, hex(v)) for v in order]


def label(combo: frozenset[int]) -> str:
    order = sorted(combo, key=lambda v: (v not in MODIFIERS, v))
    return " + ".join(_DISPLAY.get(v, hex(v)) for v in order)


def is_safe(combo: frozenset[int]) -> bool:
    """A combo needs a modifier plus one other key, so it isn't hit by accident mid-game."""
    return any(v in MODIFIERS for v in combo) and any(v not in MODIFIERS for v in combo)


class HotkeyEngine:
    """Feed it key down/up events (virtual-key codes); it fires bound callbacks."""

    def __init__(self) -> None:
        self.bindings: dict[str, tuple[frozenset[int], Callable[[], None]]] = {}
        self.held: set[int] = set()
        self.fired: set[str] = set()
        self.on_tab: Callable[[], None] | None = None
        self._capture: Callable[[frozenset[int]], None] | None = None
        self._capture_keys: set[int] = set()
        self.lock = threading.Lock()

    def bind(self, name: str, combo: frozenset[int], fn: Callable[[], None]) -> None:
        self.bindings[name] = (combo, fn)

    def capture_next(self, cb: Callable[[frozenset[int]], None]) -> None:
        """Record the next combo the player presses (finished when a non-modifier key is pressed)."""
        with self.lock:
            self._capture, self._capture_keys = cb, set()

    def down(self, vk: int | None) -> None:
        if vk is None:
            return
        vk = normalise_vk(vk)
        with self.lock:
            self.held.add(vk)
            if self._capture is not None:
                self._capture_keys.add(vk)
                if vk not in MODIFIERS:
                    cb, combo = self._capture, frozenset(self._capture_keys)
                    self._capture = None
                    cb(combo)
                return
            if vk == 0x09 and not (self.held & MODIFIERS) and self.on_tab:
                self.on_tab()
            for name, (combo, fn) in self.bindings.items():
                if name not in self.fired and combo == frozenset(self.held):
                    self.fired.add(name)
                    fn()

    def up(self, vk: int | None) -> None:
        if vk is None:
            return
        vk = normalise_vk(vk)
        with self.lock:
            self.held.discard(vk)
            self.fired = {n for n in self.fired if self.bindings[n][0] <= frozenset(self.held)}

    def start_listener(self):
        """Attach to a pynput keyboard listener (Windows gives every key a vk)."""
        from pynput import keyboard

        def vk_of(key):
            v = getattr(key, "vk", None)
            if v is None and hasattr(key, "value"):
                v = getattr(key.value, "vk", None)
            return v

        lst = keyboard.Listener(on_press=lambda k: self.down(vk_of(k)),
                                on_release=lambda k: self.up(vk_of(k)))
        lst.daemon = True
        lst.start()
        return lst
