"""Offline checks for Daniels Assignment using the user's screenshot."""
import random, shutil, sys
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import daniels_assignment as da

shutil.rmtree(da.DATA_DIR, ignore_errors=True)
src = cv2.imread(sys.argv[1] if len(sys.argv) > 1 else "flasks.png")
# pad below so there is room for timer bars, like the real UI
img = cv2.copyMakeBorder(src, 0, 40, 0, 0, cv2.BORDER_CONSTANT, value=(5, 5, 5))
boxes = {1: [8, 8, 50, 118], 2: [68, 12, 52, 112], 3: [126, 4, 58, 124],
         4: [188, 4, 58, 124], 5: [248, 4, 58, 124]}
bars = {s: [boxes[s][0], 141 + 6, boxes[s][2], 16] for s in (3, 4, 5)}

cfg = da.default_config()
points = {1: (33, 80), 2: (93, 85), 3: (140, 95), 4: (202, 95), 5: (262, 95)}
print("\n".join(da.calibrate_from_image(img, cfg, boxes, bars, points)))
cfg = da.load_config()

def read(image):
    return da.FlaskReader(cfg, frame_source=lambda: image).read()

def show(tag, r):
    print(f"{tag:<34}", "  ".join(f"{k}:{'--' if not v.visible else ('FULL' if v.full else 'not')}"
                                 f"{'+RUN' if v.active else ''}({v.fill:.0%})" for k, v in r.items()))
    return r

# 1. all full
r = show("all full", read(img))
assert all(v.full and v.visible and not v.active for v in r.values())

# 2. drain life to ~70% and quicksilver 4 to ~50% (paint dark glass over the top)
d = img.copy()
m1 = da.model_for(cfg['slots'][0])
x, y, w, h = boxes[1]; cut = m1.top + int(0.3 * (m1.bottom - m1.top))
d[y:y + cut, x:x + w][m1.mask[:cut]] = (40, 38, 36)
m4 = da.model_for(cfg['slots'][3])
x, y, w, h = boxes[4]; cut = m4.top + int(0.5 * (m4.bottom - m4.top))
d[y:y + cut, x:x + w][m4.mask[:cut]] = (40, 38, 36)
r = show("life 70%, qs4 50%", read(d))
assert not r[1].full and r[2].full and not r[4].full and r[3].full

# 3. timer bars (partial lengths like the user's screenshot)
b = d.copy()
for s, length in ((4, 17), (5, 40)):
    bx, by, bw, bh = bars[s]
    cv2.rectangle(b, (bx + 2, by + 4), (bx + 2 + length, by + 11), (153, 215, 249), -1)
cv2.rectangle(b, (bars[3][0] + 2, bars[3][1] + 4), (bars[3][0] + 4, bars[3][1] + 11), (153, 215, 249), -1)  # nearly expired
r = show("bars on 3 (tiny), 4, 5", read(b))
assert r[3].active and r[4].active and r[5].active and not r[1].active

fr = da.FlaskReader(cfg, frame_source=lambda: b)
cv2.imwrite(str(da.DATA_DIR / "test_panel.png"), da.render_panel(cfg, fr, fr.read()))

# 4. belt hidden (loading screen)
hidden = np.full_like(img, 12)
r = show("loading screen", read(hidden))
assert not any(v.visible for v in r.values())

# 5. recalibrate slot 1 with a bigger box (new, larger life flask art)
big = cv2.copyMakeBorder(img, 0, 0, 0, 0, cv2.BORDER_REPLICATE)
lines = da.calibrate_from_image(big, cfg, {1: [4, 2, 58, 128]}, {}, {1: (33, 80)})
print("\n".join(l for l in lines if "Slot 1" in l or "slot 1" in l))
cfg = da.load_config()
r = show("after slot 1 recalibrated bigger", read(big))
assert r[1].full


# 6. controller: town mode + quicksilver rotation, with a simulated UI
class Sim:
    def __init__(s): s.t = 0.0; s.town = False; s.full = {k: True for k in range(1, 6)}; s.active_until = {k: 0 for k in range(1, 6)}; s.hidden_until = 0; s.refill_at = {}
    def now(s): return s.t
    def sleep(s, dt): s.t += dt
    def read(s):
        for k, t in list(s.refill_at.items()):
            if s.t >= t: s.full[k] = True; del s.refill_at[k]
        vis = s.t >= s.hidden_until
        return {k: da.SlotReading(vis, s.full[k] and vis, s.t < s.active_until[k] and vis, 1.0, 1.0) for k in range(1, 6)}
    def press(s, k):
        s.presses.append((round(s.t, 3), k))
        if s.town: return True          # key sent, flask does nothing
        s.full[k] = False; s.refill_at[k] = s.t + (8 if k >= 3 else 3)
        if k >= 3: s.active_until[k] = s.t + 4
        return True

sim = Sim(); sim.presses = []
logs = []
ctl = da.FlaskController(sim.read, sim.press, clock=sim.now, sleep=sim.sleep, rng=random.Random(2), log=logs.append)
ctl.run(12)
qs = [p for p in sim.presses if p[1] >= 3]
assert all(b[0] - a[0] >= 4 for a, b in zip(qs, qs[1:])), qs
delays = [float(l.split("in ")[1].split(" ms")[0]) for l in logs if "press in" in l]
assert all(150 <= d <= 300 for d in delays), delays
print(f"\nfield: {len(sim.presses)} presses, quicksilver presses at {[p[0] for p in qs]}, delays {min(delays):.0f}-{max(delays):.0f} ms")

# enter town: flasks refill and stop working
sim.town = True
for k in range(1, 6): sim.full[k] = True; sim.active_until[k] = 0
sim.refill_at.clear()
n0 = len(sim.presses)
ctl.run(10)
print("town:", [l for l in logs if "TOWN" in l], f"presses in town: {len(sim.presses) - n0}")
assert ctl.town_mode and len(sim.presses) - n0 <= 8   # two quicksilver tries, plus life/mana retries

# leave town via loading screen
sim.town = False; sim.hidden_until = sim.t + 2
ctl.run(6)
print("after area change:", [l for l in logs if "TOWN MODE OFF" in l], f"town_mode={ctl.town_mode}")
assert not ctl.town_mode and len(sim.presses) > n0 + 3


# 7. settings: validation, custom keys/timing reach the controller and key sender
st = da.get_settings({})
assert st["keys"]["3"] == "3" and not da.validate_settings(st)
bad = da.get_settings({"settings": {"keys": {"1": "1", "2": "1"}, "delay_min_ms": 400, "delay_max_ms": 100}})
errs = da.validate_settings(bad)
assert any("different key" in e for e in errs) and any("min must be" in e for e in errs), errs
custom = da.get_settings({"settings": {"delay_min_ms": 200, "delay_max_ms": 250, "fails_for_town": 3}})
c = da.FlaskController(lambda: None, lambda s: True, settings=custom)
assert c.delay_range == (0.2, 0.25) and c.fails_for_town == 3
town_events = []
c.on_town = town_events.append
c.enter_town("x"); c.leave_town("y")
assert town_events == [True, False]

# 8. resize: reader reports nothing (so nothing is pressed) when the window size changed
class Loc:
    size = (322, 181)
    def client_size(self): return self.size
    def origin(self): return (0, 0)
class Grab:
    def grab(self, l, t, w, h): return img[t:t + h, l:l + w]
cfg2 = da.load_config(); cfg2["window_size"] = [322, 181]
loc = Loc(); rd = da.FlaskReader(cfg2, loc, Grab())
assert rd.read() is not None and rd.size_mismatch is None
loc.size = (400, 220)
assert rd.read() is None and rd.size_mismatch == ((400, 220), (322, 181))
print("settings / resize / town-alert checks passed")

# 9. liquid with uneven colour: one click should cover most of each flask's liquid
cfg3 = da.default_config()
da.calibrate_from_image(img, cfg3, boxes, bars, points)
cfg3 = da.load_config()
shares = {s["slot"]: da.model_for(s).liquid_share for s in cfg3["slots"]}
print("liquid share per flask:", {k: f"{v:.0%}" for k, v in shares.items()})
assert all(v >= 0.12 for v in shares.values()), shares
# small brightness noise (rendering differences) must not flip FULL off
rng = np.random.default_rng(0)
noisy = np.clip(img.astype(int) + rng.integers(-12, 13, img.shape), 0, 255).astype(np.uint8)
r = da.FlaskReader(cfg3, frame_source=lambda: noisy).read()
assert all(v.full for v in r.values()), {k: v.top_match for k, v in r.items()}
# a quicksilver drained to half must read NOT FULL even though its liquid is shaded
d2 = img.copy()
m3 = da.model_for(da.slot_cfg(cfg3, 3)); x, y, w, h = boxes[3]
cut = m3.top + int(0.5 * (m3.bottom - m3.top))
glass = img[y + 2:y + 6, x + 2:x + 6].reshape(-1, 3).mean(0).astype(np.uint8)
d2[y:y + cut, x:x + w][m3.mask[:cut]] = glass
r = da.FlaskReader(cfg3, frame_source=lambda: d2).read()
assert not r[3].full and r[4].full, (r[3], r[4])
print("uneven-colour liquid checks passed")
print("ALL CHECKS PASSED")

# 10. shimmering liquid: hue jitter, brightness changes and moved texture inside the
#     liquid must still read FULL; drained must not
cfg4 = da.load_config()
rng = np.random.default_rng(1)
sh = img.copy()
hsv = cv2.cvtColor(sh, cv2.COLOR_BGR2HSV).astype(int)
for slot in range(1, 6):
    sc = da.slot_cfg(cfg4, slot); m = da.model_for(sc); x, y, w, h = sc["box"]
    sub = hsv[y:y + h, x:x + w]
    moved = np.roll(sub, 2, axis=1)                                   # texture moves 2 px...
    inside = m.mask & np.roll(m.mask, 2, axis=1)                      # ...within the liquid
    sub[inside] = moved[inside]
    sub[..., 0][m.mask] = (sub[..., 0][m.mask] + rng.integers(-4, 5, m.mask.sum())) % 180
    sub[..., 2][m.mask] = np.clip(sub[..., 2][m.mask] * rng.uniform(0.8, 1.15, m.mask.sum()), 0, 255)
sh = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
r = da.FlaskReader(cfg4, frame_source=lambda: sh).read()
assert all(v.full for v in r.values()), {k: round(v.top_match, 2) for k, v in r.items()}
print("shimmer: all FULL", {k: f"{v.top_match:.0%}" for k, v in r.items()})

# 11. finding quicksilvers 4 and 5 from flask 3
found = da.find_similar(img, boxes[3], count=2)
assert len(found) == 2 and abs(found[0][0] - boxes[4][0]) <= 2 and abs(found[1][0] - boxes[5][0]) <= 2, found
print("auto-find:", found)

# 12. pick modes: 'shape' keeps out the cork/arch; 'box' takes every match in the box
ref1 = img[boxes[1][1]:boxes[1][1] + boxes[1][3], boxes[1][0]:boxes[1][0] + boxes[1][2]]
p1 = [(33 - boxes[1][0], 80 - boxes[1][1])]
shape = da.liquid_selection(ref1, p1, 55, "shape"); anywhere = da.liquid_selection(ref1, p1, 55, "box")
assert anywhere.sum() >= shape.sum() > 0
assert not shape[:25].any(), "shape mode picked something in the cork/neck area"
ref3 = img[boxes[3][1]:boxes[3][1] + boxes[3][3], boxes[3][0]:boxes[3][0] + boxes[3][2]]
q = da.liquid_selection(ref3, [(140 - boxes[3][0], 95 - boxes[3][1])], 55, "shape")
rows = np.nonzero(q.any(1))[0]
assert rows.min() < 50 and rows.max() > 95, (rows.min(), rows.max())   # above AND below the wings
print("pick modes ok; quicksilver liquid rows", rows.min(), "-", rows.max())
print("ALL CHECKS PASSED")

# 13. auto-detection: colour detection finds all five, boxes contain the right flasks
for path in [sys.argv[1] if len(sys.argv) > 1 else "flasks.png"]:
    raw = cv2.imread(path)
    det = da.auto_detect(raw, da.default_config())
    assert sorted(det) == [1, 2, 3, 4, 5], det.keys()
    for s_, (bx, by, bw, bh) in boxes.items():
        dx, dy, dw, dh = det[s_]["box"]
        cx = dx + dw / 2
        assert bx <= cx <= bx + bw, (s_, det[s_]["box"], boxes[s_])          # centred on the right flask
        assert not det[s_]["unsure"] and det[s_]["liquid_share"] > 0.1, (s_, det[s_])
print("auto-detect (colour): all five found")

# 14. reuse of the saved calibration when the window moved
da.calibrate_from_image(img, da.default_config(), boxes, bars, points)
cfgp = da.load_config()
moved = cv2.copyMakeBorder(img, 37, 0, 55, 0, cv2.BORDER_REPLICATE)          # belt 55 px right, 37 px down
det = da.auto_detect(moved, cfgp)
for s_ in range(1, 6):
    d = det[s_]
    assert d["source"] == "previous" and d["box"][:2] == [boxes[s_][0] + 55, boxes[s_][1] + 37], (s_, d["box"])
    if s_ >= 3:
        assert d["bar_box"][:2] == [bars[s_][0] + 55, bars[s_][1] + 37]
print("auto-detect (saved calibration, window moved): all five reused")
print("ALL CHECKS PASSED")

# 15. town mode: one flask that never visibly changes must NOT trigger it;
#     a flask that drains a little (but still reads FULL) counts as working
class One:
    def __init__(s): s.t = 0.0; s.sig = {k: np.zeros((20, 12), np.float32) for k in range(1, 6)}; s.presses = []
    def now(s): return s.t
    def sleep(s, dt): s.t += dt
    def read(s): return {k: da.SlotReading(True, True, False, 1.0, 1.0, s.sig[k].copy()) for k in range(1, 6)}
    def press(s, k):
        s.presses.append(k)
        if k != 1: s.sig[k] += 20          # visibly drains but still reads FULL
        return True                        # slot 1 (life) never changes
sim = One(); logs = []
c = da.FlaskController(sim.read, sim.press, clock=sim.now, sleep=sim.sleep, rng=random.Random(3), log=logs.append)
c.run(1.6)
assert not c.town_mode, logs
assert sim.presses.count(2) == 1, sim.presses          # not re-pressed until it has read NOT FULL
print("single unresponsive flask: no town mode; used flask waits to refill")
sim2 = One(); sim2.press = lambda k: (sim2.presses.append(k), True)[1]     # nothing ever changes = town
c2 = da.FlaskController(sim2.read, sim2.press, clock=sim2.now, sleep=sim2.sleep, rng=random.Random(3), log=lambda m: None)
c2.run(4)
assert c2.town_mode
print("every flask unresponsive: town mode")
print("ALL CHECKS PASSED")

# 16. full life/mana that can't be drunk never cause town mode; quicksilvers alone decide
sim3 = One()
def press3(k):
    sim3.presses.append(k)
    if k >= 3: sim3.sig[k] += 20; return True      # quicksilvers work
    return True                                      # life/mana do nothing (full life/mana)
sim3.press = press3; logs3 = []
c3 = da.FlaskController(sim3.read, sim3.press, clock=sim3.now, sleep=sim3.sleep, rng=random.Random(4), log=logs3.append)
c3.run(8)
assert not c3.town_mode and sim3.presses.count(1) >= 2, (sim3.presses, logs3[-3:])
print("life/mana unusable at full: no town mode, still retried")
sim4 = One(); sim4.press = lambda k: (sim4.presses.append(k), True)[1]
c4 = da.FlaskController(sim4.read, sim4.press, clock=sim4.now, sleep=sim4.sleep, rng=random.Random(4), log=lambda m: None)
c4.run(6)
assert c4.town_mode and len({k for k in sim4.presses if k >= 3}) >= 2, sim4.presses
print("quicksilvers unresponsive (rotating between them): town mode")
print("ALL CHECKS PASSED")

# 17. key hold: random 20-90 ms by default; settings validate
st = da.get_settings({})
assert (st["key_hold_min_ms"], st["key_hold_max_ms"], st["key_method"]) == (20, 90, "scancode")
assert not da.validate_settings(st)
bad = dict(st); bad["key_hold_min_ms"] = 100; bad["key_hold_max_ms"] = 50
assert any("Key hold" in e for e in da.validate_settings(bad))
ks = da.KeySender.__new__(da.KeySender); ks.hold_range = (0.02, 0.09); ks.rng = random.Random(5)
holds = [ks.hold_time() for _ in range(500)]
assert 0.02 <= min(holds) and max(holds) <= 0.09 and max(holds) - min(holds) > 0.05
print(f"key hold random {min(holds)*1000:.0f}-{max(holds)*1000:.0f} ms")
print("ALL CHECKS PASSED")

# 18. mana flask edges: loosening picks up the thin blue edge, never grey glass
mb = [66, 3, 57, 127]; refm = img[mb[1]:mb[1] + mb[3], mb[0]:mb[0] + mb[2]]
hsvm = cv2.cvtColor(refm, cv2.COLOR_BGR2HSV); Hm, Sm, Vm = (hsvm[..., i].astype(int) for i in range(3))
obvious = (da._circ_hue_dist(Hm, 112) <= 18) & (Sm >= 70) & (Vm >= 50)
for clicks in ([(27, 70)], [(27, 70), (14, 53), (19, 44), (22, 41), (24, 40), (34, 47)]):
    for sim in (55, 75, 95):
        m = da.liquid_selection(refm, clicks, sim, "shape")
        assert int((m & (Sm < 50)).sum()) == 0, (clicks, sim)
    assert int((obvious & ~m).sum()) < 0.01 * obvious.sum(), int((obvious & ~m).sum())
print("mana edges: no grey glass at any setting; loose setting gets the blue edge")
print("ALL CHECKS PASSED")

# 19. hotkeys: names, modifiers, conflicts, matching while modifiers are held
assert da.normalize_hotkey("Shift + E") == "shift+e" and da.normalize_hotkey("e+ctrl+shift") == "ctrl+shift+e"
assert da.normalize_hotkey("F7") == "f7" and da.normalize_hotkey("None") == ""
assert da.hotkey_label("ctrl+shift+e") == "Ctrl + Shift + E" and da.hotkey_label("f7") == "F7"
st = da.get_settings({})
assert (st["hotkey_toggle"], st["hotkey_pause"], st["hotkey_town"]) == ("f7", "f8", "f9")
bad = dict(st); bad["hotkey_pause"] = "f7"
assert any("different key" in e for e in da.validate_settings(bad))
bad = dict(st); bad["hotkey_toggle"] = "1"
assert any("same as a flask key" in e for e in da.validate_settings(bad))
ok = dict(st); ok["hotkey_toggle"] = "shift+1"
assert not da.validate_settings(ok)
class _K:                                  # stand-in for pynput's Key / KeyCode
    def __init__(s, name=None, vk=None): s.name, s.vk, s.char = name, vk, None
class _Keys:
    shift = _K("shift"); shift_l = _K("shift_l"); shift_r = _K("shift_r"); ctrl = _K("ctrl"); ctrl_l = _K("ctrl_l")
    ctrl_r = _K("ctrl_r"); alt = _K("alt"); alt_l = _K("alt_l"); alt_r = _K("alt_r"); alt_gr = _K("alt_gr")
class _KB: Key = _Keys
hits = []
hl = da.HotkeyListener(dict(st, hotkey_toggle="shift+e"), hits.append); hl._kb = _KB
hl._press(_K(vk=69)); assert hits == []                                  # plain E: nothing
hl._press(_Keys.shift_l); hl._press(_K(vk=69)); hl._release(_Keys.shift_l)
assert hits == ["hotkey_toggle"], hits                                   # Shift+E
hl._press(_K(vk=119)); assert hits[-1] == "hotkey_pause"                 # F8
hl.paused = True; hl._press(_K(vk=120)); assert hits[-1] == "hotkey_pause"   # ignored while recording
print("hotkeys: Shift+E style combos, defaults F7/F8/F9, conflict checks ok")
print("ALL CHECKS PASSED")

# 19. hotkeys: names, modifiers, conflicts, matching
assert da.normalize_hotkey("Shift + E") == "shift+e" and da.normalize_hotkey("e+ctrl+shift") == "ctrl+shift+e"
assert da.get_settings({})["hotkey_toggle"] == "f7" and da.hotkey_label("shift+e") == "Shift + E"
st = da.get_settings({"settings": {"hotkey_toggle": "1"}})
assert any("flask key" in e for e in da.validate_settings(st))
st = da.get_settings({"settings": {"hotkey_toggle": "shift+1"}})
assert not da.validate_settings(st)
class K:            # stand-in for pynput keys
    shift = shift_l = shift_r = "SHIFT"; ctrl = ctrl_l = ctrl_r = "CTRL"; alt = alt_l = alt_r = alt_gr = "ALT"
class Key:
    def __init__(s, vk): s.vk = vk
got = []
hl = da.HotkeyListener(da.get_settings({"settings": {"hotkey_toggle": "shift+e"}}), got.append)
hl._kb = type("kb", (), {"Key": K})
hl._press(Key(69))                         # E alone: nothing
hl._press("SHIFT"); hl._press(Key(69)); hl._release("SHIFT")
hl._press(Key(119))                        # F8
assert got == ["hotkey_toggle", "hotkey_pause"], got
print("hotkeys ok")
print("ALL CHECKS PASSED")

# 20. program paused (belt dims to ~50%): detected as paused, nothing pressed, no town mode
cfg5 = da.load_config()
dimmed = (img.astype(np.float32) * 0.5).astype(np.uint8)
r = da.FlaskReader(cfg5, frame_source=lambda: dimmed).read()
assert all(v.visible and v.brightness < da.PAUSE_DIM for v in r.values()), {k: round(v.brightness, 2) for k, v in r.items()}
r = da.FlaskReader(cfg5, frame_source=lambda: img).read()
assert all(0.9 < v.brightness < 1.1 for v in r.values())
class P(One):
    def __init__(s): super().__init__(); s.dim = False
    def read(s): return {k: da.SlotReading(True, True, False, 1.0, 1.0, s.sig[k].copy(), 0.5 if s.dim else 1.0) for k in range(1, 6)}
sp = P(); sp.dim = True
cp = da.FlaskController(sp.read, sp.press, clock=sp.now, sleep=sp.sleep, rng=random.Random(6), log=lambda m: None)
cp.run(10)
assert sp.presses == [] and not cp.town_mode and cp.program_paused
sp.dim = False; cp.run(1)
assert sp.presses and not cp.program_paused
print("paused program: no presses, no town mode, resumes at once")

# 21. town mode retry: once quicksilvers work again, town mode ends within the retry time
class T(One):
    def __init__(s): super().__init__(); s.town = True
    def press(s, k):
        s.presses.append(k)
        if not s.town and k >= 3: s.sig[k] += 25
        return True
stt = T(); logs_t = []
ct = da.FlaskController(stt.read, stt.press, clock=stt.now, sleep=stt.sleep, rng=random.Random(7),
                        log=logs_t.append, settings=da.get_settings({"settings": {"town_retry_secs": 3}}))
ct.run(6)
assert ct.town_mode
n_town = len(stt.presses); stt.town = False; t0 = stt.t
ct.run(8)
assert not ct.town_mode, logs_t[-5:]
left = next(l for l in logs_t if "worked again" in l)
print("town retry: left town mode ->", left.strip(), f"(presses while in town: {n_town})")
print("ALL CHECKS PASSED")

# 22. default: in town mode nothing is pressed until a loading screen (belt hidden, then back)
class L(One):
    def __init__(s): super().__init__(); s.town = True; s.hidden = False
    def read(s): return {k: da.SlotReading(not s.hidden, not s.hidden, False, 1.0, 1.0, s.sig[k].copy()) for k in range(1, 6)}
    def press(s, k):
        s.presses.append(k)
        if not s.town and k >= 3: s.sig[k] += 25
        return True
sl = L()
cl = da.FlaskController(sl.read, sl.press, clock=sl.now, sleep=sl.sleep, rng=random.Random(8), log=lambda m: None)
cl.run(5); assert cl.town_mode
n = len(sl.presses); cl.run(20)
assert len(sl.presses) == n, "pressed while in town mode"
sl.town = False; sl.hidden = True; cl.run(1); sl.hidden = False; cl.run(2)
assert not cl.town_mode and len(sl.presses) > n
print("town mode: silent until a loading screen, then resumes")
print("ALL CHECKS PASSED")

# 23. triggers: coverage of the blue layer, fire / repeat / re-arm
globe = cv2.imread(str(Path(__file__).parent / "globe.png"))
gh, gw = globe.shape[:2]
tm = da.TriggerModel(globe, [(269, 162)], 55, "box")
full_cov = tm.coverage(globe)
gone = globe.copy()
hsvg = cv2.cvtColor(gone, cv2.COLOR_BGR2HSV)
bluepx = (da._circ_hue_dist(hsvg[..., 0].astype(int), 100) <= 25) & (hsvg[..., 1] > 50)
gone[bluepx] = (40, 20, 120)                      # blue layer replaced by the red globe underneath
half = globe.copy(); half[:, : gw // 2][bluepx[:, : gw // 2]] = (40, 20, 120)
print(f"trigger coverage: full {full_cov:.0f}%, gone {tm.coverage(gone):.0f}%, partly {tm.coverage(half):.0f}%")
assert full_cov > 90 and tm.coverage(gone) < 5

class Trig:
    def __init__(s): s.t = 0.0; s.cov = 100.0; s.keys = []
    def now(s): return s.t
    def sleep(s, dt): s.t += dt
    def read(s): return {k: da.SlotReading(True, False, False, 0.5, 0.0, None) for k in range(1, 6)}
trig = dict(da.TRIGGER_DEFAULTS, id=1)
tsim = Trig()
ct = da.FlaskController(tsim.read, lambda k: True, clock=tsim.now, sleep=tsim.sleep, rng=random.Random(9),
                        log=lambda m: None, triggers=[trig], read_triggers=lambda: {1: tsim.cov},
                        press_key=lambda combo: (tsim.keys.append((round(tsim.t, 3), combo)), True)[1])
ct.run(2); assert tsim.keys == []                     # blue showing: nothing
tsim.cov = 10; t0 = tsim.t; ct.run(3)                  # gone: q repeatedly
times = [t for t, _ in tsim.keys]
gaps = [b - a for a, b in zip(times, times[1:])]
assert tsim.keys and all(k == "q" for _, k in tsim.keys)
assert 0.15 <= times[0] - t0 <= 0.55, times[0] - t0        # first press after the 150-300 ms delay (+ check interval)
assert all(0.2 <= g <= 0.61 for g in gaps), gaps            # repeats every 0.2-0.6 s
tsim.cov = 35; n = len(tsim.keys); ct.run(1.5)               # between thresholds: still gone -> keeps pressing
assert len(tsim.keys) > n
tsim.cov = 60; ct.run(0.3); n = len(tsim.keys); ct.run(3)     # back above 50%: stops
assert len(tsim.keys) == n
once = dict(trig, repeat=False); tsim2 = Trig(); tsim2.cov = 5
c2 = da.FlaskController(tsim2.read, lambda k: True, clock=tsim2.now, sleep=tsim2.sleep, rng=random.Random(9),
                        log=lambda m: None, triggers=[once], read_triggers=lambda: {1: tsim2.cov},
                        press_key=lambda combo: (tsim2.keys.append(combo), True)[1])
c2.run(3); assert tsim2.keys == ["q"]
assert not da.validate_trigger(dict(trig)) and da.validate_trigger(dict(trig, fire_below=60))
print(f"trigger: {len(times)} presses, gaps {min(gaps):.2f}-{max(gaps):.2f}s, stops when blue returns; once-mode ok")
print("ALL CHECKS PASSED")

# ---- flask roles: slot 3 as a utility flask (used when full and under 10% left) ----
print("\n=== Flask roles ===")
cfg = da.default_config()
da.slot_cfg(cfg, 3)["kind"] = "utility"
kinds = da.slot_kinds(cfg)
assert kinds == {1: "life", 2: "mana", 3: "utility", 4: "quicksilver", 5: "quicksilver"}, kinds

class RoleSim:
    def __init__(s):
        s.t = 0.0; s.presses = []; s.left = 0.5; s.active3 = True; s.qs_until = {}
    def now(s): return s.t
    def sleep(s, d): s.t += d
    def read(s):
        out = {}
        for k in range(1, 6):
            act = s.active3 if k == 3 else s.t < s.qs_until.get(k, -1)
            out[k] = da.SlotReading(True, True, act, 1.0, 1.0, None, 1.0, s.left if act else 0.0)
        return out
    def press(s, k):
        s.presses.append(k)
        if k in (4, 5): s.qs_until[k] = s.t + 4      # quicksilver runs for 4 s
        return True

rs = RoleSim()
rc = da.FlaskController(rs.read, rs.press, clock=rs.now, sleep=rs.sleep, rng=random.Random(9), log=lambda m: None,
                        kinds=kinds, refresh_below={3: 10})
assert rc.quick == (4, 5) and rc.utility == (3,), (rc.quick, rc.utility)
rc.run(3)
assert 3 not in rs.presses, rs.presses          # 50% left: leave it
assert set(p for p in rs.presses if p >= 3) <= {4, 5}
rs.left = 0.05
rc.run(2)
assert 3 in rs.presses, rs.presses              # under 10% left and full: use it
cfg2 = da.default_config(); da.slot_cfg(cfg2, 3)["kind"] = "off"
rs2 = RoleSim(); rs2.active3 = False
rc2 = da.FlaskController(rs2.read, rs2.press, clock=rs2.now, sleep=rs2.sleep, rng=random.Random(9), log=lambda m: None,
                         kinds=da.slot_kinds(cfg2))
rc2.run(4)
assert 3 not in rs2.presses, rs2.presses        # off: never pressed
print("roles: utility waits for <10% left, quicksilvers 4/5 only, 'not used' never pressed - ok")

# ---- globe link + per-flask delay ----
print("\n=== Globe link and per-flask delay ===")
class GlobeSim:
    def __init__(s):
        s.t = 0.0; s.presses = []; s.globe = 80.0
    def now(s): return s.t
    def sleep(s, d): s.t += d
    def read(s):
        out = {}
        for k in range(1, 6):
            rd = da.SlotReading(True, k != 1, k >= 4, 0.5, 1.0, None, 1.0)   # flask 1 NOT full
            if k == 1: rd.globe = s.globe
            out[k] = rd
        return out
    def press(s, k):
        s.presses.append((round(s.t, 3), k)); return True
gs = GlobeSim(); glog = []
cfg = da.default_config()
sc1 = da.slot_cfg(cfg, 1)
sc1["globe"] = {"box": [0, 0, 10, 10], "below": 40, "again_ms": 2000}
sc1["delay_min_ms"], sc1["delay_max_ms"] = 400, 450
opts = da.slot_options(cfg)
assert opts[1]["globe_below"] == 40 and opts[1]["delay"] == (0.4, 0.45), opts[1]
gc = da.FlaskController(gs.read, gs.press, clock=gs.now, sleep=gs.sleep, rng=random.Random(5), log=glog.append,
                        kinds=da.slot_kinds(cfg), slot_opts=opts)
gc.run(2)
assert not any(k == 1 for _, k in gs.presses), gs.presses          # globe 80% > 40%: flask 1 (not full) left alone
gs.globe = 30.0
t0 = gs.t
gc.run(5)
p1 = [t for t, k in gs.presses if k == 1]
assert p1, "flask 1 should be pressed when the globe is low"
assert 0.4 <= p1[0] - t0 <= 0.45 + 0.3, (p1, t0)                   # its own 400-450 ms delay (+ one check)
assert all(b - a >= 2.0 - 0.06 for a, b in zip(p1, p1[1:])), p1    # again only every 2 s (± the random delay) while still low
d = [float(l.split("press in ")[1].split(" ms")[0]) for l in glog if "slot 1 globe" in l and "press in " in l]
assert d and all(400 <= x <= 450 for x in d), d
print(f"globe: flask 1 pressed at {p1} (globe 30% < 40%), delays {d} - ok")

# ---- changing a flask's role while running applies straight away ----
rs3 = RoleSim(); rs3.active3 = False
rc3 = da.FlaskController(rs3.read, rs3.press, clock=rs3.now, sleep=rs3.sleep, rng=random.Random(9), log=lambda m: None)
rc3.run(1)
cfgu = da.default_config(); da.slot_cfg(cfgu, 3)["kind"] = "utility"
rc3.update_options(**da.controller_options(cfgu))
n = len(rs3.presses)
rc3.run(2)
assert rc3.utility == (3,) and 3 in rs3.presses[n:], rs3.presses
print("live role change: flask 3 used as utility without restarting - ok")

# ---- clicking a tiny dark-blue patch between gold picks blue, not gold ----
img = np.zeros((40, 40, 3), np.uint8)
img[:] = (40, 170, 210)                 # gold (BGR)
img[18:22, 18:22] = (120, 40, 20)       # small dark blue patch
img[5:9, 30:34] = (130, 50, 25)         # another blue bit elsewhere
sel = da.liquid_selection(img, [(19, 19)], 55, "box")
assert sel[19, 19] and sel[6, 31] and not sel[0, 0] and not sel[30, 5], "blue click should select blue only"
big = np.zeros((40, 40, 3), np.uint8); big[:] = (180, 60, 200)    # even area: same as before
assert da._seed(cv2.cvtColor(big, cv2.COLOR_BGR2HSV), 20, 20)[0] == cv2.cvtColor(big, cv2.COLOR_BGR2HSV)[20, 20, 0]
print("small-patch click picks its own colour - ok")

# ---- hand fixes: paint pixels in/out of a selection ----
m = np.zeros((10, 10), bool); m[2:6, 2:6] = True
e = np.zeros((10, 10), np.uint8); e[2, 2:6] = da.EDIT_REMOVE; e[8, 8] = da.EDIT_ADD
out = da.apply_edits(m, e)
assert not out[2, 3] and out[3, 3] and out[8, 8] and out.sum() == 16 - 4 + 1
assert (da.apply_edits(m, np.zeros((5, 5), np.uint8)) == m).all()     # wrong size: ignored
da.save_edits("slot9", e)
assert (da.load_edits("slot9", (10, 10)) == e).all() and da.load_edits("slot9", (11, 10)) is None
da.save_edits("slot9", None)
assert not da.edits_path("slot9").exists()
# a flask whose top band includes gold decoration: painting it out makes FULL follow the liquid
ref = np.zeros((40, 20, 3), np.uint8); ref[:] = (30, 30, 30)
ref[10:38, 3:17] = (200, 40, 200)                  # liquid (magenta)
ref[10:13, 3:17] = (200, 40, 200)
sm_plain = da.SlotModel(ref, [(10, 25)], 55, "box")
dec = np.zeros((40, 20), np.uint8)
sm_fixed = da.SlotModel(ref, [(10, 25)], 55, "box", dec)
assert (sm_plain.mask == sm_fixed.mask).all()
print("hand fixes: paint in/out applied, saved and cleared - ok")

# ---- a flask whose effect still has >= 10% left is never used, even when its globe is low ----
class RunSim(GlobeSim):
    def __init__(s):
        super().__init__(); s.left = 0.6; s.active = True
    def read(s):
        out = {}
        for k in range(1, 6):
            rd = da.SlotReading(True, True, (k == 3 and s.active) or k >= 4, 1.0, 1.0, None, 1.0,
                                s.left if k == 3 else 0.5)
            if k == 3: rd.globe = s.globe
            out[k] = rd
        return out
rsim = RunSim(); rsim.globe = 20.0
cfg = da.default_config(); sc3 = da.slot_cfg(cfg, 3); sc3["kind"] = "utility"
sc3["globe"] = {"box": [0, 0, 10, 10], "below": 50, "again_ms": 2000}
rc = da.FlaskController(rsim.read, rsim.press, clock=rsim.now, sleep=rsim.sleep, rng=random.Random(4),
                        log=lambda m: None, **da.controller_options(cfg))
rc.run(4)
assert not any(k == 3 for _, k in rsim.presses), rsim.presses        # 60% left: never pressed, globe or not
rsim.left = 0.05
rc.run(2)
assert any(k == 3 for _, k in rsim.presses), rsim.presses            # under 10% left + globe low: used
print("running flasks (>=10% left) are never re-used, even with the globe low - ok")

# ---- per flask: allow use while its effect is still running ----
rsim = RunSim(); rsim.globe = 20.0
cfg = da.default_config(); sc3 = da.slot_cfg(cfg, 3); sc3["kind"] = "utility"
sc3["globe"] = {"box": [0, 0, 10, 10], "below": 50, "again_ms": 2000}
sc3["use_while_running"] = True
rc = da.FlaskController(rsim.read, rsim.press, clock=rsim.now, sleep=rsim.sleep, rng=random.Random(4),
                        log=lambda m: None, **da.controller_options(cfg))
rc.run(5)
p3 = [t for t, k in rsim.presses if k == 3]
assert p3, "allowed flask should be used while running"                         # 60% left, but allowed
assert all(b - a >= 1.4 for a, b in zip(p3, p3[1:])), p3                         # still never double-pressed
print(f"'can be used while running' flask pressed at {p3} with 60% left - ok")

# ---- globe 'press again after' is the real gap (no hidden 1.5 s / verify wait) ----
gs = GlobeSim(); gs.globe = 30.0
cfg = da.default_config(); s1 = da.slot_cfg(cfg, 1)
s1["globe"] = {"box": [0, 0, 10, 10], "below": 80, "again_ms": 200}
gc = da.FlaskController(gs.read, gs.press, clock=gs.now, sleep=gs.sleep, rng=random.Random(5), log=lambda m: None,
                        **da.controller_options(cfg))
gc.run(4)
p1 = [t for t, k in gs.presses if k == 1]
gaps = [round(b - a, 2) for a, b in zip(p1, p1[1:])]
assert len(p1) >= 12 and all(0.19 <= g <= 0.26 for g in gaps[1:]), (p1, gaps)
print(f"globe 'press again after 0.2 s': {len(p1)} presses in 4 s, gaps {min(gaps[1:])}-{max(gaps[1:])} s - ok")

# a repeat range: random gap between min and max
gs = GlobeSim(); gs.globe = 30.0
s1["globe"].update(again_ms=300, again_max_ms=500)
gc = da.FlaskController(gs.read, gs.press, clock=gs.now, sleep=gs.sleep, rng=random.Random(6), log=lambda m: None,
                        **da.controller_options(cfg))
gc.run(5)
p1 = [t for t, k in gs.presses if k == 1]
gaps = [round(b - a, 2) for a, b in zip(p1, p1[1:])]
assert all(0.29 <= g <= 0.51 for g in gaps[1:]) and len(set(gaps)) > 2, gaps
print(f"globe repeat range 0.3-0.5 s: gaps {gaps[1:6]} - ok")

# advanced settings change the app's inside numbers, and defaults match what it always used
st = da.get_settings(da.default_config())
assert da.STRIP_WAIT == 1.5 and da.FULL_MATCH_MIN == 0.6 and da.BAR_MIN_PIXELS == 4 and da.CHANGE_MIN == 6.0
c2 = da.default_config(); c2["settings"] = {"strip_wait_ms": 800, "full_match_pct": 50}
da.get_settings(c2)
assert da.STRIP_WAIT == 0.8 and da.FULL_MATCH_MIN == 0.5
assert da.validate_settings({**da.get_settings(c2), "strip_wait_ms": -5})
da.get_settings(da.default_config())
print("advanced settings apply and validate - ok")

# ---- verify_ms 0 = presses aren't checked, so no town mode from them ----
st0 = dict(da.DEFAULT_SETTINGS); st0["verify_ms"] = 0
assert not [e for e in da.validate_settings(st0) if "Effect check" in e]
sim0 = Sim(); sim0.presses = []; sim0.town = True
c0 = da.FlaskController(sim0.read, sim0.press, clock=sim0.now, sleep=sim0.sleep, rng=random.Random(2), log=lambda m: None, settings=st0)
c0.run(8)
assert not c0.town_mode and not c0.verify
print("verify 0 = presses not checked, no town mode - ok")

# ---- globe-linked flasks are pressed whatever the flask itself reads (empty, not visible, used) ----
class EmptySim(GlobeSim):
    def read(s):
        out = super().read()
        out[1] = da.SlotReading(False, False, False, 0.0, 0.0, None, 1.0)   # flask 1 empty / unrecognisable
        out[1].globe = s.globe
        return out
es = EmptySim(); es.globe = 20.0
cfg = da.default_config(); s1 = da.slot_cfg(cfg, 1); s1["kind"] = "mana"
s1["globe"] = {"box": [0, 0, 10, 10], "below": 50, "again_ms": 300}
ec = da.FlaskController(es.read, es.press, clock=es.now, sleep=es.sleep, rng=random.Random(3), log=lambda m: None,
                        **da.controller_options(cfg))
ec.run(4)
p1 = [t for t, k in es.presses if k == 1]
assert len(p1) >= 5, p1
assert not ec.town_mode and 1 not in ec.failed_slots
print(f"globe-linked flask pressed {len(p1)} times while it reads empty, no town mode - ok")

# ---- a low trigger that isn't pressed says why (town mode) ----
ts = GlobeSim(); tlog = []; tkeys = []
trig = {"id": 1, "name": "Mana", "key": "3", "fire_below": 40, "rearm_above": 41, "repeat": True,
        "repeat_min_ms": 1000, "repeat_max_ms": 1400, "enabled": True}
tc = da.FlaskController(ts.read, ts.press, clock=ts.now, sleep=ts.sleep, rng=random.Random(1), log=tlog.append,
                        triggers=[trig], read_triggers=lambda: {1: 37.0},
                        press_key=lambda k: tkeys.append(k) or True)
tc.run(3)
assert tkeys.count("3") >= 2 and tc.hold_reason == "", (tkeys, tc.hold_reason)
tc.enter_town("test"); n = len(tkeys)
tc.run(3)
assert len(tkeys) == n and "town mode" in tc.hold_reason
assert sum("Not pressing: town mode" in m for m in tlog) == 1, tlog
print("low trigger presses normally; in town mode it says why, once - ok")

# ---- town mode by hand: on stays on (no automatic way out), off by hand; 0 = never on by itself ----
ms = GlobeSim(); mkeys = []
mc = da.FlaskController(ms.read, ms.press, clock=ms.now, sleep=ms.sleep, rng=random.Random(1), log=lambda m: None,
                        triggers=[trig], read_triggers=lambda: {1: 37.0}, press_key=lambda k: mkeys.append(k) or True)
assert mc.toggle_town() and mc.town_manual
mc.leave_town("loading screen")                      # an automatic reason: ignored
assert mc.town_mode
mc.run(3); assert not mkeys                          # nothing pressed while on
assert not mc.toggle_town() and not mc.town_manual
mc.run(3); assert mkeys
st0 = dict(da.DEFAULT_SETTINGS); st0["fails_for_town"] = 0
assert not [e for e in da.validate_settings(st0) if "Town mode trigger" in e]
mc.enter_town("auto"); mc.leave_town("loading screen"); assert not mc.town_mode   # automatic on still ends by itself
print("town mode on/off by hand - ok")

# ---- automatic town mode can be switched off (live) ----
st_a = dict(da.DEFAULT_SETTINGS); st_a["auto_town"] = False
simA = Sim(); simA.presses = []; simA.town = True
cA = da.FlaskController(simA.read, simA.press, clock=simA.now, sleep=simA.sleep, rng=random.Random(2), log=lambda m: None, settings=st_a)
cA.run(8)
assert not cA.town_mode
cA.toggle_town(); assert cA.town_mode; cA.toggle_town(); assert not cA.town_mode   # by hand still works
print("automatic town mode off: never turns on by itself, button still works - ok")

# ---- triggers keep pressing when the flask belt isn't recognised (e.g. empty flasks); log says which ----
class NoBelt(GlobeSim):
    def read(s):
        return {k: da.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=0.2) for k in range(1, 6)}
nb = NoBelt(); nlog = []; nkeys = []
nc = da.FlaskController(nb.read, nb.press, clock=nb.now, sleep=nb.sleep, rng=random.Random(1), log=nlog.append,
                        triggers=[trig], read_triggers=lambda: {1: 4.0}, press_key=lambda k: nkeys.append(k) or True)
nc.run(4)
assert nkeys.count("3") >= 2 and not nb.presses, (nkeys, nb.presses)
assert any("flasks not recognised: 1 (20% match)" in m for m in nlog), nlog
st_b = dict(da.DEFAULT_SETTINGS); st_b["triggers_need_belt"] = True; nkeys.clear()
nc = da.FlaskController(nb.read, nb.press, clock=nb.now, sleep=nb.sleep, rng=random.Random(1), log=lambda m: None,
                        settings=st_b, triggers=[trig], read_triggers=lambda: {1: 4.0},
                        press_key=lambda k: nkeys.append(k) or True)
nc.run(3); assert not nkeys
print("triggers press without the flask belt (unless you choose to wait), log names the flasks - ok")

# ---- triggers alone: no flask calibrated, the app still runs and the trigger presses ----
import shutil, tempfile
cfg_t = da.default_config()
for sl in cfg_t["slots"]:
    sl["box"] = None
rd_t = da.FlaskReader.__new__(da.FlaskReader)
try:
    da.FlaskReader(cfg_t, frame_source=lambda: np.zeros((50, 50, 3), np.uint8))
    raise AssertionError("should say nothing is set up")
except SystemExit as e:
    assert "Nothing is set up" in str(e.code)
class OnlyTrig(GlobeSim):
    def read(s):
        return {k: da.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=0.0, calibrated=False) for k in range(1, 6)}
ot = OnlyTrig(); okeys = []; olog = []
oc = da.FlaskController(ot.read, ot.press, clock=ot.now, sleep=ot.sleep, rng=random.Random(1), log=olog.append,
                        triggers=[trig], read_triggers=lambda: {1: 10.0}, press_key=lambda k: okeys.append(k) or True)
oc.run(4)
assert okeys.count("3") >= 2 and not ot.presses and not any("belt" in m for m in olog), (okeys, ot.presses, olog)
print("no flasks calibrated: trigger still presses, no 'belt not seen' - ok")

# ---- an area painted in by hand with no colour clicked still reads (takes its colour from the painting) ----
pimg = np.zeros((100, 30, 3), np.uint8); pimg[:] = (30, 30, 30); pimg[10:95, 5:25] = (40, 30, 170)   # red liquid
pimg[0:10] = (120, 120, 120)                                                                    # grey rim
pe = np.zeros((100, 30), np.uint8); pe[2:95, 10:20] = 1                                          # painted strip incl. rim
pm = da.TriggerModel(pimg, [], 55, "shape", pe)
assert pm.seeds and round(pm.coverage(pimg)) == 100, (pm.seeds, pm.coverage(pimg))
plow = pimg.copy(); plow[10:60] = (30, 30, 30)
assert 35 <= pm.coverage(plow) <= 60, pm.coverage(plow)
print(f"painted-only trigger: full {pm.coverage(pimg):.0f}%, half {pm.coverage(plow):.0f}% - ok")

# ---- belt message: logged once (not every check, even as the match numbers change) and says triggers still work ----
class Flicker(GlobeSim):
    def read(s):
        m = (s.t * 7) % 0.3
        return {k: da.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=m) for k in range(1, 6)}
fl = Flicker(); flog = []; fkeys = []
fc = da.FlaskController(fl.read, fl.press, clock=fl.now, sleep=fl.sleep, rng=random.Random(1), log=flog.append,
                        triggers=[trig], read_triggers=lambda: {1: 10.0}, press_key=lambda k: fkeys.append(k) or True)
fc.run(10)
belt = [m for m in flog if "belt" in m]
assert len(belt) == 1 and belt[0].startswith("Flasks waiting (triggers still work)"), belt
assert fkeys.count("3") >= 5
print("belt message once, says triggers still work; trigger kept pressing - ok")

# ---- boxes from another window size are skipped with a clear note, never crash ----
cfg_o = da.load_config() if False else da.default_config()
import copy
cfg_o["window_size"] = [200, 100]
img_o = np.zeros((100, 200, 3), np.uint8)
cfg_o["slots"][0]["box"] = [10, 10, 20, 40]
cfg_o["slots"][1]["box"] = [10, 90, 20, 40]          # runs past the bottom
for sl in cfg_o["slots"][2:]:
    sl["box"] = None
orig_ref = da.ref_path
tmpd = tempfile.mkdtemp()
da.ref_path = lambda k: __import__("pathlib").Path(tmpd) / f"slot{k}.png"
cv2.imwrite(str(da.ref_path(1)), np.full((40, 20, 3), 90, np.uint8)); cv2.imwrite(str(da.ref_path(2)), np.full((40, 20, 3), 90, np.uint8))
try:
    ro = da.FlaskReader(cfg_o, frame_source=lambda: img_o)
    assert ro.outside == ["flask 2"] and 2 not in ro.models, ro.outside
    out_o = ro.read(); assert out_o is not None and not out_o[2].calibrated
    cfg_o["slots"][0]["box"] = [190, 10, 20, 40]     # now everything is outside
    try:
        da.FlaskReader(cfg_o, frame_source=lambda: img_o); raise AssertionError("should refuse")
    except SystemExit as e:
        assert "outside your program's window" in str(e.code)
    sm = da.SlotModel(np.full((40, 20, 3), 90, np.uint8), [(5, 20)])
    assert not sm.read(np.zeros((0, 0, 3), np.uint8), None, (0, 0, 0)).visible    # empty crop: no crash
finally:
    da.ref_path = orig_ref
print("boxes outside the window skipped and named; empty crop doesn't crash - ok")

# ---- profiles: migration of an old single setup, switching, auto-pick by window ----
import json as _json, pathlib as _pl
_old = (da.DATA_DIR, da.CONFIG_PATH, da.PROFILES_DIR, dict(da._ACTIVE))
tmp = _pl.Path(tempfile.mkdtemp())
da.DATA_DIR, da.CONFIG_PATH, da.PROFILES_DIR = tmp, tmp / "config.json", tmp / "profiles"
da._ACTIVE["dir"] = None
try:
    old_cfg = da.default_config()
    old_cfg.update(window_title="Path of Exile", window_size=[2560, 1080], settings={"checks_per_second": 7})
    old_cfg["slots"][0].update(box=[724, 977, 43, 96], kind="off", globe={"box": [153, 1185, 36, 223], "below": 50})
    old_cfg["slots"][1].update(box=[324, 1320, 45, 108], kind="life")
    old_cfg["triggers"] = [{"id": 1, "name": "Mana", "box": [2373, 1183, 22, 218]},
                           {"id": 3, "name": "Fits", "box": [10, 10, 5, 5]}]
    da.CONFIG_PATH.write_text(_json.dumps(old_cfg))
    for n in ("slot1_reference.png", "globe1_reference.png", "slot2_reference.png", "trigger1_reference.png", "trigger3_reference.png"):
        cv2.imwrite(str(tmp / n), np.zeros((4, 4, 3), np.uint8))
    c = da.load_config()
    assert [p["name"] for p in c["profiles"]] == ["Path of Exile", "Other window (bigger)"], c["profiles"]
    assert c["window_title"] == "Path of Exile" and c["settings"]["checks_per_second"] == 7
    assert c["slots"][0]["box"] and "globe" not in c["slots"][0] and not c["slots"][1]["box"]
    assert [t["id"] for t in c["triggers"]] == [3]
    assert sorted(f.name for f in (tmp / "profiles/p1").glob("*.png")) == ["slot1_reference.png", "trigger3_reference.png"]
    assert sorted(f.name for f in (tmp / "profiles/p2").glob("*.png")) == ["globe1_reference.png", "slot2_reference.png", "trigger1_reference.png"]
    assert (tmp / "before_profiles/slot1_reference.png").exists() and not (tmp / "slot1_reference.png").exists()
    assert da.ref_path(1) == tmp / "profiles/p1/slot1_reference.png"
    # switch to profile 2, give it its window; files and settings follow
    c = da.switch_profile(c, "p2")
    assert c["slots"][1]["box"] == [324, 1320, 45, 108] and c["slots"][0]["globe"]["box"] and c["settings"]["checks_per_second"] == 7
    assert da.trigger_ref_path(1).exists()
    c["window_title"] = "Path of Exile 2"; da.save_config(c)
    # auto-pick: exact title wins over 'contains' ("Path of Exile" is inside "Path of Exile 2")
    assert da.pick_profile(c, ["Path of Exile 2", "Discord"]) == "p2"
    assert da.pick_profile(c, ["Path of Exile"]) == "p1"
    assert da.pick_profile(c, ["Notepad"]) is None
    # two profiles for the same window: the active one, else the last used
    c = da.add_profile(c, "PoE2 Hierophant", copy_current=True)
    assert c["active_profile"] == "p3" and c["window_title"] == "Path of Exile 2" and da.trigger_ref_path(1).exists()
    assert da.pick_profile(c, ["Path of Exile 2"]) == "p3"
    c = da.switch_profile(c, "p1")
    assert da.pick_profile(c, ["Path of Exile 2"]) == "p3"            # last used for that window
    c = da.delete_profile(c, "p3")
    assert not (tmp / "profiles/p3").exists() and da.pick_profile(c, ["Path of Exile 2"]) == "p2"
    c = da.add_profile(c, "Blank")
    assert not c["window_title"] and not any(s["box"] for s in c["slots"]) and not c["triggers"]
    # shared settings stay shared
    c["settings"]["checks_per_second"] = 9; da.save_config(c)
    assert da.switch_profile(c, "p1")["settings"]["checks_per_second"] == 9
finally:
    da.DATA_DIR, da.CONFIG_PATH, da.PROFILES_DIR = _old[0], _old[1], _old[2]
    da._ACTIVE.clear(); da._ACTIVE.update(_old[3])
print("profiles: old setup split by window size, switching, auto-pick, add/copy/delete, shared settings - ok")

# ---- a "Not used" flask that isn't recognised doesn't hide the belt ----
class TwoUsed(GlobeSim):
    def read(s):
        out = {k: da.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=0.0, calibrated=False) for k in range(1, 6)}
        out[1] = da.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=-0.12)       # calibrated, wrong place, Not used
        out[4] = da.SlotReading(True, True, False, 1.0, 1.0, None, 1.0)
        out[5] = da.SlotReading(True, True, False, 1.0, 1.0, None, 1.0)
        return out
cfg_u = da.default_config()
for k, kind in {1: "off", 2: "mana", 3: "mana", 4: "quicksilver", 5: "quicksilver"}.items():
    da.slot_cfg(cfg_u, k)["kind"] = kind
tu = TwoUsed(); ulog = []
uc = da.FlaskController(tu.read, tu.press, clock=tu.now, sleep=tu.sleep, rng=random.Random(1), log=ulog.append,
                        **da.controller_options(cfg_u))
uc.run(3)
assert not any("belt" in m for m in ulog) and "belt" not in uc.hold_reason, ulog
print("'Not used' flask doesn't count for 'belt not seen' - ok")

# ---- timer strip only: strip read alone; colour link presses only once the strip has finished ----
sm2 = da.StripModel((50, 200, 220))
strip = np.zeros((6, 100, 3), np.uint8); strip[:, :80] = (50, 200, 220)
r1 = sm2.read(strip, None); assert r1.active and r1.strip_only and round(r1.remaining, 2) == 1.0
strip2 = np.zeros((6, 100, 3), np.uint8); strip2[:, :20] = (50, 200, 220)
assert round(sm2.read(strip2, None).remaining, 2) == 0.25
assert not sm2.read(np.zeros((6, 100, 3), np.uint8), None).active

class StripSim(GlobeSim):
    """flask 3 is strip-only; pressing it starts a 3 s effect (strip shrinks); globe always low."""
    def __init__(s):
        super().__init__(); s.started = None
    def press(s, slot):
        super().press(slot)
        if slot == 3:
            s.started = s.t
        return True
    def read(s):
        out = {k: da.SlotReading(False, False, False, 0.0, 0.0, None, 1.0, match=0.0, calibrated=False) for k in range(1, 6)}
        left = 0.0 if s.started is None else max(0.0, 1 - (s.t - s.started - 0.3) / 3.0)
        on = s.started is not None and s.t - s.started > 0.3 and left > 0
        out[3] = da.SlotReading(False, False, on, 0.0, 0.0, None, 1.0, left if on else 0.0, match=0.0, strip_only=True)
        out[3].globe = 10.0
        return out
da.STRIP_WAIT = 1.5                    # (an earlier test changes it)
cfg_s = da.default_config(); s3 = da.slot_cfg(cfg_s, 3)
s3.update(kind="life", strip_only=True, bar_box=[0, 0, 100, 6],
          globe={"box": [0, 0, 5, 5], "below": 50, "again_ms": 200}, refresh_below=2)
ss = StripSim()
sc_ = da.FlaskController(ss.read, ss.press, clock=ss.now, sleep=ss.sleep, rng=random.Random(4), log=lambda m: None,
                         **da.controller_options(cfg_s))
sc_.run(11)
p3 = [t for t, k in ss.presses if k == 3]
gaps = [b - a for a, b in zip(p3, p3[1:])]
assert len(p3) >= 2 and all(g >= 3.0 for g in gaps), (p3, gaps)     # never pressed while its strip shows time left
# Utility + strip only: kept running by the strip alone (no picture saying "full")
cfg_u2 = da.default_config(); su = da.slot_cfg(cfg_u2, 3)
su.update(kind="utility", strip_only=True, bar_box=[0, 0, 100, 6], refresh_below=5)
class StripSim2(StripSim):
    def read(s):
        out = super().read(); out[3].globe = None; return out
ss2 = StripSim2()
cu = da.FlaskController(ss2.read, ss2.press, clock=ss2.now, sleep=ss2.sleep, rng=random.Random(4), log=lambda m: None,
                        **da.controller_options(cfg_u2))
cu.run(11)
p3b = [t for t, k in ss2.presses if k == 3]
assert len(p3b) >= 2 and all(b - a >= 3.0 for a, b in zip(p3b, p3b[1:])), p3b
print(f"strip-only flask: colour link presses {len(p3)}x, utility keeps it up {len(p3b)}x, never mid-duration - ok")
