"""Global shortcuts that pick a profile: key and mouse-button combinations.

A shortcut is a list of tokens, e.g. ["CTRL", "ALT", "1"] or
["MOUSE_BACK", "MOUSE_RIGHT"]. It fires when exactly those keys/buttons are
held, at the moment the last one goes down. The left mouse button is ignored,
so it can never be part of a shortcut nor break one.

Input is only listened to, never swallowed: every key and button keeps doing
what it normally does. On Windows the listener uses Raw Input with
RIDEV_INPUTSINK - the system hands the program a copy of each event and does
not wait for it, so unlike a low-level hook it cannot add latency to the mouse
in games. On Linux it uses pynput (X11) when that is installed.
"""

from __future__ import annotations

import logging
import sys
import threading
import time

from i18n import _

log = logging.getLogger("switcher")

MODIFIERS = ("CTRL", "SHIFT", "ALT", "WIN")
MOUSE = ("MOUSE_RIGHT", "MOUSE_MIDDLE", "MOUSE_BACK", "MOUSE_FORWARD")
SPECIAL = ("SPACE", "TAB", "ENTER", "ESC", "BACKSPACE", "INSERT", "DELETE", "HOME", "END",
           "PAGEUP", "PAGEDOWN", "UP", "DOWN", "LEFT", "RIGHT", "PAUSE", "SCROLLLOCK",
           "NUM+", "NUM-", "NUM*", "NUM/", "NUM.")
KEYS = (tuple(chr(c) for c in range(ord("A"), ord("Z") + 1))
        + tuple(str(d) for d in range(10))
        + tuple(f"F{n}" for n in range(1, 25))
        + tuple(f"NUM{d}" for d in range(10))
        + SPECIAL)
TOKENS = set(MODIFIERS) | set(MOUSE) | set(KEYS)
_ORDER = {t: i for i, t in enumerate(MODIFIERS + KEYS + MOUSE)}

_LABELS = {"CTRL": "Ctrl", "SHIFT": "Shift", "ALT": "Alt", "WIN": "Win", "SPACE": "Espaco",
           "ESC": "Esc", "ENTER": "Enter", "TAB": "Tab", "BACKSPACE": "Backspace",
           "PAGEUP": "PgUp", "PAGEDOWN": "PgDn", "UP": "↑", "DOWN": "↓", "LEFT": "←", "RIGHT": "→"}
_MOUSE_LABELS = {"MOUSE_RIGHT": "Botao direito", "MOUSE_MIDDLE": "Botao do meio",
                 "MOUSE_BACK": "Lateral de tras", "MOUSE_FORWARD": "Lateral da frente"}


def normalize(combo) -> list[str]:
    """Validated shortcut in canonical order; raises ValueError naming the problem."""
    if not isinstance(combo, (list, tuple)):
        raise ValueError(_("atalho invalido"))
    tokens = []
    for t in combo:
        t = str(t).upper()
        if t not in TOKENS:
            raise ValueError(_("tecla desconhecida no atalho: {key}", key=t))
        if t not in tokens:
            tokens.append(t)
    if not any(t not in MODIFIERS for t in tokens):
        raise ValueError(_("o atalho precisa de uma tecla ou botao alem de Ctrl/Shift/Alt/Win"))
    if len(tokens) == 1 and tokens[0] in MOUSE:
        raise ValueError(_("um botao do mouse sozinho dispararia a cada clique: combine com outra "
                           "tecla ou botao"))
    return sorted(tokens, key=_ORDER.__getitem__)


def combo_text(combo) -> str:
    if not combo:
        return "—"
    return " + ".join(_(_MOUSE_LABELS[t]) if t in _MOUSE_LABELS else _(_LABELS.get(t, t))
                      for t in combo)


def uses_mouse(combos) -> bool:
    return any(t in MOUSE for c in combos for t in c)


# -- Windows virtual-key codes -> tokens ---------------------------------------

_VK = {0x10: "SHIFT", 0xA0: "SHIFT", 0xA1: "SHIFT", 0x11: "CTRL", 0xA2: "CTRL", 0xA3: "CTRL",
       0x12: "ALT", 0xA4: "ALT", 0xA5: "ALT", 0x5B: "WIN", 0x5C: "WIN",
       0x20: "SPACE", 0x09: "TAB", 0x0D: "ENTER", 0x1B: "ESC", 0x08: "BACKSPACE",
       0x2D: "INSERT", 0x2E: "DELETE", 0x24: "HOME", 0x23: "END", 0x21: "PAGEUP",
       0x22: "PAGEDOWN", 0x26: "UP", 0x28: "DOWN", 0x25: "LEFT", 0x27: "RIGHT",
       0x13: "PAUSE", 0x91: "SCROLLLOCK", 0x6B: "NUM+", 0x6D: "NUM-", 0x6A: "NUM*",
       0x6F: "NUM/", 0x6E: "NUM."}
_VK.update({0x41 + i: chr(ord("A") + i) for i in range(26)})
_VK.update({0x30 + d: str(d) for d in range(10)})
_VK.update({0x60 + d: f"NUM{d}" for d in range(10)})
_VK.update({0x70 + n: f"F{n + 1}" for n in range(24)})


def vk_token(vk: int) -> str:
    """Token for a Windows virtual-key code; unknown keys get a VK<n> token
    so that holding them still keeps a shortcut from matching."""
    return _VK.get(vk, f"VK{vk}")


# -- Tk keysyms (settings window on Linux) -> tokens ----------------------------

_SHIFTED_DIGITS = {"exclam": "1", "at": "2", "numbersign": "3", "dollar": "4", "percent": "5",
                   "asciicircum": "6", "ampersand": "7", "asterisk": "8", "parenleft": "9",
                   "parenright": "0"}
_KEYSYMS = {"Control_L": "CTRL", "Control_R": "CTRL", "Shift_L": "SHIFT", "Shift_R": "SHIFT",
            "Alt_L": "ALT", "Alt_R": "ALT", "Meta_L": "ALT", "Meta_R": "ALT", "Super_L": "WIN",
            "Super_R": "WIN", "Win_L": "WIN", "Win_R": "WIN", "space": "SPACE", "Tab": "TAB",
            "Return": "ENTER", "Escape": "ESC", "BackSpace": "BACKSPACE", "Insert": "INSERT",
            "Delete": "DELETE", "Home": "HOME", "End": "END", "Prior": "PAGEUP",
            "Next": "PAGEDOWN", "Up": "UP", "Down": "DOWN", "Left": "LEFT", "Right": "RIGHT",
            "Pause": "PAUSE", "Scroll_Lock": "SCROLLLOCK", "KP_Add": "NUM+",
            "KP_Subtract": "NUM-", "KP_Multiply": "NUM*", "KP_Divide": "NUM/",
            "KP_Decimal": "NUM."}


def keysym_token(keysym: str) -> str:
    if len(keysym) == 1 and keysym.isascii() and keysym.isalnum():
        return keysym.upper()
    if keysym in _SHIFTED_DIGITS:
        return _SHIFTED_DIGITS[keysym]
    if keysym.startswith("KP_") and keysym[3:].isdigit():
        return "NUM" + keysym[3:]
    if keysym.startswith("F") and keysym[1:].isdigit():
        return keysym
    return _KEYSYMS.get(keysym, "KEY_" + keysym)


# -- matching -------------------------------------------------------------------

class Matcher:
    """Tracks what is held and fires the shortcut that matches exactly."""

    STALE_S = 2.0       # held keys auto-repeat; one silent this long was released unseen

    def __init__(self) -> None:
        self.bindings: dict[frozenset, object] = {}
        self.down: dict[str, float] = {}
        self.lock = threading.Lock()

    def set_bindings(self, bindings: dict[frozenset, object]) -> None:
        with self.lock:
            self.bindings = dict(bindings)
            self.down.clear()

    def press(self, token: str) -> None:
        now = time.monotonic()
        with self.lock:
            repeat = token in self.down
            self.down[token] = now
            if repeat:
                return
            # A key-up can be lost (Win+L, a secure desktop): drop keys that
            # stopped auto-repeating. Mouse buttons do not repeat; theirs
            # sort themselves out on the next click of that button.
            for t, at in list(self.down.items()):
                if t not in MOUSE and t != token and now - at > self.STALE_S:
                    del self.down[t]
            action = self.bindings.get(frozenset(self.down))
        if action is not None:
            threading.Thread(target=action, name="hotkey", daemon=True).start()

    def release(self, token: str) -> None:
        with self.lock:
            self.down.pop(token, None)


# -- listeners ------------------------------------------------------------------

class Listener:
    """Owns the platform listener; set() replaces the shortcuts at any time."""

    def __init__(self) -> None:
        self.matcher = Matcher()
        self._backend = None
        self._mouse = None

    def set(self, bindings: dict[tuple, object]) -> None:
        bindings = {frozenset(c): fn for c, fn in bindings.items() if c}
        self.matcher.set_bindings(bindings)
        want_mouse = uses_mouse(bindings)
        if not bindings:
            self.stop()
            return
        if self._backend is not None and self._mouse == want_mouse:
            return
        self.stop()
        self._mouse = want_mouse
        try:
            if sys.platform == "win32":
                self._backend = _WinRawInput(self.matcher, want_mouse)
            else:
                self._backend = _Pynput(self.matcher, want_mouse)
            log.info("shortcuts on (%d)%s", len(bindings), ", with mouse buttons" if want_mouse else "")
        except Exception as exc:
            self._backend = None
            log.warning("shortcuts unavailable: %s", exc)

    def stop(self) -> None:
        if self._backend is not None:
            try:
                self._backend.stop()
            except Exception:
                pass
            self._backend = None


class _WinRawInput:
    def __init__(self, matcher: Matcher, mouse: bool) -> None:
        self.matcher = matcher
        self.mouse = mouse
        self.thread_id = None
        self.error = None
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(ready,), name="hotkeys", daemon=True)
        self.thread.start()
        ready.wait(5)
        if self.error:
            raise OSError(self.error)

    def _run(self, ready: threading.Event) -> None:
        import ctypes
        from ctypes import wintypes as w

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32")

        class RAWINPUTDEVICE(ctypes.Structure):
            _fields_ = [("usUsagePage", w.USHORT), ("usUsage", w.USHORT),
                        ("dwFlags", w.DWORD), ("hwndTarget", w.HWND)]

        class RAWINPUTHEADER(ctypes.Structure):
            _fields_ = [("dwType", w.DWORD), ("dwSize", w.DWORD),
                        ("hDevice", w.HANDLE), ("wParam", w.WPARAM)]

        class RAWKEYBOARD(ctypes.Structure):
            _fields_ = [("MakeCode", w.USHORT), ("Flags", w.USHORT), ("Reserved", w.USHORT),
                        ("VKey", w.USHORT), ("Message", w.UINT), ("ExtraInformation", w.ULONG)]

        # RAWMOUSE is read as bytes: usFlags, 2 bytes of padding, then the
        # usButtonFlags of a 4-byte-aligned union.
        class _DATA(ctypes.Union):
            _fields_ = [("keyboard", RAWKEYBOARD), ("mouse_raw", ctypes.c_ubyte * 24)]

        class RAWINPUT(ctypes.Structure):
            _fields_ = [("header", RAWINPUTHEADER), ("data", _DATA)]

        user32.CreateWindowExW.restype = w.HWND
        user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND,
                                           w.HMENU, w.HINSTANCE, w.LPVOID]
        user32.GetRawInputData.argtypes = [w.HANDLE, w.UINT, w.LPVOID, ctypes.POINTER(w.UINT), w.UINT]
        user32.GetRawInputData.restype = w.UINT
        user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), w.UINT, w.UINT]

        self.thread_id = kernel32.GetCurrentThreadId()
        hwnd = user32.CreateWindowExW(0, "STATIC", "shark-hotkeys", 0, 0, 0, 0, 0,
                                      None, None, None, None)
        if not hwnd:
            self.error = f"CreateWindowEx failed: {ctypes.get_last_error()}"
            ready.set()
            return
        RIDEV_INPUTSINK = 0x00000100
        devices = [RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, hwnd)]
        if self.mouse:
            devices.append(RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd))
        arr = (RAWINPUTDEVICE * len(devices))(*devices)
        if not user32.RegisterRawInputDevices(arr, len(devices), ctypes.sizeof(RAWINPUTDEVICE)):
            self.error = f"RegisterRawInputDevices failed: {ctypes.get_last_error()}"
            user32.DestroyWindow(hwnd)
            ready.set()
            return
        ready.set()

        WM_INPUT, RID_INPUT = 0x00FF, 0x10000003
        RIM_TYPEMOUSE, RIM_TYPEKEYBOARD = 0, 1
        RI_KEY_BREAK = 0x01
        # RAWMOUSE.usButtonFlags: down / up bit per button we care about
        buttons = ((0x0004, 0x0008, "MOUSE_RIGHT"), (0x0010, 0x0020, "MOUSE_MIDDLE"),
                   (0x0040, 0x0080, "MOUSE_BACK"), (0x0100, 0x0200, "MOUSE_FORWARD"))
        hdr_size = ctypes.sizeof(RAWINPUTHEADER)
        buf = RAWINPUT()
        size = w.UINT()
        msg = w.MSG()
        press, release = self.matcher.press, self.matcher.release
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_INPUT:
                size.value = ctypes.sizeof(buf)
                got = user32.GetRawInputData(msg.lParam, RID_INPUT, ctypes.byref(buf),
                                             ctypes.byref(size), hdr_size)
                if got not in (0, 0xFFFFFFFF):
                    kind = buf.header.dwType
                    if kind == RIM_TYPEKEYBOARD:
                        kb = buf.data.keyboard
                        if kb.VKey and kb.VKey != 0xFF:
                            token = vk_token(kb.VKey)
                            (release if kb.Flags & RI_KEY_BREAK else press)(token)
                    elif kind == RIM_TYPEMOUSE:
                        # usFlags (2 bytes) + 2 bytes padding, then usButtonFlags
                        raw = buf.data.mouse_raw
                        flags = raw[4] | (raw[5] << 8)
                        if flags:
                            for down, up, token in buttons:
                                if flags & down:
                                    press(token)
                                if flags & up:
                                    release(token)
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.DestroyWindow(hwnd)

    def stop(self) -> None:
        import ctypes
        if self.thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)   # WM_QUIT
        self.thread.join(2)


class _Pynput:
    def __init__(self, matcher: Matcher, mouse: bool) -> None:
        from pynput import keyboard, mouse as pmouse   # optional dependency
        K = keyboard.Key
        named = {K.ctrl: "CTRL", K.ctrl_l: "CTRL", K.ctrl_r: "CTRL", K.shift: "SHIFT",
                 K.shift_l: "SHIFT", K.shift_r: "SHIFT", K.alt: "ALT", K.alt_l: "ALT",
                 K.alt_r: "ALT", K.alt_gr: "ALT", K.cmd: "WIN", K.cmd_l: "WIN", K.cmd_r: "WIN",
                 K.space: "SPACE", K.tab: "TAB", K.enter: "ENTER", K.esc: "ESC",
                 K.backspace: "BACKSPACE", K.insert: "INSERT", K.delete: "DELETE",
                 K.home: "HOME", K.end: "END", K.page_up: "PAGEUP", K.page_down: "PAGEDOWN",
                 K.up: "UP", K.down: "DOWN", K.left: "LEFT", K.right: "RIGHT"}
        for n in range(1, 21):
            if hasattr(K, f"f{n}"):
                named[getattr(K, f"f{n}")] = f"F{n}"

        def token(key):
            if key in named:
                return named[key]
            vk = getattr(key, "vk", None)
            if vk is not None and 0xFFB0 <= vk <= 0xFFB9:          # X11 keypad digits
                return f"NUM{vk - 0xFFB0}"
            ch = getattr(key, "char", None)
            if ch:
                return keysym_token(ch) if len(ch) == 1 else "KEY_" + ch
            return f"KEY_{vk}"

        self.kb = keyboard.Listener(on_press=lambda k: matcher.press(token(k)),
                                    on_release=lambda k: matcher.release(token(k)))
        self.kb.start()
        self.ms = None
        if mouse:
            B = pmouse.Button
            mb = {B.right: "MOUSE_RIGHT", B.middle: "MOUSE_MIDDLE"}
            for name, tok in (("x1", "MOUSE_BACK"), ("x2", "MOUSE_FORWARD"),
                              ("button8", "MOUSE_BACK"), ("button9", "MOUSE_FORWARD")):
                if hasattr(B, name):
                    mb[getattr(B, name)] = tok

            def click(_x, _y, button, pressed):
                t = mb.get(button)
                if t:
                    (matcher.press if pressed else matcher.release)(t)

            self.ms = pmouse.Listener(on_click=click)
            self.ms.start()

    def stop(self) -> None:
        self.kb.stop()
        if self.ms:
            self.ms.stop()
