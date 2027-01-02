"""Offline checks for the general macros (no Windows needed): steps, colour checks, starts,
pressing-again rules, run-another-macro, stop-all, and recording -> steps."""

import sys
import threading
import time
import random

import cv2
import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows build console is cp1252
except Exception:
    pass

import daniels_assignment as core
import macros as mc

FAILS = []


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print("FAIL -", what)
    else:
        print("ok   -", what)


class FakeScreen(mc.Screen):
    """A 400x300 'screen' image; the game window sits at (100, 50)."""

    def __init__(self):
        super().__init__(None)
        self.img = np.zeros((300, 400, 3), np.uint8)
        self.origin = (100, 50)
        self.focused = True

    def window_origin(self):
        return self.origin

    def window_focused(self):
        return self.focused

    def grab(self, x, y, w, h):
        out = self.img[max(0, y):y + h, max(0, x):x + w]
        return out.copy() if out.size else None


def mgr_with(macros_list, screen=None, threaded=False, cfg=None):
    out = mc.Output()
    scr = screen or FakeScreen()
    cfg = dict(cfg or {})
    cfg["macros"] = macros_list
    log = []
    m = mc.MacroManager(out, scr, cfg, log=log.append, rng=random.Random(1), threaded=threaded)
    return m, out, scr, log


def keys(out):
    return [(e[1], e[2]) for e in out.events if e[0] == "key"]


# ---------------------------------------------------------------- basic steps
m1 = mc.new_macro([], "Combo")
s = mc.new_step("key"); s.update(key="shift+q", hold_min=5, hold_max=5); m1["steps"].append(s)
w = mc.new_step("wait"); w.update(min_ms=10, max_ms=10); m1["steps"].append(w)
c = mc.new_step("click"); c.update(button="right", pos={"mode": "window", "x": 10, "y": 20}); m1["steps"].append(c)
sc = mc.new_step("scroll"); sc.update(amount=-3); m1["steps"].append(sc)
t = mc.new_step("text"); t.update(text="hi", min_ms=1, max_ms=1); m1["steps"].append(t)
mgr, out, scr, log = mgr_with([m1])
t0 = time.monotonic()
mgr.pressed(m1["id"])
check(keys(out)[:4] == [("shift", True), ("q", True), ("q", False), ("shift", False)],
      "key step presses Shift+Q in the right order (modifier first, released last)")
check(("move", 110, 70) in out.events and ("btn", "right", True) in out.events and ("btn", "right", False) in out.events,
      "click at a game-window position moves to window origin + offset, then clicks")
check(("scroll", -3, False) in out.events, "scroll step")
check([e[1] for e in out.events if e[0] == "char"] == ["h", "i"], "type text sends each character")
check(time.monotonic() - t0 >= 0.01, "wait step waits")
check(not mgr.runs, "a press-once macro is finished afterwards")

# ---------------------------------------------------------------- key down / up held and released on stop
m2 = mc.new_macro([], "Hold W")
d = mc.new_step("key"); d.update(key="w", action="down"); m2["steps"].append(d)
r = mc.new_step("repeat"); r.update(count=0, steps=[]); m2["steps"].append(r)   # wait forever
m2["start"]["type"] = "toggle"
mgr, out, scr, log = mgr_with([m2], threaded=True)
mgr.pressed(m2["id"]); time.sleep(0.15)
check(("w", True) in keys(out) and mgr.running(m2["id"]), "toggle macro holds W and keeps running")
mgr.pressed(m2["id"]); time.sleep(0.1)
check(keys(out)[-1] == ("w", False) and not mgr.running(m2["id"]), "toggling off stops it and releases the held W")

# ---------------------------------------------------------------- hold = repeat while held
m3 = mc.new_macro([], "Spam")
k = mc.new_step("key"); k.update(key="e", hold_min=1, hold_max=1); m3["steps"].append(k)
w = mc.new_step("wait"); w.update(min_ms=20, max_ms=20); m3["steps"].append(w)
m3["start"]["type"] = "hold"
mgr, out, scr, log = mgr_with([m3], threaded=True)
mgr.pressed(m3["id"]); time.sleep(0.2); mgr.released(m3["id"]); time.sleep(0.08)
n = keys(out).count(("e", True))
time.sleep(0.1)
check(n >= 4 and keys(out).count(("e", True)) == n and not mgr.running(m3["id"]),
      f"repeat-while-held repeats ({n}x in 0.2 s) and stops on release")

# ---------------------------------------------------------------- sequence: press / while held / release
m4 = mc.new_macro([], "Seq")
m4["start"]["type"] = "sequence"
a = mc.new_step("key"); a.update(key="a", hold_min=1, hold_max=1); m4["steps"].append(a)
b = mc.new_step("key"); b.update(key="b", hold_min=1, hold_max=1); m4["hold_steps"].append(b)
w = mc.new_step("wait"); w.update(min_ms=20, max_ms=20); m4["hold_steps"].append(w)
z = mc.new_step("key"); z.update(key="z", hold_min=1, hold_max=1); m4["release_steps"].append(z)
mgr, out, scr, log = mgr_with([m4], threaded=True)
mgr.pressed(m4["id"]); time.sleep(0.15); mgr.released(m4["id"]); time.sleep(0.1)
ks = [k for k, dn in keys(out) if dn]
check(ks[0] == "a" and ks.count("b") >= 3 and ks[-1] == "z" and ks.count("z") == 1,
      f"press/hold/release: A once, B while held ({ks.count('b')}x), Z once on release")

# ---------------------------------------------------------------- pressed again while running
def long_macro(rp):
    m = mc.new_macro([], f"Long {rp}")
    k = mc.new_step("key"); k.update(key="x", hold_min=1, hold_max=1); m["steps"].append(k)
    w = mc.new_step("wait"); w.update(min_ms=150, max_ms=150); m["steps"].append(w)
    m["start"]["repress"] = rp
    return m

for rp, expect in (("restart", 2), ("ignore", 1), ("stop", 1), ("queue", 2)):
    m = long_macro(rp)
    mgr, out, scr, log = mgr_with([m], threaded=True)
    mgr.pressed(m["id"]); time.sleep(0.05); mgr.pressed(m["id"]); time.sleep(0.45)
    n = keys(out).count(("x", True))
    check(n == expect and not mgr.running(m["id"]), f"pressed again while running = {rp}: X pressed {n}x (want {expect})")

# ---------------------------------------------------------------- colour checks
scr = FakeScreen()
scr.img[50 + 10:50 + 30, 100 + 10:100 + 30] = (200, 60, 30)     # a blue square (BGR) at window 10..30
scr.img[50 + 5, 100 + 5] = (255, 255, 255)                     # one white pixel at window (5,5)
cond_px = mc.new_cond("pixel"); cond_px.update(x=5, y=5, colours=[[255, 255, 255]], similarity=10)
cond_area = mc.new_cond("area"); cond_area.update(box=[10, 10, 20, 40], colours=[[200, 60, 30]], op="above", value=40)
cond_find = mc.new_cond("find"); cond_find.update(box=[0, 0, 60, 60], colours=[[200, 60, 30]])
conds = mc.Conditions(scr, {})
check(conds.evaluate(cond_px)[0], "single pixel: white pixel found at its window position")
v, _ = conds.value(cond_area)
check(conds.evaluate(cond_area)[0] and 45 <= v <= 55, f"area colour %: half the box is blue ({v:.0f}%) -> 'at least 40%' true")
ok, pos = conds.evaluate(cond_find)
check(ok and pos == (100 + 20, 50 + 20), f"colour anywhere: found the blue square's centre at {pos} (screen)")
neg = dict(cond_px); neg["negate"] = True
check(not conds.evaluate(neg)[0], "NOT flips a check")
cond_area2 = dict(cond_area); cond_area2.update(op="below", value=40)
check(not conds.evaluate(cond_area2)[0], "area 'below 40%' false when 50% shows")
grey = mc.new_cond("pixel"); grey.update(x=5, y=5, colours=[[250, 250, 250]], similarity=10)
check(conds.evaluate(grey)[0], "near-white colour matches by RGB distance (greys have no hue)")
off = FakeScreen(); off.origin = None
check(not mc.Conditions(off, {}).evaluate(cond_px)[0], "no game window -> window-based checks are false, not a crash")

# if + click at found position
m5 = mc.new_macro([], "Loot")
iff = mc.new_step("if"); iff["cond"] = cond_find
cl = mc.new_step("click"); cl.update(pos={"mode": "found", "x": 2, "y": -1})
el = mc.new_step("key"); el.update(key="n", hold_min=1, hold_max=1)
iff["then"].append(cl); iff["else"].append(el)
m5["steps"].append(iff)
mgr, out, _, log = mgr_with([m5], screen=scr)
mgr.pressed(m5["id"])
check(("move", 122, 69) in out.events and ("btn", "left", True) in out.events and ("n", True) not in keys(out),
      "if colour found -> click at the found spot (+offset); else-branch skipped")
scr2 = FakeScreen()
mgr, out, _, log = mgr_with([m5], screen=scr2)
mgr.pressed(m5["id"])
check(("n", True) in keys(out) and not any(e[0] == "btn" for e in out.events), "if colour not found -> else-branch runs")

# wait until with timeout + fallback, and success
m6 = mc.new_macro([], "Wait blue")
wu = mc.new_step("wait_until"); wu["cond"] = cond_area; wu.update(timeout_ms=120, every_ms=20)
fb = mc.new_step("key"); fb.update(key="f", hold_min=1, hold_max=1); wu["on_timeout"].append(fb)
after = mc.new_step("key"); after.update(key="g", hold_min=1, hold_max=1)
m6["steps"] += [wu, after]
mgr, out, _, log = mgr_with([m6], screen=FakeScreen())
t0 = time.monotonic(); mgr.pressed(m6["id"]); dt = time.monotonic() - t0
check(keys(out).count(("f", True)) == 1 and ("g", True) in keys(out) and 0.11 <= dt < 0.5,
      f"wait until: times out after ~{dt*1000:.0f} ms, runs the fallback, then carries on")
later = FakeScreen()
def paint():
    time.sleep(0.06)
    later.img[60:100, 110:130] = (200, 60, 30)
threading.Thread(target=paint).start()
mgr, out, _, log = mgr_with([m6], screen=later)
t0 = time.monotonic(); mgr.pressed(m6["id"]); dt = time.monotonic() - t0
check(("f", True) not in keys(out) and ("g", True) in keys(out) and dt < 0.12,
      f"wait until: carries on as soon as the colour shows ({dt*1000:.0f} ms)")
wu2 = dict(wu); wu2["stop_on_timeout"] = True
m6b = mc.new_macro([], "Wait or stop"); m6b["steps"] += [wu2, after]
mgr, out, _, log = mgr_with([m6b], screen=FakeScreen())
mgr.pressed(m6b["id"])
check(("g", True) not in keys(out), "wait until with 'stop if it times out' stops the macro")

# existing trigger as the check
class FakeModel:
    def coverage(self, img):
        return 12.0
mgr, out, _, log = mgr_with([], screen=scr, cfg={"triggers": [{"id": 1, "name": "Life", "box": [0, 0, 5, 5]}]})
mgr.conditions._models[("trigger", 1)] = (FakeModel(), [0, 0, 5, 5])
tc = mc.new_cond("trigger"); tc.update(source="trigger", ref=1, op="below", value=30)
check(mgr.conditions.evaluate(tc)[0], "existing trigger as a check: Life 12% is below 30%")

# ---------------------------------------------------------------- repeat, run another macro, stop
inner = mc.new_macro([], "Inner")
k = mc.new_step("key"); k.update(key="i", hold_min=1, hold_max=1); inner["steps"].append(k)
outer = mc.new_macro([inner], "Outer")
rep = mc.new_step("repeat"); rep.update(count=3)
run = mc.new_step("run"); run.update(macro=inner["id"])
rep["steps"].append(run)
stop = mc.new_step("stop")
never = mc.new_step("key"); never.update(key="v", hold_min=1, hold_max=1)
outer["steps"] += [rep, stop, never]
mgr, out, _, log = mgr_with([inner, outer])
mgr.pressed(outer["id"])
check(keys(out).count(("i", True)) == 3 and ("v", True) not in keys(out),
      "repeat × 3 runs another macro 3 times; 'stop this macro' ends it")
selfm = mc.new_macro([], "Self")
rs = mc.new_step("run"); selfm["steps"].append(rs)
rs.update(macro=selfm["id"])
mgr, out, _, log = mgr_with([selfm])
mgr.pressed(selfm["id"])
check(any("too many macros" in l for l in log), "a macro running itself is stopped (no endless nesting)")

# ---------------------------------------------------------------- stop-all panic
m7 = mc.new_macro([], "Holder")
d1 = mc.new_step("key"); d1.update(key="shift", action="down")
d2 = mc.new_step("click"); d2.update(action="down", button="left")
lp = mc.new_step("repeat"); lp.update(count=0)
m7["steps"] += [d1, d2, lp]
mgr, out, _, log = mgr_with([m7], threaded=True)
mgr.pressed(m7["id"]); time.sleep(0.1)
mgr.stop_all()
time.sleep(0.05)
check(not mgr.runs and not out.down_keys and not out.down_buttons and keys(out)[-1] == ("shift", False),
      "stop-all ends every macro and releases held keys and mouse buttons")

# only in game window
m8 = mc.new_macro([], "Only game")
k = mc.new_step("key"); k.update(key="o", hold_min=1, hold_max=1); m8["steps"].append(k)
m8["start"]["only_in_window"] = True
fs = FakeScreen(); fs.focused = False
mgr, out, _, log = mgr_with([m8], screen=fs)
mgr.pressed(m8["id"])
check(not keys(out), "'only in game window' macro doesn't run when another window is in front")
fs.focused = True
mgr.pressed(m8["id"])
check(("o", True) in keys(out), "...and runs when the game is in front")
m9 = mc.new_macro([], "Off"); m9["enabled"] = False
k = mc.new_step("key"); k.update(key="p", hold_min=1, hold_max=1); m9["steps"].append(k)
mgr, out, _, log = mgr_with([m9]); mgr.pressed(m9["id"])
check(not keys(out), "a switched-off macro never runs")

# ---------------------------------------------------------------- recording -> steps
T = 100.0
ev = [("key", "q", False, T - 1),                                   # release from before recording: dropped
      ("key", "shift", True, T), ("key", "e", True, T + 0.05), ("key", "e", False, T + 0.10), ("key", "shift", False, T + 0.12),
      ("btn", "left", True, 300, 200, T + 0.5), ("btn", "left", False, 300, 200, T + 0.56),
      ("wheel", -1, False, 300, 200, T + 0.8), ("wheel", -1, False, 300, 200, T + 0.81),
      ("move", 310, 210, T + 0.9),
      ("key", "w", True, T + 1.0), ("btn", "right", True, 320, 220, T + 1.2), ("btn", "right", False, 330, 240, T + 1.4),
      ("key", "w", False, T + 1.5), ("key", "f10", True, T + 2.0), ("key", "f10", False, T + 2.05)]
st = mc.events_to_steps(ev, origin=(100, 50), ignore_keys=("f10",))
desc = [mc.describe_step(x) for x in st]
types = [x["type"] for x in st]
check(st[0]["type"] == "key" and st[0]["key"] == "shift+e" and st[0]["action"] == "tap",
      "recording: Shift held around E becomes one 'press Shift+E'")
clk = next(x for x in st if x["type"] == "click")
check(clk["action"] == "click" and clk["pos"] == {"mode": "window", "x": 200, "y": 150},
      "recording: a click is saved where it happened, relative to the game window")
scrolls = [x for x in st if x["type"] == "scroll"]
check(len(scrolls) == 1 and scrolls[0]["amount"] == -2, "recording: quick scroll notches merge into one step")
check("move" not in types, "recording: mouse path left out by default")
check([x.get("action") for x in st if x["type"] == "click"][1:] == ["down", "up"],
      "recording: a drag (moved between down and up) stays as hold + release")
check(not any(x.get("key") == "f10" for x in st), "recording: the stop-recording key isn't recorded")
waits = [x for x in st if x["type"] == "wait"]
check(waits and all(x["min_ms"] == x["max_ms"] for x in waits) and any(x["min_ms"] == 450 for x in waits),
      "recording: real gaps become waits (Shift+E ... click keeps its real 0.45 s gap)")
st2 = mc.events_to_steps(ev, origin=None, moves=True, ignore_keys=("f10",))
check(any(x["type"] == "move" for x in st2) and next(x for x in st2 if x["type"] == "click")["pos"]["mode"] == "screen",
      "recording: mouse path included when chosen; screen positions when there's no game window")
check(all(isinstance(d, str) and d for d in desc), "every recorded step has a readable description")

# ---------------------------------------------------------------- hotkey bookkeeping
mm = mc.new_macro([], "M"); mm["start"]["key"] = "Mouse4"
check(mc.start_key(mm) == "mouse4" and mc.needs_hook(mm), "a mouse-button hotkey needs the hook")
mm["start"]["key"] = "Ctrl+F2"; mm["start"]["block"] = True
check(mc.start_key(mm) == "ctrl+f2" and not mc.needs_hook(mm), "a blocked keyboard hotkey uses Windows' hotkeys (no hook)")
mm["start"]["block"] = False
check(mc.needs_hook(mm), "a key the game should still get needs the hook")
router = mc.HotkeyRouter(mc.MacroManager(mc.Output(), FakeScreen(), {"macros": [mm]}, threaded=False))
router.update([mm])
check(router.hook_map == {"ctrl+f2": mm["id"]} and not router.reg_map, "router puts pass-through keys on the hook")

# ---------------------------------------------------------------- helpers
check(mc.hex_to_bgr("#3A6FD8") == [0xD8, 0x6F, 0x3A] and mc.bgr_to_hex([0xD8, 0x6F, 0x3A]) == "#3A6FD8",
      "hex colours convert both ways")
cl2 = mc.clone_steps([iff])
check(cl2[0]["id"] != iff["id"] and cl2[0]["then"][0]["id"] != iff["then"][0]["id"], "copied steps get new ids")

# ---------------------------------------------------------------- themes: every theme has every colour/font name
import themes
missing = {k: [n for n in themes.NAMES if n not in t] for k, t in themes.THEMES.items()}
check(all(not v for v in missing.values()) and len(themes.THEMES) == 5, f"all 5 themes define every name {missing}")

# ---------------------------------------------------------------- new hotkeys never take a key already in use
import daniels_assignment as core_
st_ = core_.get_settings({"settings": {"hotkey_town": "f10"}})
vals_ = [st_[k] for k in core_.HOTKEY_NAMES]
check(len(set(vals_)) == len(vals_) and st_["hotkey_town"] == "f10", f"new hotkeys skip keys already used {vals_}")

# ---------------------------------------------------------------- the record hotkey itself is not recorded
ev_ = [("key", "ctrl", True, 0.0), ("key", "c", True, 0.05), ("key", "c", False, 0.1), ("key", "ctrl", False, 0.15),
       ("key", "ctrl", True, 1.0), ("key", "f11", True, 1.05)]
out_ = mc.strip_stop_combo(ev_, "ctrl+f11")
check([e[1:3] for e in out_] == [("ctrl", True), ("c", True), ("c", False), ("ctrl", False)],
      f"Ctrl+F11 stop key removed, earlier Ctrl+C kept {[e[1:3] for e in out_]}")
check([e[1:3] for e in mc.strip_stop_combo([("key", "q", True, 0), ("key", "q", False, 0.1), ("key", "f11", True, 1)], "f11")]
      == [("q", True), ("q", False)], "F11 stop key removed")
check(len(mc.strip_stop_combo(ev_[:4], "f11")) == 4, "nothing removed when the stop key wasn't pressed (stopped by button)")
nl_ = mc.Output(); nl_.char("\n")
check(nl_.events == [("char", "\n")], "text: newline passes through the output")

# ---------------------------------------------------------------- 2.0.0 tester findings (each was a real bug)
def mk_(name, typ, steps, **st):
    m = mc.new_macro([], name); m["start"]["type"] = typ; m["start"].update(st); m["steps"] = steps; return m
def key_(k, action="tap", h=20):
    s = mc.new_step("key"); s.update(key=k, action=action, hold_min=h, hold_max=h); return s

# stopped in the middle of a tap / click: nothing stays held down
tq = mk_("TapQ", "toggle", [key_("q", h=500)])
mgr, out, scr, log = mgr_with([tq], threaded=True)
mgr.pressed(tq["id"]); time.sleep(0.1); mgr.pressed(tq["id"]); time.sleep(0.15)
check(not out.down_keys and not mgr.running(tq["id"]), f"toggled off mid-tap: key let go {out.down_keys}")
ck = mc.new_step("click"); ck.update(button="left", pos={"mode": "cursor"})
auto = mk_("Clicker", "toggle", [ck])
stuck = 0
for i in range(10):
    mgr, out, scr, log = mgr_with([auto], threaded=True)
    mgr.pressed(auto["id"]); time.sleep(0.03 + 0.011 * i); mgr.pressed(auto["id"]); time.sleep(0.12)
    stuck += bool(out.down_buttons)
check(stuck == 0, f"autoclicker toggled off at random moments: button never left down ({stuck}/10)")

# restart never blocks the hotkey thread
rs = mk_("Restart", "press", [key_("e", h=300)])
mgr, out, scr, log = mgr_with([rs], threaded=True)
mgr.pressed(rs["id"]); time.sleep(0.05)
t0 = time.monotonic(); mgr.pressed(rs["id"]); dt = time.monotonic() - t0
time.sleep(0.5)
check(dt < 0.05 and not out.down_keys, f"restart returns at once ({dt*1000:.0f} ms) and leaves nothing held")

# a looping macro that does nothing doesn't spin
sk = mc.new_step("click"); sk.update(pos={"mode": "found"})
spin = mk_("Spin", "toggle", [sk])
mgr, out, scr, log = mgr_with([spin], threaded=True)
n_steps = [0]
mgr.step_listener = lambda r, st: n_steps.__setitem__(0, n_steps[0] + 1)
mgr.pressed(spin["id"]); time.sleep(0.5); mgr.stop_all()
check(n_steps[0] < 80 and len([l for l in log if "skipped" in l]) == 1,
      f"loop with nothing to do: {n_steps[0]} passes in 0.5 s, skip message once")

# a macro that starts itself (don't wait) / A starts B starts A: no endless restarts, stop-all works
selfr = mk_("Self", "press", [])
rr = mc.new_step("run"); rr.update(macro=selfr["id"], wait=False); selfr["steps"] = [key_("a", h=5), rr]
ma = mk_("A", "press", []); mb = mk_("B", "press", [])
ra = mc.new_step("run"); ra.update(macro=mb["id"], wait=False); ma["steps"] = [key_("a", h=5), ra]
rb = mc.new_step("run"); rb.update(macro=ma["id"], wait=False); mb["steps"] = [key_("b", h=5), rb]
mgr, out, scr, log = mgr_with([selfr, ma, mb], threaded=True)
mgr.pressed(selfr["id"]); mgr.pressed(ma["id"]); time.sleep(0.4)
starts = len([l for l in log if l.startswith("▶")])
err = None
try:
    mgr.stop_all()
except Exception as e:
    err = e
check(starts <= 4 and err is None and not mgr.runs, f"self/loop-starting macros stop after one round ({starts} starts)")

# keys still held when a macro ends by an error / Stop step are let go
hw = mk_("HoldW", "press", [key_("w", "down"), mc.new_step("stop")])
mgr, out, scr, log = mgr_with([hw])
mgr.pressed(hw["id"])
check(not out.down_keys, "'Hold W' then 'Stop this macro': W is let go")

# 'click at found' after a failed search doesn't use an old spot
scr2 = FakeScreen(); scr2.img[60:70, 200:210] = (0, 0, 255)
cond_ = mc.new_cond("find"); cond_.update(box=[90, 0, 30, 30], colours=[[0, 0, 255]], min_pixels=3)
iff = mc.new_step("if"); iff["cond"] = cond_
cl = mc.new_step("click"); cl.update(pos={"mode": "found"})
fm = mk_("Found", "press", [iff, cl])
mgr, out, scr, log = mgr_with([fm], screen=scr2)
mgr.pressed(fm["id"])
first = [e for e in out.events if e[0] == "move"]
scr2.img[:] = 0; out.events.clear(); mgr.pressed(fm["id"])
check(first and not [e for e in out.events if e[0] == "move"], "colour gone: 'click at found' is skipped, not the old spot")

# only-when-in-front: a running toggle can still be turned off from another window
ow = mk_("OnlyWin", "toggle", [key_("z", h=5)], only_in_window=True)
scr3 = FakeScreen()
mgr, out, scr, log = mgr_with([ow], screen=scr3, threaded=True)
mgr.pressed(ow["id"]); time.sleep(0.05); scr3.focused = False; mgr.pressed(ow["id"]); time.sleep(0.1)
check(not mgr.running(ow["id"]), "toggle with 'only in front' turns off even when the game isn't in front")

# start type edited while the key is held: release still ends it
hm = mk_("Held", "hold", [key_("x", h=5)])
mgr, out, scr, log = mgr_with([hm], threaded=True)
mgr.pressed(hm["id"]); time.sleep(0.05); hm["start"]["type"] = "press"; mgr.released(hm["id"]); time.sleep(0.1)
check(not mgr.running(hm["id"]), "hold macro edited while held: letting go still stops it")

# a macro that presses its own start key goes through the hook (Windows' hotkeys would swallow its presses)
own = mk_("Own", "toggle", [key_("f", h=5)], key="f")
check(mc.needs_hook(own) and not mc.needs_hook(mk_("Other", "toggle", [key_("g", h=5)], key="f")),
      "macro sending its own start key uses the hook; others keep Windows hotkeys")
txt_out = mc.Output(); txt_out.char("h")
check(txt_out.sent_recently("h"), "typed text counts as the app's own presses")

# recording: still held at the end gets a release; merged scroll keeps its time
ev2 = [("key", "w", True, 0.0), ("key", "q", True, 0.1), ("key", "q", False, 0.15)]
st2 = mc.events_to_steps(ev2)
check(any(s_["type"] == "key" and s_["key"] == "w" and s_.get("action") == "up" for s_ in st2),
      f"key still held when recording stopped is let go at the end {[mc.describe_step(x) for x in st2]}")
ev3 = [("wheel", -1, False, 0, 0, 0.0), ("wheel", -1, False, 0, 0, 0.1), ("wheel", -1, False, 0, 0, 0.2),
       ("key", "q", True, 0.5), ("key", "q", False, 0.55)]
st3 = mc.events_to_steps(ev3)
waits = sum(x["min_ms"] for x in st3 if x["type"] == "wait")
check(abs(waits - 500) < 2, f"merged scroll notches keep the total time ({waits} ms of 500)")

# ids never repeat between sessions
check(mc.new_id() > 1_600_000_000_000, "ids are based on the full time (no repeats every 16 minutes)")

# ---------------------------------------------------------------- 2.1.0 watches run on their own
import daniels_assignment as core2
clock_ = [0.0]
pressed_ = []
hold_ = [""]
trig_ = {"id": 1, "name": "Life", "key": "q", "fire_below": 20, "rearm_above": 50, "repeat": True,
         "repeat_min_ms": 200, "repeat_max_ms": 200, "enabled": True}
val_ = [100.0]
blank_ = {sl: core2.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=0.0, calibrated=False) for sl in range(1, 6)}
wc = core2.FlaskController(lambda: dict(blank_), lambda s: False, clock=lambda: clock_[0], sleep=lambda t: None,
                           log=lambda m: None, settings=core2.get_settings({}), triggers=[trig_],
                           read_triggers=lambda: {1: val_[0]}, press_key=lambda k: pressed_.append(k) or True,
                           kinds={sl: "off" for sl in range(1, 6)}, external_hold=lambda: hold_[0])
def step_(secs):
    end = clock_[0] + secs
    while clock_[0] < end:
        wc.poll(); wc._fire_due(); clock_[0] += 0.05
step_(1)
check(not pressed_, "watch: colour showing -> nothing pressed")
val_[0] = 10; step_(1.2)
n_ = len(pressed_)
check(n_ >= 3 and set(pressed_) == {"q"}, f"watch on its own (no flasks): gone -> presses Q repeatedly ({n_})")
hold_[0] = "paused (F8)"; before_ = len(pressed_); step_(1)
check(len(pressed_) == before_ and wc.hold_reason == "paused (F8)", "watch held by F8 pause / town mode (Dan's choice)")
hold_[0] = ""; step_(0.6)
check(len(pressed_) > before_, "watch presses again when the hold ends")
val_[0] = 80; before_ = len(pressed_); step_(1)
check(len(pressed_) == before_, "watch: colour back -> stops pressing")
wcfg_ = core2.watch_only_cfg({"slots": [{"slot": 1, "box": [1, 2, 3, 4], "bar_box": [1, 1, 1, 1], "globe": {"box": [1]}}],
                              "triggers": [trig_]})
check(wcfg_["slots"][0]["box"] is None and wcfg_["slots"][0]["globe"] is None and wcfg_["triggers"] == [trig_],
      "watch-only config: flasks switched off, watches kept")
st_w = core2.get_settings({"settings": {}})
check(st_w["hotkey_watches"] == "" and st_w["watch_follow_pause"] and st_w["watch_follow_town"],
      "watches: no hotkey by default; pause + town mode hold them unless Dan turns it off")

# ---------------------------------------------------------------- 2.2.0 picture anywhere in an area
rs_ = np.random.RandomState(7)
icon_ = rs_.randint(0, 255, (24, 30, 3)).astype(np.uint8)          # a detailed little 'icon'
cv2.circle(icon_, (15, 12), 8, (40, 220, 250), -1)
bg_ = (rs_.randint(0, 60, (200, 300, 3))).astype(np.uint8)          # dark noisy background
def place_(img, pic, x, y):
    out = img.copy(); out[y:y + pic.shape[0], x:x + pic.shape[1]] = pic; return out
scene_ = place_(bg_, icon_, 170, 90)
sc_, at_ = mc.find_picture(scene_, icon_)
check(sc_ > 99 and at_ == (170 + 15, 90 + 12), f"picture: exact copy found wherever it is ({sc_:.0f}% at {at_})")
near_ = icon_.astype(np.int16) + 25                                 # brighter ...
near_[3:6, 4:9] = 0                                                 # ... a few changed pixels ...
near_ += rs_.randint(-12, 12, near_.shape)                          # ... and noise
near_ = np.clip(near_, 0, 255).astype(np.uint8)
sc2_, at2_ = mc.find_picture(place_(bg_, near_, 40, 150), icon_)
check(sc2_ >= 85 and at2_ == (40 + 15, 150 + 12), f"picture: nearly-the-same picture still found ({sc2_:.0f}%)")
sc3_, _ = mc.find_picture(bg_, icon_)
check(sc3_ < 60, f"picture: not on screen -> low score ({sc3_:.0f}%)")
tint_ = np.clip(icon_.astype(np.int16) * np.array([0.6, 1.0, 1.3]), 0, 255).astype(np.uint8)
sc4_, _ = mc.find_picture(place_(bg_, tint_, 100, 60), icon_, shape_only=True)
check(sc4_ >= 85, f"picture: shape only ignores a colour tint ({sc4_:.0f}%)")
big_ = cv2.resize(icon_, None, fx=1.1, fy=1.1, interpolation=cv2.INTER_LINEAR)
sc5a_, _ = mc.find_picture(place_(bg_, big_, 60, 40), icon_)
sc5b_, at5_ = mc.find_picture(place_(bg_, big_, 60, 40), icon_, sizes=True)
check(sc5b_ > sc5a_ and sc5b_ >= 85, f"picture: 'slightly bigger / smaller' finds a 110% copy ({sc5a_:.0f}% -> {sc5b_:.0f}%)")
check(mc.picture_detail(np.full((10, 10, 3), 90, np.uint8)) < 1 and mc.picture_detail(icon_) > 20,
      "picture: a flat colour is refused as a picture")

# the check itself (saved picture, window coordinates, found spot in screen coordinates)
pic_name_ = mc.save_picture(icon_)
scr_p = FakeScreen()
scr_p.img[:] = 20
cond_p = mc.new_cond("image"); cond_p.update(box=[0, 0, 250, 200], pic=pic_name_)
conds_ = mc.Conditions(scr_p, {})
ok0_, f0_ = conds_.evaluate(cond_p)
scr_p.img[50 + 70:50 + 70 + 24, 100 + 120:100 + 120 + 30] = near_  # window (100,50) + (120,70)
ok1_, f1_ = conds_.evaluate(cond_p)
check(not ok0_ and ok1_ and f1_ == (100 + 120 + 15, 50 + 70 + 12), f"picture check: false, then true where it appeared {f1_}")

# 'When a check becomes true': starts by itself, once per appearance, and can click where it was found
clk_ = mc.new_step("click"); clk_.update(button="left", pos={"mode": "found"})
auto_m = mc.new_macro([], "Auto"); auto_m["start"].update(type="when", cond=cond_p, every_ms=100, rearm=True)
auto_m["steps"] = [clk_]
scr_a = FakeScreen(); scr_a.img[:] = 20
mgr, out, scr, log = mgr_with([auto_m], screen=scr_a)
t_ = [0.0]
def tick_(n=1):
    for _ in range(n):
        mgr.auto_check(t_[0]); t_[0] += 0.1
tick_(3)
check(not [e for e in out.events if e[0] == "btn"], "auto start: nothing while the picture isn't there")
scr_a.img[50 + 30:50 + 30 + 24, 100 + 40:100 + 40 + 30] = icon_
tick_(1)
moves_ = [e for e in out.events if e[0] == "move"]
check(len([e for e in out.events if e[0] == "btn" and e[2]]) == 1 and moves_ and moves_[-1][1:3] == (100 + 40 + 15, 50 + 30 + 12),
      f"auto start: picture appeared -> ran once and clicked where it was found {moves_[-1][1:3] if moves_ else None}")
tick_(5)
check(len([e for e in out.events if e[0] == "btn" and e[2]]) == 1, "auto start: not again while it stays on screen")
scr_a.img[:] = 20; tick_(2)
scr_a.img[50 + 100:50 + 124, 100 + 10:100 + 40] = icon_; tick_(1)
check(len([e for e in out.events if e[0] == "btn" and e[2]]) == 2, "auto start: gone and back -> runs again")
auto_m["start"]["rearm"] = False; tick_(3)
check(len([e for e in out.events if e[0] == "btn" and e[2]]) >= 4, "auto start: with 'only again after it's gone' off, repeats while it's there")
mgr.enabled = False; n_ = len(out.events); tick_(3)
check(len(out.events) == n_, "auto start: Macros OFF -> no automatic starts")
check(not mc.needs_hook(auto_m) and "when" in mc.NO_KEY_STARTS, "auto start: no hotkey / hook needed")

# ---------------------------------------------------------------- 2.2.1 'only when the globe is low' + duration
import daniels_assignment as core3
ck_ = [0.0]; pr_ = []; gl_ = [100.0]
def rd_():
    out = {sl: core3.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=0.0, calibrated=False) for sl in range(1, 6)}
    r2 = core3.SlotReading(True, True, False, 1.0, 1.0, None, 1.0, match=1.0)     # flask 2 FULL
    r2.globe = gl_[0]
    out[2] = r2
    return out
opts_ = core3.slot_options({"slots": [{"slot": 2, "globe": {"box": [1, 1, 1, 1], "below": 50, "again_ms": 4000,
                                                                 "again_max_ms": 4000, "only": True}}]})
gc = core3.FlaskController(rd_, lambda s: pr_.append((s, ck_[0])) or True, clock=lambda: ck_[0], sleep=lambda t: None,
                           log=lambda m: None, settings=dict(core3.get_settings({}), delay_min_ms=0, delay_max_ms=0),
                           kinds={1: "off", 2: "mana", 3: "off", 4: "off", 5: "off"}, slot_opts=opts_)
gc.belt_min_flasks = 1
def run_(secs):
    end = ck_[0] + secs
    while ck_[0] < end:
        gc.poll(); gc._fire_due(); ck_[0] += 0.05
run_(3)
check(not pr_, "globe only: flask FULL but mana 100% -> not pressed (its 'when full' rule is off)")
gl_[0] = 40; run_(0.5)
check(len(pr_) == 1, f"globe only: mana below 50% -> pressed ({len(pr_)})")
run_(3)
check(len(pr_) == 1, "globe only: still low, but the 4 s duration hasn't passed -> waits")
run_(1.2)
check(len(pr_) == 2 and abs(pr_[1][1] - pr_[0][1] - 4.0) < 0.2, f"globe only: still low after 4 s -> pressed again ({pr_[1][1] - pr_[0][1]:.2f} s later)" if len(pr_) > 1 else "globe only: pressed again after 4 s")
gl_[0] = 80; run_(1); gl_[0] = 40; run_(1)
check(len(pr_) == 2, "globe only: mana back up and down again within the duration -> no early press")

# ---------------------------------------------------------------- 2.3.0 import / export setup text
import json as json_
import setup_io as sio
base_ = {"settings": {"hotkey_town": "f10"}, "slots": [{"slot": i, "box": [1, 1, 5, 5] if i > 2 else None,
                                                    "kind": core2.SLOT_KINDS[i]} for i in range(1, 6)],
         "triggers": [{"id": 1, "name": "Mana", "key": "2", "fire_below": 60, "rearm_above": 61, "repeat": False,
                       "repeat_min_ms": 200, "repeat_max_ms": 600, "box": [1, 1, 2, 2], "running": True}],
         "macros": [], "profiles": [{"id": "p1", "name": "PoE"}], "active_profile": "p1"}
ex_ = sio.export_setup(base_)
round_, ch0_, _ = sio.apply_setup(base_, sio.parse(json_.dumps(ex_)))
same_ = all(a.get("kind") == b.get("kind") and a.get("box") == b.get("box") for a, b in zip(base_["slots"], round_["slots"]))
check(same_ and [t["name"] for t in round_["triggers"]] == ["Mana"] and core2.get_settings(round_) == core2.get_settings(base_),
      "export -> import of the same setup changes nothing")
txt_ = """```json
{"format": "daniels-macro-recorder", "version": 1,
 "settings": {"checks_per_second": 5},
 "flasks": [{"slot": 2, "role": "Mana", "globe": {"below": 50, "again_s": 4.5, "again_max_s": 4.5, "only": true}}],
 "watches": [{"name": "Mana", "running": false}, {"name": "Rage", "key": "r", "start_below": 30, "stop_above": 60}],
 "macros": [{"name": "Spam Q", "start": {"type": "hold", "key": "mouse4"},
             "steps": [{"type": "key", "key": "q"}, {"type": "wait", "min_ms": 50, "max_ms": 50}]}]}
```"""
new_, ch_, notes_ = sio.apply_setup(base_, sio.parse(txt_))
s2_ = next(x for x in new_["slots"] if x["slot"] == 2)
check(core2.get_settings(new_)["checks_per_second"] == 5 and s2_["globe"]["below"] == 50 and s2_["globe"]["again_ms"] == 4500
      and s2_["globe"]["only"] and s2_.get("box") is None, "import: settings + flask 2 globe-only numbers (calibration untouched)")
check(any("isn't linked to a globe yet" in n for n in notes_), "import: says when a flask still needs its globe linked")
mana_ = next(t for t in new_["triggers"] if t["name"] == "Mana"); rage_ = next(t for t in new_["triggers"] if t["name"] == "Rage")
check(mana_["running"] is False and mana_["box"] == [1, 1, 2, 2] and rage_["key"] == "r" and not rage_.get("running"),
      "import: watch matched by name (box kept), new watch added stopped")
sq_ = next(m for m in new_["macros"] if m["name"] == "Spam Q")
check(sq_["start"]["type"] == "hold" and sq_["start"]["key"] == "mouse4" and [x["type"] for x in sq_["steps"]] == ["key", "wait"]
      and all("id" in x for x in sq_["steps"]), "import: macro built with proper ids and defaults")
check(base_["slots"][1].get("globe") is None and len(base_["triggers"]) == 1, "import: the original config isn't touched until applied")
for bad_, why_ in (('{"settings": {"checks_per_secnd": 5}}', "Unknown setting"), ('{"flasks": [{"slot": 9}]}', "no flask"),
                   ('{"flasks": [{"slot": 2, "role": "potion"}]}', "role must be"), ('{not json', "isn't valid"),
                   ('{"watches": [{"name": "X", "start_below": 70, "stop_above": 50}]}', "stop_above must be higher")):
    try:
        sio.apply_setup(base_, sio.parse(bad_)); got_ = "accepted"
    except ValueError as e:
        got_ = str(e)
    check(why_ in got_, f"import refuses a mistake with a clear message: {got_[:70]}")

print()
if FAILS:
    print(f"{len(FAILS)} MACRO CHECK(S) FAILED")
    sys.exit(1)
print("ALL MACRO CHECKS PASSED")
