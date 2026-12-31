"""Daniels Macro Recorder - general macros.

A macro = a start (hotkey: press / toggle / hold / press-hold-release) + a list of steps:
keys, mouse, waits, typed text, repeat, if colour, wait until colour, run another macro, stop.
Colour checks: single pixel, area colour %, colour anywhere in an area (its position can feed a
click), or an existing trigger / globe link. Everything is sent with SendInput hardware scan codes
(the same way the flask presses are sent), mouse with SendInput mouse events.

Pure logic (steps, conditions, the run manager, recording -> steps) has no Windows dependency so
it is tested offline; Windows-only pieces (WinOutput, HotkeyRouter, InputHook) are thin.
"""

from __future__ import annotations

import copy
import itertools
import random
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

import daniels_assignment as core

# ---------------------------------------------------------------- vocabulary
START_TYPES = {"press": "Press = run once", "toggle": "Toggle on / off", "hold": "Repeat while held",
               "sequence": "Press / while held / release",
               "when": "When a check becomes true (automatic)", "none": "No hotkey (run by other macros)"}
NO_KEY_STARTS = ("none", "when")              # start types without a hotkey
REPRESS = {"restart": "Restart it", "ignore": "Ignore the press", "stop": "Stop it", "queue": "Run once more after"}
MOUSE_BUTTONS = {"left": "Left", "right": "Right", "middle": "Middle", "x1": "Mouse 4 (back)", "x2": "Mouse 5 (forward)"}
START_MOUSE = ("middle", "x1", "x2")          # mouse buttons usable as a macro hotkey
POS_MODES = {"window": "Game window", "screen": "Whole screen", "relative": "From where the mouse is now",
             "found": "Where a colour / picture was found", "cursor": "Where the mouse is (don't move)"}
COND_KINDS = {"pixel": "Single pixel", "area": "Area colour %", "find": "Colour anywhere in area",
              "image": "Picture anywhere in area", "trigger": "Existing trigger / globe"}
FOUND_KINDS = ("find", "image")               # checks that remember where they found it (for 'click where found')
PIC_SCALES = (0.9, 0.95, 1.0, 1.05, 1.1)      # 'slightly bigger / smaller' sizes tried
STEP_KINDS = {"key": "Key", "click": "Mouse button", "move": "Move mouse", "scroll": "Scroll", "wait": "Wait",
              "text": "Type text", "repeat": "Repeat", "if": "If colour / picture", "wait_until": "Wait until colour / picture",
              "run": "Run another macro", "stop": "Stop this macro"}
STEP_GROUP = {"key": "key", "text": "key", "click": "mouse", "move": "mouse", "scroll": "mouse", "wait": "wait",
              "repeat": "loop", "if": "cond", "wait_until": "cond", "run": "start", "stop": "start"}
MAX_DEPTH = 12                                # macros running macros: stop runaway nesting

_ids = itertools.count(int(time.time() * 1000))     # ms since 1970: never repeats an id from an earlier run


def new_id() -> int:
    return next(_ids)


def new_macro(macros: List[dict], name: str = "") -> dict:
    n = len(macros) + 1
    taken = {m["name"] for m in macros}
    while not name and f"Macro {n}" in taken:
        n += 1
    return {"id": new_id(), "name": name or f"Macro {n}", "enabled": True,
            "start": {"type": "press", "key": "", "block": True, "repress": "restart", "only_in_window": False},
            "steps": [], "hold_steps": [], "release_steps": []}


def new_step(kind: str) -> dict:
    s = {"id": new_id(), "type": kind}
    defaults = {
        "key": {"key": "", "action": "tap", "hold_min": 20, "hold_max": 90},
        "click": {"button": "left", "action": "click", "pos": {"mode": "cursor", "x": 0, "y": 0}},
        "move": {"pos": {"mode": "window", "x": 0, "y": 0}, "duration_ms": 0},
        "scroll": {"amount": -1, "horizontal": False},
        "wait": {"min_ms": 150, "max_ms": 250},
        "text": {"text": "", "min_ms": 20, "max_ms": 60},
        "repeat": {"count": 3, "steps": []},
        "if": {"cond": new_cond("area"), "then": [], "else": []},
        "wait_until": {"cond": new_cond("area"), "timeout_ms": 5000, "every_ms": 50, "on_timeout": [],
                       "stop_on_timeout": False},
        "run": {"macro": None, "wait": True},
        "stop": {},
    }
    s.update(copy.deepcopy(defaults[kind]))
    return s


def new_cond(kind: str) -> dict:
    c = {"kind": kind, "negate": False, "coords": "window"}
    c.update({"pixel": {"x": 0, "y": 0, "colours": [], "similarity": 20},
              "area": {"box": None, "colours": [], "similarity": core.DEFAULT_SIMILARITY, "op": "below", "value": 30},
              "find": {"box": None, "colours": [], "similarity": core.DEFAULT_SIMILARITY, "min_pixels": 3},
              "image": {"box": None, "pic": "", "similarity": 85, "shape_only": False, "sizes": False},
              "trigger": {"source": "trigger", "ref": None, "op": "below", "value": 30}}[kind])
    return c


def child_lists(step: dict) -> List[Tuple[str, List[dict]]]:
    """The nested step lists inside a step (repeat / if / wait until)."""
    t = step.get("type")
    if t == "repeat":
        return [("steps", step.setdefault("steps", []))]
    if t == "if":
        return [("then", step.setdefault("then", [])), ("else", step.setdefault("else", []))]
    if t == "wait_until":
        return [("on_timeout", step.setdefault("on_timeout", []))]
    return []


def walk(steps: List[dict]):
    for s in steps:
        yield s
        for _, kids in child_lists(s):
            yield from walk(kids)


def macro_lists(m: dict) -> List[Tuple[str, List[dict]]]:
    if m["start"]["type"] == "sequence":
        return [("steps", m["steps"]), ("hold_steps", m["hold_steps"]), ("release_steps", m["release_steps"])]
    return [("steps", m["steps"])]


def clone_steps(steps: List[dict]) -> List[dict]:
    out = copy.deepcopy(steps)
    for s in walk(out):
        s["id"] = new_id()
    return out


def key_parts(combo: str) -> List[str]:
    """'shift+q' -> ['shift', 'q']; a lone modifier ('shift', 'ctrl+alt') is a valid key step too."""
    raw = [p.strip().lower() for p in str(combo or "").replace(" ", "").split("+") if p.strip()]
    if raw and all(p in core.MODIFIERS for p in raw):
        return [m for m in core.MODIFIERS if m in raw]
    n = core.normalize_hotkey(combo)
    return n.split("+") if n else []


def key_text(combo: str) -> str:
    return " + ".join(core.hotkey_label(p) for p in key_parts(combo)) or "?"


def hex_to_bgr(text: str) -> Optional[List[int]]:
    t = text.strip().lstrip("#")
    if len(t) != 6:
        return None
    try:
        r, g, b = int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16)
    except ValueError:
        return None
    return [b, g, r]


def bgr_to_hex(bgr) -> str:
    b, g, r = (int(v) for v in bgr)
    return f"#{r:02X}{g:02X}{b:02X}"


# ---------------------------------------------------------------- describing (for the editor list)
def _pos_text(p: dict) -> str:
    m = (p or {}).get("mode", "cursor")
    if m == "cursor":
        return "at the mouse"
    if m == "found":
        return f"where it was found {p.get('x', 0):+d},{p.get('y', 0):+d}"
    if m == "relative":
        return f"by {p.get('x', 0):+d},{p.get('y', 0):+d}"
    return f"at {p.get('x', 0)},{p.get('y', 0)} ({'window' if m == 'window' else 'screen'})"


def describe_cond(c: dict, names: Optional[Dict] = None) -> str:
    neg = "NOT " if c.get("negate") else ""
    cols = ", ".join(bgr_to_hex(x) for x in c.get("colours", [])[:3]) or "no colour"
    k = c.get("kind")
    if k == "pixel":
        return f"{neg}pixel {c.get('x')},{c.get('y')} is {cols}"
    if k == "area":
        word = "at least" if c.get("op") == "above" else "below"
        return f"{neg}{cols} {word} {c.get('value'):g}% of area"
    if k == "find":
        return f"{neg}{cols} anywhere in area"
    if k == "image":
        extra = (", shape only" if c.get("shape_only") else "") + (", any size ±10%" if c.get("sizes") else "")
        return f"{neg}picture in area (≥{c.get('similarity', 85):g}% alike{extra})"
    if k == "trigger":
        nm = (names or {}).get((c.get("source"), c.get("ref")), f"{c.get('source')} {c.get('ref')}")
        word = "at least" if c.get("op") == "above" else "below"
        return f"{neg}{nm} {word} {c.get('value'):g}%"
    return "?"


def describe_step(s: dict, macro_names: Optional[Dict[int, str]] = None, cond_names: Optional[Dict] = None) -> str:
    t = s["type"]
    if t == "key":
        a = {"tap": "Press", "down": "Hold down", "up": "Release"}[s.get("action", "tap")]
        hold = f"  (hold {s['hold_min']}–{s['hold_max']} ms)" if s.get("action", "tap") == "tap" else ""
        return f"{a} {key_text(s.get('key', ''))}{hold}"
    if t == "click":
        a = {"click": "Click", "double": "Double-click", "down": "Hold", "up": "Release"}[s.get("action", "click")]
        return f"{a} {MOUSE_BUTTONS.get(s.get('button'), '?').lower()} {_pos_text(s.get('pos'))}"
    if t == "move":
        d = f" over {s.get('duration_ms', 0)} ms" if s.get("duration_ms") else ""
        return f"Move mouse {_pos_text(s.get('pos'))}{d}"
    if t == "scroll":
        n = s.get("amount", 0)
        direction = ("right" if n > 0 else "left") if s.get("horizontal") else ("up" if n > 0 else "down")
        return f"Scroll {direction} × {abs(n)}"
    if t == "wait":
        a, b = s.get("min_ms", 0), s.get("max_ms", 0)
        return f"Wait {a} ms" if a == b else f"Wait {a}–{b} ms"
    if t == "text":
        txt = s.get("text", "")
        return f"Type “{txt[:40]}{'…' if len(txt) > 40 else ''}”"
    if t == "repeat":
        return "Repeat forever" if not s.get("count") else f"Repeat × {s['count']}"
    if t == "if":
        return f"If {describe_cond(s['cond'], cond_names)}"
    if t == "wait_until":
        to = s.get("timeout_ms", 0)
        return f"Wait until {describe_cond(s['cond'], cond_names)}" + (f"  (max {to / 1000:g} s)" if to else "")
    if t == "run":
        nm = (macro_names or {}).get(s.get("macro"), "?")
        return f"Run macro “{nm}”" + ("" if s.get("wait", True) else " (don't wait)")
    if t == "stop":
        return "Stop this macro"
    return t


# ---------------------------------------------------------------- colour matching
def match_colours(img_bgr: np.ndarray, colours: List, similarity: float) -> np.ndarray:
    """Pixels close to any of the picked colours. Real colours compare by hue/shade (so shading and
    shimmer count, like the triggers); greys/white/black compare by RGB distance, because a hue
    means nothing for them."""
    if img_bgr is None or img_bgr.size == 0 or not colours:
        return np.zeros(img_bgr.shape[:2] if img_bgr is not None else (0, 0), bool)
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    out = np.zeros(img_bgr.shape[:2], bool)
    f = max(0.0, min(100.0, float(similarity))) / 100.0
    for c in colours:
        c = [int(v) for v in c]
        h, s, v = (int(x) for x in cv2.cvtColor(np.uint8([[c]]), cv2.COLOR_BGR2HSV)[0, 0])
        if s >= core.SAT_FLOOR and v >= core.VAL_FLOOR:
            out |= core.colour_match(hsv, [(h, float(s), float(v))], max(1.0, similarity))
        else:
            tol = 4 + 120 * f
            out |= (np.abs(img_bgr.astype(np.int16) - np.array(c, np.int16)).max(axis=2) <= tol)
    return out


def largest_blob_centre(mask: np.ndarray) -> Optional[Tuple[int, int]]:
    if not mask.any():
        return None
    n, labels, stats, cents = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    if n <= 1:
        ys, xs = np.nonzero(mask)
        return int(xs.mean()), int(ys.mean())
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return int(round(cents[i][0])), int(round(cents[i][1]))


# ---------------------------------------------------------------- the outside world (screen / input)
class Screen:
    """What the macros look at. `grab` takes SCREEN coordinates. Replaced by a fake in the tests."""

    def __init__(self, locator: Optional[core.WindowLocator] = None):
        self.locator = locator
        self._grabber = None

    def window_origin(self) -> Optional[Tuple[int, int]]:
        if self.locator is None or not (self.locator.title and self.locator.win):
            return (0, 0) if self.locator is None or not self.locator.title else None
        return self.locator.origin()

    def window_focused(self) -> bool:
        return self.locator is None or self.locator.is_focused()

    def grab(self, x: int, y: int, w: int, h: int) -> Optional[np.ndarray]:
        if self._grabber is None:
            self._grabber = core.ScreenGrabber()
        try:
            return self._grabber.grab(int(x), int(y), max(1, int(w)), max(1, int(h)))
        except Exception:
            return None

    def cursor(self) -> Tuple[int, int]:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            p = wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
            return p.x, p.y
        return 0, 0

    def thread_done(self) -> None:
        """A macro's thread ends: close its screen capture (each thread has its own)."""
        if self._grabber is not None:
            try:
                self._grabber._reset()
            except Exception:
                pass


class Output:
    """Sends input. Base class records everything (used by the tests and the 'dry run')."""

    def __init__(self):
        self.events: List[tuple] = []
        self.down_keys: set = set()
        self.down_buttons: set = set()
        self.recent: Dict[str, float] = {}      # key -> when we last sent it (so our own presses don't start macros)
        self._pos = (0, 0)

    # keys: name = one key name ('q', 'f2', 'shift'), never a combination
    def key(self, name: str, down: bool) -> None:
        self.events.append(("key", name, down))
        (self.down_keys.add if down else self.down_keys.discard)(name)
        self.recent[name] = time.monotonic()

    def button(self, name: str, down: bool) -> None:
        self.events.append(("btn", name, down))
        (self.down_buttons.add if down else self.down_buttons.discard)(name)
        self.recent["mouse:" + name] = time.monotonic()

    def move_to(self, x: int, y: int) -> None:
        self.events.append(("move", int(x), int(y)))
        self._pos = (int(x), int(y))

    def move_by(self, dx: int, dy: int) -> None:
        self.events.append(("moveby", int(dx), int(dy)))
        self._pos = (self._pos[0] + int(dx), self._pos[1] + int(dy))

    def scroll(self, amount: int, horizontal: bool) -> None:
        self.events.append(("scroll", int(amount), bool(horizontal)))

    def char(self, ch: str) -> None:
        self.events.append(("char", ch))
        self.recent[ch.lower()] = time.monotonic()

    def release_all(self) -> None:
        for k in list(self.down_keys):
            self.key(k, False)
        for b in list(self.down_buttons):
            self.button(b, False)

    def sent_recently(self, name: str, within: float = 0.25) -> bool:
        return time.monotonic() - self.recent.get(name, -1e9) < within


class WinOutput(Output):
    """Real input via SendInput: keys as hardware scan codes (exactly like the flask presses),
    mouse as SendInput mouse events, text typed key by key (Unicode only for characters that have
    no key on your keyboard layout)."""

    KEYUP, SCANCODE, EXTENDED, UNICODE = 0x0002, 0x0008, 0x0001, 0x0004
    EXT_VK = {33, 34, 35, 36, 37, 38, 39, 40, 45, 46, 91, 92, 93, 111, 144, 163, 165}
    MOVE, ABSOLUTE, VIRTUALDESK, WHEEL, HWHEEL = 0x0001, 0x8000, 0x4000, 0x0800, 0x1000
    BTN = {"left": (0x0002, 0x0004, 0), "right": (0x0008, 0x0010, 0), "middle": (0x0020, 0x0040, 0),
           "x1": (0x0080, 0x0100, 1), "x2": (0x0080, 0x0100, 2)}

    def __init__(self, method: str = "scancode"):
        super().__init__()
        import ctypes
        from ctypes import wintypes
        self.method = method
        ULONG_PTR = ctypes.c_size_t

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

        class _U(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        self._ct, self._INPUT, self._KI, self._MI = ctypes, INPUT, KEYBDINPUT, MOUSEINPUT
        self._u32 = ctypes.windll.user32
        self._u32.VkKeyScanW.restype = ctypes.c_short
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)          # 1 ms timer: waits are exact, not rounded to ~16 ms
        except Exception:
            pass

    def _send(self, inp) -> None:
        self._u32.SendInput(1, self._ct.byref(inp), self._ct.sizeof(self._INPUT))

    def _vk_event(self, vk: int, up: bool) -> None:
        scan = self._u32.MapVirtualKeyW(vk, 0)
        ext = self.EXTENDED if vk in self.EXT_VK else 0
        flags = ext | (self.KEYUP if up else 0)
        if self.method == "scancode" and scan:
            ki = self._KI(0, scan, self.SCANCODE | flags, 0, core.OWN_INPUT)
        else:
            ki = self._KI(vk, scan, flags, 0, core.OWN_INPUT)
        inp = self._INPUT(1)
        inp.u.ki = ki
        self._send(inp)

    def key(self, name: str, down: bool) -> None:
        vk = core.KeySender.NAME_TO_VK.get(name)
        if vk is None:
            return
        super().key(name, down)
        self._vk_event(vk, not down)

    def button(self, name: str, down: bool) -> None:
        if name not in self.BTN:
            return
        super().button(name, down)
        d, u, x = self.BTN[name]
        mi = self._MI(0, 0, x, d if down else u, 0, core.OWN_INPUT)
        inp = self._INPUT(0)
        inp.u.mi = mi
        self._send(inp)

    def move_to(self, x: int, y: int) -> None:
        super().move_to(x, y)
        g = self._u32.GetSystemMetrics
        vx, vy, vw, vh = g(76), g(77), max(1, g(78)), max(1, g(79))    # virtual desktop
        nx = int(round((x - vx) * 65535 / max(1, vw - 1)))
        ny = int(round((y - vy) * 65535 / max(1, vh - 1)))
        mi = self._MI(nx, ny, 0, self.MOVE | self.ABSOLUTE | self.VIRTUALDESK, 0, core.OWN_INPUT)
        inp = self._INPUT(0)
        inp.u.mi = mi
        self._send(inp)

    def move_by(self, dx: int, dy: int) -> None:
        # a relative SendInput move is scaled by Windows' pointer speed / "enhance pointer precision",
        # so move to the exact pixel instead
        x, y = self.position()
        self.move_to(x + int(dx), y + int(dy))
        self.events[-1] = ("moveby", int(dx), int(dy))

    def scroll(self, amount: int, horizontal: bool) -> None:
        super().scroll(amount, horizontal)
        data = self._ct.c_uint32(int(amount) * 120 & 0xFFFFFFFF).value
        mi = self._MI(0, 0, data, self.HWHEEL if horizontal else self.WHEEL, 0, core.OWN_INPUT)
        inp = self._INPUT(0)
        inp.u.mi = mi
        self._send(inp)

    def char(self, ch: str) -> None:
        self.events.append(("char", ch))
        self.recent[ch.lower()] = time.monotonic()
        if ch == "\r":
            return                                     # \r\n -> one Enter
        if ch in "\n\t":                              # VkKeyScan gives Ctrl+Enter for \n; use the plain key
            vk = 0x0D if ch == "\n" else 0x09
            self._vk_event(vk, False)
            self._vk_event(vk, True)
            return
        r = self._u32.VkKeyScanW(ord(ch))
        if r != -1:
            vk, shifts = r & 0xFF, (r >> 8) & 0xFF
            mods = [m for m, bit in ((0x10, 1), (0x11, 2), (0x12, 4)) if shifts & bit]
            for m in mods:
                self._vk_event(m, False)
            self._vk_event(vk, False)
            self._vk_event(vk, True)
            for m in reversed(mods):
                self._vk_event(m, True)
            return
        for up in (False, True):                       # no key for it on this layout: Unicode
            ki = self._KI(0, ord(ch), self.UNICODE | (self.KEYUP if up else 0), 0, core.OWN_INPUT)
            inp = self._INPUT(1)
            inp.u.ki = ki
            self._send(inp)

    def position(self) -> Tuple[int, int]:
        from ctypes import wintypes
        p = wintypes.POINT()
        self._u32.GetCursorPos(self._ct.byref(p))
        return p.x, p.y


# ---------------------------------------------------------------- conditions
# ---------------------------------------------------------------- pictures for 'picture anywhere in area'
def picture_dir() -> Path:
    return core.profile_dir() / "macro_pictures"


def picture_path(name: str) -> Path:
    return picture_dir() / name


def save_picture(img: np.ndarray) -> str:
    """Store a grabbed picture in the profile; returns its file name (kept in the check as 'pic')."""
    d = picture_dir()
    d.mkdir(parents=True, exist_ok=True)
    name = f"pic_{new_id()}.png"
    cv2.imwrite(str(d / name), img)
    return name


def picture_detail(img: np.ndarray) -> float:
    """How much detail a picture has (0 = one flat colour, which can't be searched for as a picture)."""
    return float(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).std()) if img is not None and img.size else 0.0


def find_picture(area: np.ndarray, pic: np.ndarray, shape_only: bool = False,
                 sizes: bool = False) -> Tuple[float, Optional[Tuple[int, int]]]:
    """Best match of `pic` anywhere in `area`: (similarity 0-100, centre of the match in area coords).
    Normalised correlation, so small differences (shading, a few changed pixels, slightly different
    brightness) still score high; shape_only also ignores colour; sizes tries 90-110 % sizes."""
    if area is None or pic is None or not area.size or not pic.size:
        return 0.0, None
    a = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY) if shape_only else area
    p0 = cv2.cvtColor(pic, cv2.COLOR_BGR2GRAY) if shape_only else pic
    best, pos = -1.0, None
    for sc in (PIC_SCALES if sizes else (1.0,)):
        p = p0 if sc == 1.0 else cv2.resize(p0, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR)
        ph, pw = p.shape[:2]
        if ph < 2 or pw < 2 or ph > a.shape[0] or pw > a.shape[1]:
            continue
        res = cv2.matchTemplate(a, p, cv2.TM_CCOEFF_NORMED)
        res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
        _, mx, _, (x, y) = cv2.minMaxLoc(res)
        if mx > best:
            best, pos = float(mx), (x + pw // 2, y + ph // 2)
    if pos is None:
        return 0.0, None
    return max(0.0, best) * 100.0, pos


class Conditions:
    """Evaluates colour checks. Screen coordinates internally; window coordinates are turned into
    screen ones with the profile's window position."""

    def __init__(self, screen: Screen, cfg: Optional[dict] = None):
        self.screen = screen
        self.cfg = cfg or {}
        self._models: Dict[tuple, object] = {}
        self._pics: Dict[str, tuple] = {}

    def picture(self, name: str) -> Optional[np.ndarray]:
        if not name:
            return None
        path = picture_path(name)
        try:
            mt = path.stat().st_mtime
        except OSError:
            return None
        hit = self._pics.get(name)
        if hit is None or hit[0] != mt:
            hit = (mt, cv2.imread(str(path)))
            self._pics[name] = hit
        return hit[1]

    def _origin(self, c: dict) -> Optional[Tuple[int, int]]:
        if c.get("coords", "window") == "screen":
            return (0, 0)
        return self.screen.window_origin()

    def _trigger_model(self, source: str, ref):
        key = (source, ref)
        hit = self._models.get(key)
        if hit is not None and len(hit) > 2 and hit[2] != core.SAVE_REV[0]:   # saved since: maybe recalibrated
            hit = None
        if hit is None:
            m, box = None, None
            if source == "trigger":
                t = next((t for t in self.cfg.get("triggers", []) if t["id"] == ref), None)
                if t:
                    m, box = core.trigger_model(t), t.get("box")
            else:                                   # a flask's globe link
                sc = next((s for s in self.cfg.get("slots", []) if s["slot"] == ref), None)
                g = (sc or {}).get("globe") or {}
                if g.get("box") and core.globe_ref_path(ref).exists():
                    ref_img = cv2.imread(str(core.globe_ref_path(ref)))
                    m = core.TriggerModel(ref_img, [tuple(p) for p in g.get("liquid_points", [])],
                                          g.get("similarity", core.DEFAULT_SIMILARITY), g.get("pick_mode", "shape"),
                                          core.load_edits(f"globe{ref}", ref_img.shape))
                    box = g["box"]
            self._models[key] = (m, box, core.SAVE_REV[0])
        return self._models[key][:2]

    def value(self, c: dict) -> Tuple[Optional[float], Optional[Tuple[int, int]]]:
        """(the measured number, position found) - for the live readout and for evaluate()."""
        k = c.get("kind")
        if k == "trigger":
            m, box = self._trigger_model(c.get("source", "trigger"), c.get("ref"))
            org = self.screen.window_origin()
            if m is None or not box or org is None:
                return None, None
            x, y, w, h = box
            img = self.screen.grab(org[0] + x, org[1] + y, w, h)
            return (m.coverage(img) if img is not None else None), None
        org = self._origin(c)
        if org is None:
            return None, None
        if k == "image":
            pic, box = self.picture(c.get("pic", "")), c.get("box")
            if pic is None or not box:
                return None, None
            x, y, w, h = box
            img = self.screen.grab(org[0] + x, org[1] + y, w, h)
            if img is None:
                return None, None
            score, at = find_picture(img, pic, c.get("shape_only", False), c.get("sizes", False))
            return score, ((org[0] + x + at[0], org[1] + y + at[1]) if at else None)
        if k == "pixel":
            img = self.screen.grab(org[0] + int(c["x"]), org[1] + int(c["y"]), 1, 1)
            if img is None:
                return None, None
            return (100.0 if match_colours(img, c.get("colours", []), c.get("similarity", 20)).any() else 0.0), None
        box = c.get("box")
        if not box or not c.get("colours"):
            return None, None
        x, y, w, h = box
        img = self.screen.grab(org[0] + x, org[1] + y, w, h)
        if img is None:
            return None, None
        hit = match_colours(img, c["colours"], c.get("similarity", core.DEFAULT_SIMILARITY))
        if k == "area":
            return 100.0 * float(hit.mean()), None
        if k == "find":
            n = int(hit.sum())
            if n < max(1, int(c.get("min_pixels", 3))):
                return float(n), None
            cx, cy = largest_blob_centre(hit)
            return float(n), (org[0] + x + cx, org[1] + y + cy)
        return None, None

    def evaluate(self, c: dict) -> Tuple[bool, Optional[Tuple[int, int]]]:
        v, found = self.value(c)
        k = c.get("kind")
        if v is None:
            ok = False
        elif k == "pixel":
            ok = v > 0
        elif k == "find":
            ok = found is not None
        elif k == "image":
            ok = v >= float(c.get("similarity", 85))
            found = found if ok else None
        else:
            ok = v >= float(c.get("value", 0)) if c.get("op") == "above" else v < float(c.get("value", 0))
        if c.get("negate"):
            ok = not ok
            found = None if ok else found
        return ok, found


# ---------------------------------------------------------------- running a macro
class Stopped(Exception):
    pass


class Run:
    """One running copy of a macro (its own thread)."""

    def __init__(self, macro: dict, mgr: "MacroManager", chain: Tuple[int, ...] = ()):
        self.macro = copy.deepcopy(macro)    # editing the macro while it runs doesn't change this run
        self.mgr = mgr
        self.mode = "once"
        self.chain = tuple(chain) + (macro["id"],)   # macros that started this one (no endless restarts)
        self._said: set = set()
        self.stop = threading.Event()        # stop everything
        self.released = threading.Event()    # the hotkey was let go (hold / sequence)
        self.found: Optional[Tuple[int, int]] = None
        self.thread: Optional[threading.Thread] = None
        self.held_keys: set = set()
        self.held_buttons: set = set()
        self.queued_again = False
        self.depth = 0

    # -- waiting that can be interrupted
    def _sleep(self, secs: float, cancel: Tuple[threading.Event, ...]) -> None:
        end = self.mgr.clock() + max(0.0, secs)
        while True:
            if any(e.is_set() for e in cancel):
                raise Stopped()
            left = end - self.mgr.clock()
            if left <= 0:
                return
            self.mgr.sleep(min(left, 0.01), cancel)

    def _check(self, cancel) -> None:
        if any(e.is_set() for e in cancel):
            raise Stopped()

    def say_once(self, msg: str) -> None:
        """Log a message once per run (a looping macro would otherwise flood the log)."""
        if msg not in self._said:
            self._said.add(msg)
            self.mgr.log(msg)

    def _pace(self, started: float, cancel) -> None:
        """A loop pass that didn't wait at all (steps skipped / nothing to do) still takes 10 ms,
        so a macro never spins the CPU at 100%."""
        left = 0.010 - (self.mgr.clock() - started)
        if left > 0:
            self._sleep(left, cancel)

    # -- positions
    def _resolve(self, p: dict) -> Optional[Tuple[str, int, int]]:
        m = (p or {}).get("mode", "cursor")
        x, y = int(p.get("x", 0)), int(p.get("y", 0))
        if m == "cursor":
            return None
        if m == "relative":
            return ("by", x, y)
        if m == "found":
            if self.found is None:
                return ("skip", 0, 0)
            return ("to", self.found[0] + x, self.found[1] + y)
        if m == "window":
            org = self.mgr.screen.window_origin()
            if org is None:
                return ("skip", 0, 0)
            return ("to", org[0] + x, org[1] + y)
        return ("to", x, y)

    def _move(self, target, duration_ms: int, cancel) -> bool:
        if target is None:
            return True
        how, x, y = target
        out = self.mgr.output
        if how == "skip":
            self.say_once(f"{self.macro['name']}: skipped a mouse step (no game window / nothing found yet).")
            return False
        if how == "by":
            if duration_ms > 0:
                steps = max(1, int(duration_ms / 10))
                done_x = done_y = 0
                for i in range(1, steps + 1):
                    tx, ty = round(x * i / steps), round(y * i / steps)
                    out.move_by(tx - done_x, ty - done_y)
                    done_x, done_y = tx, ty
                    self._sleep(duration_ms / 1000.0 / steps, cancel)
            else:
                out.move_by(x, y)
            return True
        if duration_ms > 0:
            sx, sy = self.mgr.cursor()
            steps = max(1, int(duration_ms / 10))
            for i in range(1, steps + 1):
                f = i / steps
                f = f * f * (3 - 2 * f)                               # ease in and out
                out.move_to(round(sx + (x - sx) * f), round(sy + (y - sy) * f))
                self._sleep(duration_ms / 1000.0 / steps, cancel)
        else:
            out.move_to(x, y)
        return True

    # -- keys
    def _key_parts(self, combo: str) -> List[str]:
        return key_parts(combo)

    def _input_allowed(self) -> bool:
        if self.macro["start"].get("only_in_window") and not self.mgr.screen.window_focused():
            return False
        return True

    # -- steps
    def run_steps(self, steps: List[dict], cancel: Tuple[threading.Event, ...]) -> None:
        for s in steps:
            self._check(cancel)
            self.mgr.on_step(self, s)
            self.step(s, cancel)

    def step(self, s: dict, cancel) -> None:
        t, out, rng = s["type"], self.mgr.output, self.mgr.rng
        if t in ("key", "click", "move", "scroll", "text") and not self._input_allowed():
            return
        if t == "key":
            parts = self._key_parts(s.get("key", ""))
            if not parts:
                return
            action = s.get("action", "tap")
            if action == "tap":
                hold = rng.uniform(s.get("hold_min", 20), max(s.get("hold_min", 20), s.get("hold_max", 90))) / 1000.0
                pressed = []
                try:
                    for p in parts:
                        out.key(p, True)
                        pressed.append(p)
                    self._sleep(hold, (self.stop,))
                finally:                                           # stopped mid-tap: the key still goes up
                    for p in reversed(pressed):
                        if p not in self.held_keys:
                            out.key(p, False)
            elif action == "down":
                for p in parts:
                    out.key(p, True)
                    self.held_keys.add(p)
            else:
                for p in reversed(parts):
                    out.key(p, False)
                    self.held_keys.discard(p)
        elif t == "click":
            if not self._move(self._resolve(s.get("pos")), 0, cancel):
                return
            b, action = s.get("button", "left"), s.get("action", "click")
            if action in ("click", "double"):
                for i in range(2 if action == "double" else 1):
                    out.button(b, True)
                    try:
                        self._sleep(rng.uniform(30, 70) / 1000.0, (self.stop,))
                    finally:                                       # stopped mid-click: the button still goes up
                        if b not in self.held_buttons:
                            out.button(b, False)
                    if action == "double" and i == 0:
                        self._sleep(rng.uniform(40, 80) / 1000.0, (self.stop,))
            elif action == "down":
                out.button(b, True)
                self.held_buttons.add(b)
            else:
                out.button(b, False)
                self.held_buttons.discard(b)
        elif t == "move":
            self._move(self._resolve(s.get("pos")), int(s.get("duration_ms", 0)), cancel)
        elif t == "scroll":
            out.scroll(int(s.get("amount", 0)), bool(s.get("horizontal")))
        elif t == "wait":
            a = float(s.get("min_ms", 0))
            b = max(a, float(s.get("max_ms", a)))
            self._sleep(rng.uniform(a, b) / 1000.0, cancel)
        elif t == "text":
            a = float(s.get("min_ms", 20))
            b = max(a, float(s.get("max_ms", a)))
            for ch in s.get("text", ""):
                self._check(cancel)
                if ch == "\n":
                    out.key("enter", True)
                    out.key("enter", False)
                else:
                    out.char(ch)
                self._sleep(rng.uniform(a, b) / 1000.0, cancel)
        elif t == "repeat":
            n = int(s.get("count", 0))
            i = 0
            while n <= 0 or i < n:
                self._check(cancel)
                t0 = self.mgr.clock()
                self.run_steps(s.get("steps", []), cancel)
                i += 1
                if n <= 0:
                    self._pace(t0, cancel)                        # forever loop that did nothing: don't spin
        elif t == "if":
            ok, found = self.mgr.conditions.evaluate(s["cond"])
            if s["cond"].get("kind") in FOUND_KINDS:
                self.found = found                                # nothing found = no old position either
            self.run_steps(s.get("then", []) if ok else s.get("else", []), cancel)
        elif t == "wait_until":
            timeout = float(s.get("timeout_ms", 0)) / 1000.0
            every = max(0.01, float(s.get("every_ms", 50)) / 1000.0)
            start = self.mgr.clock()
            while True:
                ok, found = self.mgr.conditions.evaluate(s["cond"])
                if ok:
                    if s["cond"].get("kind") in FOUND_KINDS:
                        self.found = found
                    return
                if timeout > 0 and self.mgr.clock() - start >= timeout:
                    if s["cond"].get("kind") in FOUND_KINDS:
                        self.found = None
                    self.mgr.log(f"{self.macro['name']}: waited {timeout:g} s - gave up.")
                    self.run_steps(s.get("on_timeout", []), cancel)
                    if s.get("stop_on_timeout"):
                        raise Stopped()
                    return
                self._sleep(every, cancel)
        elif t == "run":
            other = self.mgr.get(s.get("macro"))
            if other is None:
                self.say_once(f"{self.macro['name']}: the macro to run doesn't exist any more.")
                return
            if s.get("wait", True):
                if self.depth >= MAX_DEPTH:
                    self.mgr.log(f"{self.macro['name']}: too many macros inside macros - stopped.")
                    raise Stopped()
                self.depth += 1
                try:
                    self.run_steps(other.get("steps", []), cancel)
                finally:
                    self.depth -= 1
            else:
                if other["id"] in self.chain or len(self.chain) >= MAX_DEPTH:
                    self.say_once(f"{self.macro['name']}: “{other['name']}” started this macro, so it isn't "
                                  "started again (that would loop forever).")
                    return
                self.mgr.start(other["id"], why=f"started by {self.macro['name']}", chain=self.chain)
        elif t == "stop":
            raise Stopped()

    def release_held(self) -> None:
        out = self.mgr.output
        for k in list(self.held_keys):
            out.key(k, False)
        for b in list(self.held_buttons):
            out.button(b, False)
        self.held_keys.clear()
        self.held_buttons.clear()

    # -- the whole run
    def main(self, mode: str) -> None:
        m = self.macro
        self.mode = mode
        try:
            if mode == "once":
                self.run_steps(m["steps"], (self.stop,))
            elif mode == "loop":                     # toggle: until stopped
                while not self.stop.is_set():
                    t0 = self.mgr.clock()
                    self.run_steps(m["steps"], (self.stop,))
                    self._pace(t0, (self.stop,))
            elif mode == "hold":                     # while the key is held
                while not (self.stop.is_set() or self.released.is_set()):
                    t0 = self.mgr.clock()
                    self.run_steps(m["steps"], (self.stop, self.released))
                    self._pace(t0, (self.stop, self.released))
            elif mode == "sequence":
                self.run_steps(m["steps"], (self.stop,))
                try:
                    while not (self.stop.is_set() or self.released.is_set()):
                        t0 = self.mgr.clock()
                        self.run_steps(m.get("hold_steps", []), (self.stop, self.released))
                        self._pace(t0, (self.stop, self.released))
                except Stopped:
                    if self.stop.is_set():
                        raise
                if not self.stop.is_set():
                    self.run_steps(m.get("release_steps", []), (self.stop,))
        except Stopped:
            pass
        except Exception as e:                      # a broken step never takes the app down
            self.mgr.log(f"{m['name']}: stopped by an error - {e.__class__.__name__}: {e}")
            core.note_error(f"macro {m['name']}")
        finally:
            self.release_held()                      # however it ended, nothing stays held down
            self.mgr._finished(self)
            if self.mgr.threaded:
                self.mgr.screen.thread_done()


# ---------------------------------------------------------------- managing all macros
class MacroManager:
    """Starts/stops runs in answer to hotkey presses and releases, applies 'pressed again while
    running', 'run another macro' and the stop-all panic key."""

    def __init__(self, output: Output, screen: Screen, cfg: Optional[dict] = None,
                 log: Callable[[str], None] = lambda m: None, rng: Optional[random.Random] = None,
                 clock: Callable[[], float] = time.monotonic, threaded: bool = True):
        self.output, self.screen, self.log = output, screen, log
        self.conditions = Conditions(screen, cfg)
        self.rng = rng or random.Random()
        self.clock = clock
        self.threaded = threaded
        self.macros: Dict[int, dict] = {}
        self.runs: Dict[int, Run] = {}
        self.lock = threading.RLock()
        self._stopping = False                   # stop-all in progress: nothing new starts
        self.enabled = True
        self.on_change: Callable[[], None] = lambda: None
        self.step_listener: Optional[Callable[[Run, dict], None]] = None
        self._auto: Dict[int, dict] = {}          # automatic starts: next check time, armed
        self._auto_thread: Optional[threading.Thread] = None
        self._auto_quit = threading.Event()
        self.set_macros((cfg or {}).get("macros", []))

    # sleeping: real time, but wakes as soon as a cancel event is set
    def sleep(self, secs: float, cancel=()) -> None:
        if cancel:
            cancel[0].wait(secs)
        else:
            time.sleep(secs)

    def cursor(self) -> Tuple[int, int]:
        if hasattr(self.output, "position"):
            return self.output.position()
        return self.output._pos

    def set_macros(self, macros: List[dict]) -> None:
        with self.lock:
            self.macros = {m["id"]: m for m in macros}

    def set_cfg(self, cfg: dict) -> None:
        self.conditions = Conditions(self.screen, cfg)
        self.set_macros(cfg.get("macros", []))

    def get(self, mid) -> Optional[dict]:
        return self.macros.get(mid)

    def running(self, mid) -> bool:
        return mid in self.runs

    def on_step(self, run: Run, step: dict) -> None:
        if self.step_listener:
            self.step_listener(run, step)

    def _mode(self, m: dict) -> str:
        return {"press": "once", "none": "once", "when": "once", "toggle": "loop", "hold": "hold",
                "sequence": "sequence"}[m["start"]["type"]]

    def start(self, mid, why: str = "", mode: Optional[str] = None, chain: Tuple[int, ...] = (),
              found: Optional[Tuple[int, int]] = None) -> Optional[Run]:
        if self._stopping:
            return None
        if mid in self.runs:
            self.stop(mid, quiet=True)          # restart: the old run lets go of its keys by itself
        with self.lock:
            m = self.macros.get(mid)
            if m is None or self._stopping:
                return None
            run = Run(m, self, chain)
            if found is not None:
                run.found = found                   # a picture / colour that started it: 'click where found'
            md = mode or self._mode(m)
            run.mode = md
            self.runs[mid] = run
            if self.threaded:
                run.thread = threading.Thread(target=run.main, args=(md,), daemon=True, name=f"macro-{m['name']}")
                run.thread.start()
        self.log(f"▶ {m['name']}" + (f" ({why})" if why else ""))
        if not self.threaded:
            run.main(md)
        self.on_change()
        return run

    def stop(self, mid, quiet: bool = False, wait: float = 0.0) -> None:
        """Never blocks the hotkey threads (wait=0): the run releases its own keys as it ends."""
        with self.lock:
            run = self.runs.get(mid)
        if run is None:
            return
        run.stop.set()
        th = run.thread
        if wait > 0 and th is not None and th is not threading.current_thread() and th.is_alive():
            th.join(wait)
        with self.lock:
            if self.runs.get(mid) is run:
                del self.runs[mid]
        if not quiet:
            self.log(f"■ {run.macro['name']} stopped")
        self.on_change()

    def _finished(self, run: Run) -> None:
        again = False
        with self.lock:
            if self.runs.get(run.macro["id"]) is run:
                del self.runs[run.macro["id"]]
                again = run.queued_again and not run.stop.is_set()
        self.on_change()
        if again:
            self.start(run.macro["id"], why="queued")

    def stop_all(self, why: str = "stop-all key") -> None:
        self._stopping = True
        try:
            for _ in range(5):                       # macros that started others while we stopped them
                ids = list(self.runs)
                if not ids:
                    break
                for mid in ids:
                    self.stop(mid, quiet=True, wait=0.3)
        except Exception:
            core.note_error("stop all macros")
        finally:
            self._stopping = False
        self.output.release_all()
        self.log(f"■ All macros stopped ({why}) - every held key and mouse button released.")
        self.on_change()

    # -- automatic starts: 'When a check becomes true'
    def auto_check(self, now: Optional[float] = None) -> None:
        """One round of the automatic starts (called every ~50 ms by start_auto's thread, or by tests).
        Each 'when' macro's check is tested every 'every_ms'; the macro starts when it becomes true and -
        with 'rearm' (default) - only again after it has been false in between."""
        now = self.clock() if now is None else now
        if not self.enabled or self._stopping:
            return
        for m in list(self.macros.values()):
            st = m.get("start", {})
            if st.get("type") != "when" or not m.get("enabled", True) or not st.get("cond"):
                continue
            mid = m["id"]
            a = self._auto.setdefault(mid, {"next": 0.0, "armed": True})
            if now < a["next"]:
                continue
            a["next"] = now + max(20, int(st.get("every_ms", 250))) / 1000.0
            try:
                ok, found = self.conditions.evaluate(st["cond"])
            except Exception:
                core.note_error("automatic start check")
                continue
            if not ok:
                a["armed"] = True
                continue
            if mid in self.runs or (st.get("rearm", True) and not a["armed"]):
                continue
            if st.get("only_in_window") and not self.screen.window_focused():
                continue
            a["armed"] = False
            self.start(mid, why="check became true", found=found)

    def start_auto(self) -> None:
        if self._auto_thread is not None:
            return

        def loop():
            while not self._auto_quit.is_set():
                if any(m.get("start", {}).get("type") == "when" for m in self.macros.values()):
                    self.auto_check()
                self._auto_quit.wait(0.05)
        self._auto_thread = threading.Thread(target=loop, daemon=True, name="macro-auto-starts")
        self._auto_thread.start()

    def stop_auto(self) -> None:
        self._auto_quit.set()

    # -- hotkey events
    def pressed(self, mid) -> None:
        m = self.macros.get(mid)
        if m is None or not self.enabled or not m.get("enabled", True):
            return
        st = m["start"]
        kind = st["type"]
        running = self.runs.get(mid)
        # 'only when the game is in front' decides about STARTING; stopping always works
        if st.get("only_in_window") and not self.screen.window_focused():
            if running and (kind == "toggle" or st.get("repress") == "stop"):
                self.stop(mid)
            return
        if kind == "toggle":
            if running:
                self.stop(mid)
            else:
                self.start(mid, why="toggled on")
            return
        if kind in ("hold", "sequence"):
            if running:
                self.stop(mid, quiet=True)
            self.start(mid, why="key down")
            return
        if running:
            rp = st.get("repress", "restart")
            if rp == "ignore":
                return
            if rp == "stop":
                self.stop(mid)
                return
            if rp == "queue":
                running.queued_again = True
                return
        self.start(mid, why="hotkey")

    def released(self, mid) -> None:
        run = self.runs.get(mid)
        if run is None:
            return
        if run.mode in ("hold", "sequence"):          # the run's own mode (the macro may have been edited)
            run.released.set()


# ---------------------------------------------------------------- hotkeys for macros
MOUSE_KEY_NAMES = {"mouse3": "middle", "mouse4": "x1", "mouse5": "x2"}


def start_key(m: dict) -> str:
    """The macro's hotkey: a key combination ('ctrl+f2') or 'mouse3' / 'mouse4' / 'mouse5'."""
    k = str(m["start"].get("key", "")).strip().lower()
    if k in MOUSE_KEY_NAMES:
        return k
    return core.normalize_hotkey(k)


def sends_key(m: dict, key: str) -> bool:
    """Does this macro press `key` itself (key steps or typed text)?"""
    for _name, lst in macro_lists(m):
        for s in walk(lst):
            if s["type"] == "key" and key in key_parts(s.get("key", "")):
                return True
            if s["type"] == "text" and len(key) == 1 and key in s.get("text", "").lower():
                return True
    return False


def needs_hook(m: dict) -> bool:
    """A keyboard/mouse hook is needed for mouse-button hotkeys, keys the game should still get, and
    keys the macro presses itself (Windows' own hotkeys would swallow the macro's own presses too)."""
    k = start_key(m)
    if not k or m["start"]["type"] in NO_KEY_STARTS:
        return False
    return k in MOUSE_KEY_NAMES or not m["start"].get("block", True) or sends_key(m, k.split("+")[-1])


def key_label(k: str) -> str:
    return {"mouse3": "Mouse 3 (middle)", "mouse4": "Mouse 4", "mouse5": "Mouse 5"}.get(k) or core.hotkey_label(k)


class HotkeyRouter:
    """Turns key presses/releases into MacroManager.pressed / released.

    Keys the game must NOT get use Windows' RegisterHotKey (no hook at all), with the release
    found by watching that key's state. Keys the game should still get, and mouse buttons, go
    through a low-level hook - started only when some macro needs it (or while recording)."""

    def __init__(self, mgr: MacroManager, log: Callable[[str], None] = lambda m: None):
        self.mgr, self.log = mgr, log
        self.reg_map: Dict[str, int] = {}       # combo -> macro id (RegisterHotKey)
        self.hook_map: Dict[str, int] = {}      # combo / mouseN -> macro id (hook)
        self.hook: Optional["InputHook"] = None
        self.reg = None
        self.held: Dict[str, int] = {}
        self.extra_keys: Dict[str, Callable[[], None]] = {}     # stop-all / record keys -> callbacks
        self.paused = False

    def update(self, macros: List[dict], extra: Optional[Dict[str, Callable[[], None]]] = None) -> None:
        self.extra_keys = {core.normalize_hotkey(k): f for k, f in (extra or {}).items() if core.normalize_hotkey(k)}
        reg, hook = {}, {}
        for m in macros:
            if not m.get("enabled", True) or m["start"]["type"] in NO_KEY_STARTS:
                continue
            k = start_key(m)
            if not k:
                continue
            (hook if needs_hook(m) else reg)[k] = m["id"]
        self.reg_map, self.hook_map = reg, hook
        if sys.platform != "win32":
            return
        if self.reg is None:
            self.reg = _RegisteredKeys(self)
            self.reg.start()
        self.reg.set({**{k: ("macro", v) for k, v in reg.items()}, **{k: ("extra", k) for k in self.extra_keys}})
        self._ensure_hook()

    def _ensure_hook(self) -> None:
        want = bool(self.hook_map) or (self.hook is not None and self.hook.recording)
        if want and self.hook is None:
            self.hook = InputHook(self)
            if not self.hook.start():
                self.log("Couldn't start the keyboard/mouse hook - mouse-button hotkeys and pass-through keys won't work.")
                self.hook = None
        elif not want and self.hook is not None:
            self.hook.stop()
            self.hook = None

    # called from the listener threads
    def fire(self, kind: str, ref, down: bool) -> None:
        if self.paused:
            return
        if kind == "extra":
            if down and ref in self.extra_keys:
                self.extra_keys[ref]()
            return
        if down:
            self.mgr.pressed(ref)
        else:
            self.mgr.released(ref)

    def stop(self) -> None:
        if self.reg is not None:
            self.reg.stop()
            self.reg = None
        if self.hook is not None:
            self.hook.stop()
            self.hook = None


class _RegisteredKeys:
    """RegisterHotKey on its own thread; releases found by polling the key while it's down."""

    WM_HOTKEY, WM_QUIT, WM_APP = 0x0312, 0x0012, 0x8000
    MOD = {"alt": 0x0001, "ctrl": 0x0002, "shift": 0x0004}
    NOREPEAT = 0x4000
    BASE_ID = 0x5000

    def __init__(self, router: HotkeyRouter):
        self.router = router
        self.wanted: Dict[str, tuple] = {}
        self.ids: Dict[int, Tuple[str, tuple]] = {}
        self.thread_id = 0
        self._tries = 0

    def set(self, wanted: Dict[str, tuple]) -> None:
        self.wanted = dict(wanted)
        self._tries = 0
        if self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, self.WM_APP + 2, 0, 0)

    def start(self) -> None:
        ready = threading.Event()
        threading.Thread(target=self._loop, args=(ready,), daemon=True, name="macro-hotkeys").start()
        ready.wait(2)

    def stop(self) -> None:
        if self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, self.WM_QUIT, 0, 0)
        self.thread_id = 0

    def _register(self, u32) -> None:
        for i in list(self.ids):
            u32.UnregisterHotKey(None, i)
        self.ids = {}
        failed = []
        for n, (combo, what) in enumerate(self.wanted.items()):
            parts = combo.split("+")
            vk = core.KeySender.NAME_TO_VK.get(parts[-1])
            if vk is None:
                failed.append(combo)
                continue
            mods = self.NOREPEAT
            for p in parts[:-1]:
                mods |= self.MOD.get(p, 0)
            hid = self.BASE_ID + n
            if u32.RegisterHotKey(None, hid, mods, vk):
                self.ids[hid] = (combo, what)
            else:
                failed.append(combo)
        if failed and self._tries < core.HOTKEY_RETRIES:
            # right after an update the old copy may still be closing and holding the keys: try again soon
            self._tries += 1
            t = threading.Timer(core.HOTKEY_RETRY_S, self._post_register)
            t.daemon = True
            t.start()
        elif failed:
            self.router.log("These macro keys are already used by another program (or another hotkey here), so "
                            "they won't start anything: " + ", ".join(core.hotkey_label(c) for c in failed) + ".")

    def _post_register(self) -> None:
        if self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, self.WM_APP + 2, 0, 0)

    def _loop(self, ready) -> None:
        import ctypes
        from ctypes import wintypes
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        msg = wintypes.MSG()
        u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.thread_id = k32.GetCurrentThreadId()
        self._register(u32)
        ready.set()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_HOTKEY and int(msg.wParam) in self.ids:
                combo, (kind, ref) = self.ids[int(msg.wParam)]
                key = combo.split("+")[-1]
                if self.router.mgr.output.sent_recently(key):
                    continue                     # our own macro pressed this key: don't start a macro from it
                self.router.fire(kind, ref, True)
                if kind == "macro":
                    vk = core.KeySender.NAME_TO_VK.get(key)
                    threading.Thread(target=self._wait_up, args=(vk, kind, ref), daemon=True).start()
            elif msg.message == self.WM_APP + 2:
                self._register(u32)
        for i in list(self.ids):
            u32.UnregisterHotKey(None, i)

    def _wait_up(self, vk, kind, ref) -> None:
        import ctypes
        u32 = ctypes.windll.user32
        while u32.GetAsyncKeyState(vk) & 0x8000:
            time.sleep(0.01)
        self.router.fire(kind, ref, False)


class InputHook:
    """Low-level keyboard + mouse hook (Windows). Used for mouse-button hotkeys, hotkeys the game
    should still receive, and the recorder. Our own SendInput events carry the OWN_INPUT tag and are
    ignored, so macros never start themselves; input from other programs counts like yours."""

    WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
    LLKHF_INJECTED, LLMHF_INJECTED = 0x10, 0x01
    WM = {0x0100: ("key", True), 0x0104: ("key", True), 0x0101: ("key", False), 0x0105: ("key", False),
          0x0201: ("left", True), 0x0202: ("left", False), 0x0204: ("right", True), 0x0205: ("right", False),
          0x0207: ("middle", True), 0x0208: ("middle", False), 0x020B: ("x", True), 0x020C: ("x", False),
          0x020A: ("wheel", None), 0x020E: ("hwheel", None), 0x0200: ("move", None)}

    def __init__(self, router: Optional[HotkeyRouter]):
        self.router = router
        self.thread_id = 0
        self.recording = False
        self.record_cb: Optional[Callable[[tuple], None]] = None
        self.record_moves = False
        self.down: set = set()
        self._procs = []

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        ready = threading.Event()
        threading.Thread(target=self._loop, args=(ready,), daemon=True, name="input-hook").start()
        ready.wait(2)
        return bool(self.thread_id)

    def stop(self) -> None:
        if self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
        self.thread_id = 0

    def _mods(self) -> List[str]:
        import ctypes
        g = ctypes.windll.user32.GetAsyncKeyState
        return [m for m, vk in (("ctrl", 0x11), ("alt", 0x12), ("shift", 0x10)) if g(vk) & 0x8000]

    def _loop(self, ready) -> None:
        import ctypes
        from ctypes import wintypes
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32

        class KBD(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class MS(ctypes.Structure):
            _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        u32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        u32.CallNextHookEx.restype = LRESULT
        u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        u32.SetWindowsHookExW.restype = wintypes.HHOOK

        def kb_proc(code, wparam, lparam):
            if code == 0:
                try:
                    k = ctypes.cast(lparam, ctypes.POINTER(KBD)).contents
                    if int(k.dwExtraInfo or 0) != core.OWN_INPUT and self._key(int(k.vkCode), self.WM.get(int(wparam), ("", None))[1]):
                        return 1
                except Exception:
                    pass
            return u32.CallNextHookEx(None, code, wparam, lparam)

        def ms_proc(code, wparam, lparam):
            if code == 0:
                try:
                    m = ctypes.cast(lparam, ctypes.POINTER(MS)).contents
                    if int(m.dwExtraInfo or 0) != core.OWN_INPUT and self._mouse(int(wparam), m.pt.x, m.pt.y, int(m.mouseData)):
                        return 1
                except Exception:
                    pass
            return u32.CallNextHookEx(None, code, wparam, lparam)

        self._procs = [HOOKPROC(kb_proc), HOOKPROC(ms_proc)]
        h1 = u32.SetWindowsHookExW(self.WH_KEYBOARD_LL, self._procs[0], None, 0)
        h2 = u32.SetWindowsHookExW(self.WH_MOUSE_LL, self._procs[1], None, 0)
        msg = wintypes.MSG()
        u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.thread_id = k32.GetCurrentThreadId() if (h1 and h2) else 0
        ready.set()
        if self.thread_id:
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        for h in (h1, h2):
            if h:
                u32.UnhookWindowsHookEx(h)

    # return True = swallow the event (the game doesn't get it)
    def _key(self, vk: int, down: Optional[bool]) -> bool:
        if down is None:
            return False
        name = core.vk_to_name(vk) or {0x10: "shift", 0xA0: "shift", 0xA1: "shift", 0x11: "ctrl", 0xA2: "ctrl",
                                       0xA3: "ctrl", 0x12: "alt", 0xA4: "alt", 0xA5: "alt"}.get(vk)
        if not name:
            return False
        t = time.perf_counter()
        if self.recording and self.record_cb:
            if not (down and name in self.down):            # skip key-repeat while held
                self.record_cb(("key", name, down, t))
        repeat = down and name in self.down
        (self.down.add if down else self.down.discard)(name)
        if self.router is None or name in ("shift", "ctrl", "alt"):
            return False
        combo = "+".join([m for m in self._mods() if m != name] + [name]) if down else None
        if down:
            mid = self.router.hook_map.get(combo)
            if mid is None:
                return False
            if not repeat:
                self._held_combo = getattr(self, "_held_combo", {})
                self._held_combo[name] = mid
                self.router.fire("macro", mid, True)
            m = self.router.mgr.get(mid)
            return bool(m and m["start"].get("block", True))
        held = getattr(self, "_held_combo", {})
        mid = held.pop(name, None)
        if mid is None:
            return False
        self.router.fire("macro", mid, False)
        m = self.router.mgr.get(mid)
        return bool(m and m["start"].get("block", True))

    def _mouse(self, wm: int, x: int, y: int, data: int) -> bool:
        what, down = self.WM.get(wm, ("", None))
        if what == "x":
            what = "x1" if (data >> 16) & 0xFFFF == 1 else "x2"
        t = time.perf_counter()
        if self.recording and self.record_cb:
            if what in ("left", "right", "middle", "x1", "x2"):
                self.record_cb(("btn", what, down, x, y, t))
            elif what in ("wheel", "hwheel"):
                delta = ((data >> 16) & 0xFFFF)
                delta = delta - 0x10000 if delta >= 0x8000 else delta
                self.record_cb(("wheel", int(round(delta / 120)) or (1 if delta > 0 else -1), what == "hwheel", x, y, t))
            elif what == "move" and self.record_moves:
                self.record_cb(("move", x, y, t))
        if self.router is None or what not in ("middle", "x1", "x2"):
            return False
        name = {"middle": "mouse3", "x1": "mouse4", "x2": "mouse5"}[what]
        mid = self.router.hook_map.get(name)
        if mid is None:
            return False
        self.router.fire("macro", mid, bool(down))
        m = self.router.mgr.get(mid)
        return bool(m and m["start"].get("block", True))


# ---------------------------------------------------------------- recording -> steps
def strip_stop_combo(events: List[tuple], combo: str) -> List[tuple]:
    """Remove the key presses that STOPPED the recording (the record hotkey at the very end),
    without touching the same keys earlier on (e.g. Ctrl used in the macro when the key is Ctrl+F11)."""
    parts = [p for p in (combo or "").split("+") if p]
    if not parts:
        return list(events)
    ev = list(events)
    main = parts[-1]
    idx = next((i for i in range(len(ev) - 1, -1, -1) if ev[i][0] == "key" and ev[i][1] == main and ev[i][2]), None)
    if idx is None:
        return ev
    # the main key's press and anything after it that's part of the combo
    tail = [e for e in ev[idx:] if not (e[0] == "key" and e[1] in parts)]
    head = ev[:idx]
    # modifiers of the combo pressed just before it (still held when the main key went down)
    for m in parts[:-1]:
        j = next((i for i in range(len(head) - 1, -1, -1) if head[i][0] == "key" and head[i][1] == m), None)
        if j is not None and head[j][2]:
            head.pop(j)
    return head + tail


def events_to_steps(events: List[tuple], origin: Optional[Tuple[int, int]] = None,
                    keys=True, clicks=True, scroll=True, moves=False, min_wait_ms: int = 5,
                    ignore_keys: Tuple[str, ...] = ()) -> List[dict]:
    """Recorded events -> editable steps, with the real gaps as waits.
    origin = the game window's screen position: positions are saved relative to the window."""
    ev = []
    for e in events:
        k = e[0]
        if k == "key" and (not keys or e[1] in ignore_keys):
            continue
        if k == "btn" and not clicks:
            continue
        if k == "wheel" and not scroll:
            continue
        if k == "move" and not moves:
            continue
        ev.append(e)
    # drop releases whose press happened before recording started (keys and mouse buttons)
    down_seen, clean = set(), []
    for e in ev:
        if e[0] in ("key", "btn"):
            tag = (e[0], e[1])
            if e[2]:
                down_seen.add(tag)
            elif tag not in down_seen:
                continue
        clean.append(e)
    ev = clean
    # still held when the recording stopped: let go at the end, so the macro never leaves keys down
    still, t_end = {}, (ev[-1][-1] if ev else 0.0)
    for e in ev:
        if e[0] in ("key", "btn"):
            if e[2]:
                still[(e[0], e[1])] = e
            else:
                still.pop((e[0], e[1]), None)
    for (kind, name), e in still.items():
        ev.append(("key", name, False, t_end) if kind == "key" else ("btn", name, False, e[3], e[4], t_end))

    def pos(x, y):
        if origin is not None:
            return {"mode": "window", "x": int(x - origin[0]), "y": int(y - origin[1])}
        return {"mode": "screen", "x": int(x), "y": int(y)}

    steps: List[dict] = []
    last_t = None
    i = 0
    used = set()

    def add_wait(t):
        nonlocal last_t
        if last_t is not None:
            ms = int(round((t - last_t) * 1000))
            if ms >= min_wait_ms:
                s = new_step("wait")
                s["min_ms"] = s["max_ms"] = ms
                steps.append(s)
        last_t = t

    while i < len(ev):
        if i in used:
            i += 1
            continue
        e = ev[i]
        k = e[0]
        if k == "key":
            name, down, t = e[1], e[2], e[3]
            add_wait(t)
            # a press and its release with nothing in between -> one 'press' step
            if down and i + 1 < len(ev) and ev[i + 1][0] == "key" and ev[i + 1][1] == name and not ev[i + 1][2]:
                s = new_step("key")
                hold = max(1, int(round((ev[i + 1][3] - t) * 1000)))
                s.update(key=name, action="tap", hold_min=hold, hold_max=hold)
                steps.append(s)
                last_t = ev[i + 1][3]
                used.add(i + 1)
            else:
                s = new_step("key")
                s.update(key=name, action="down" if down else "up")
                steps.append(s)
        elif k == "btn":
            name, down, x, y, t = e[1], e[2], e[3], e[4], e[5]
            add_wait(t)
            nxt = ev[i + 1] if i + 1 < len(ev) else None
            s = new_step("click")
            if down and nxt and nxt[0] == "btn" and nxt[1] == name and not nxt[2] \
                    and abs(nxt[3] - x) <= 3 and abs(nxt[4] - y) <= 3:
                s.update(button=name, action="click", pos=pos(x, y))
                steps.append(s)
                last_t = nxt[5]
                used.add(i + 1)
            else:
                s.update(button=name, action="down" if down else "up", pos=pos(x, y))
                steps.append(s)
        elif k == "wheel":
            add_wait(e[5])
            s = new_step("scroll")
            s.update(amount=int(e[1]), horizontal=bool(e[2]))
            if steps and steps[-1]["type"] == "scroll" and steps[-1]["horizontal"] == s["horizontal"] \
                    and (steps[-1]["amount"] > 0) == (s["amount"] > 0):
                steps[-1]["amount"] += s["amount"]               # merge quick scroll notches
            else:
                steps.append(s)
        elif k == "move":
            add_wait(e[3])
            s = new_step("move")
            s["pos"] = pos(e[1], e[2])
            steps.append(s)
        i += 1
    return _collapse_modifiers(steps)


def _collapse_modifiers(steps: List[dict]) -> List[dict]:
    """'hold Shift, press Q, release Shift' -> 'press Shift+Q' (only when nothing else is between)."""
    out: List[dict] = []
    i = 0
    while i < len(steps):
        s = steps[i]
        if (s["type"] == "key" and s["action"] == "down" and s["key"] in ("shift", "ctrl", "alt")):
            j = i + 1
            waits = []
            while j < len(steps) and steps[j]["type"] == "wait":
                waits.append(steps[j])
                j += 1
            if j + 1 < len(steps) or (j < len(steps) and j + 1 <= len(steps)):
                k = j
                if k < len(steps) and steps[k]["type"] == "key" and steps[k]["action"] == "tap" \
                        and steps[k]["key"] not in ("shift", "ctrl", "alt"):
                    m = k + 1
                    waits2 = []
                    while m < len(steps) and steps[m]["type"] == "wait":
                        waits2.append(steps[m])
                        m += 1
                    if m < len(steps) and steps[m]["type"] == "key" and steps[m]["action"] == "up" \
                            and steps[m]["key"] == s["key"]:
                        tap = dict(steps[k])
                        tap["key"] = core.normalize_hotkey(f"{s['key']}+{steps[k]['key']}")
                        out.append(tap)
                        ms = sum(w["min_ms"] for w in waits + waits2)
                        if ms:                               # keep the total time, as one wait after
                            w = new_step("wait")
                            w["min_ms"] = w["max_ms"] = ms
                            out.append(w)
                        i = m + 1
                        continue
        out.append(s)
        i += 1
    return _tidy(out)


def _tidy(steps: List[dict]) -> List[dict]:
    """Merge waits that follow each other, and quick scroll notches (< 150 ms apart) in one direction."""
    out: List[dict] = []
    carry = 0.0                       # time between merged scroll notches: kept, added to the next wait
    for s in steps:
        if s["type"] == "wait" and out and out[-1]["type"] == "wait" and out[-1]["min_ms"] == out[-1]["max_ms"] \
                and s["min_ms"] == s["max_ms"]:
            out[-1]["min_ms"] += s["min_ms"]
            out[-1]["max_ms"] += s["max_ms"]
            continue
        if s["type"] == "scroll" and len(out) >= 2 and out[-1]["type"] == "wait" and out[-1]["max_ms"] < 150 \
                and out[-2]["type"] == "scroll" and out[-2]["horizontal"] == s["horizontal"] \
                and (out[-2]["amount"] > 0) == (s["amount"] > 0):
            carry += out.pop()["min_ms"]
            out[-1]["amount"] += s["amount"]
            continue
        if carry and s["type"] == "wait" and s["min_ms"] == s["max_ms"]:
            s["min_ms"] = s["max_ms"] = s["min_ms"] + carry
            carry = 0.0
        elif carry:
            w = new_step("wait")
            w["min_ms"] = w["max_ms"] = int(round(carry))
            out.append(w)
            carry = 0.0
        out.append(s)
    if carry:
        w = new_step("wait")
        w["min_ms"] = w["max_ms"] = carry
        out.append(w)
    return out


class Recorder:
    """Records your keys / clicks / scrolling (and optionally the mouse path) through the hook."""

    def __init__(self, router: Optional[HotkeyRouter]):
        self.router = router
        self.events: List[tuple] = []
        self.hook: Optional[InputHook] = None
        self.started_at = 0.0

    @property
    def active(self) -> bool:
        return self.hook is not None and self.hook.recording

    def start(self, moves: bool = False) -> bool:
        self.events = []
        if self.router is not None and self.router.hook is not None:
            self.hook = self.router.hook
        else:
            self.hook = InputHook(self.router)
            if not self.hook.start():
                self.hook = None
                return False
            if self.router is not None:
                self.router.hook = self.hook
        self.hook.record_moves = moves
        self._last_move = 0.0

        def cb(e):
            if e[0] == "move":                             # thin the mouse path: ~60 points a second
                if e[3] - self._last_move < 0.016:
                    return
                self._last_move = e[3]
            self.events.append(e)

        self.hook.record_cb = cb
        self.hook.recording = True
        self.started_at = time.perf_counter()
        return True

    def stop(self) -> List[tuple]:
        if self.hook is not None:
            self.hook.recording = False
            self.hook.record_cb = None
            if self.router is not None:
                self.router._ensure_hook()                  # closes the hook again if no macro needs it
        self.hook = None
        return list(self.events)
