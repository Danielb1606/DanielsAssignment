"""Import / export of a setup as text (JSON) - so Claude can write exactly what Dan wants and he pastes it in.

What travels: settings (hotkeys, timing, town mode, watches options ...), each flask's role / delay / globe
numbers / 'while running' choice, each watch's key and numbers, and macros. What never travels: anything made
by calibrating on the screen (boxes, colours, pictures) - an import keeps those as they are.

Format (every section optional; unknown keys are refused, so typos are caught):
{
  "format": "daniels-macro-recorder", "version": 1,
  "settings": {"checks_per_second": 5, "hotkey_watches": "", ...},
  "flasks": [{"slot": 2, "role": "mana", "delay_min_ms": 150, "delay_max_ms": 300,
              "globe": {"below": 50, "again_s": 4.0, "again_max_s": 4.0, "only": true},
              "while_running": "wait" | "allow", "nearly_over_pct": 10}],
  "watches": [{"name": "Life", "key": "1", "start_below": 80, "stop_above": 81, "repeat": false,
               "repeat_min_ms": 200, "repeat_max_ms": 600, "running": true}],
  "macros": [ ...macro objects as the app stores them (matched by name)... ]
}
"""
from __future__ import annotations

import copy
import json
import time
from typing import List, Tuple

import daniels_assignment as core
import macros as mc

FORMAT = "daniels-macro-recorder"
ROLE_NAMES = {**{k: k for k in core.KIND_NAMES}, **{v.lower(): k for k, v in core.KIND_NAMES.items()},
              "not used": "off", "none": "off"}
NOT_EXPORTED = ("theme", "last_page")            # how the app looks, not what it does
FLASK_KEYS = {"slot", "role", "delay_min_ms", "delay_max_ms", "globe", "while_running", "nearly_over_pct"}
GLOBE_KEYS = {"below", "again_s", "again_max_s", "only"}
WATCH_KEYS = {"name", "key", "start_below", "stop_above", "repeat", "repeat_min_ms", "repeat_max_ms", "running"}


def export_setup(cfg: dict) -> dict:
    st = core.get_settings(cfg)
    saved = cfg.get("settings", {})
    out = {"format": FORMAT, "version": 1,
           "profile": next((p["name"] for p in cfg.get("profiles", []) if p["id"] == cfg.get("active_profile")), ""),
           "settings": {k: st[k] for k in core.DEFAULT_SETTINGS if k not in NOT_EXPORTED and k in st}}
    flasks = []
    for sc in cfg.get("slots", []):
        f = {"slot": sc["slot"], "role": sc.get("kind", core.SLOT_KINDS.get(sc["slot"]))}
        if sc.get("delay_min_ms") is not None:
            f["delay_min_ms"], f["delay_max_ms"] = sc["delay_min_ms"], sc.get("delay_max_ms", sc["delay_min_ms"])
        g = sc.get("globe") or {}
        if g.get("box") or g.get("below") is not None:
            f["globe"] = {"below": g.get("below", core.GLOBE_BELOW),
                          "again_s": g.get("again_ms", core.GLOBE_AGAIN_MS) / 1000,
                          "again_max_s": g.get("again_max_ms", g.get("again_ms", core.GLOBE_AGAIN_MS)) / 1000,
                          "only": bool(g.get("only"))}
            if not g.get("box"):
                f["globe"]["linked"] = False
        f["while_running"] = "allow" if sc.get("use_while_running") else "wait"
        f["nearly_over_pct"] = sc.get("refresh_below", core.UTILITY_REFRESH_BELOW)
        flasks.append(f)
    out["flasks"] = flasks
    out["watches"] = [{"name": t["name"], "key": t.get("key", ""), "start_below": t.get("fire_below"),
                       "stop_above": t.get("rearm_above"), "repeat": bool(t.get("repeat")),
                       "repeat_min_ms": t.get("repeat_min_ms"), "repeat_max_ms": t.get("repeat_max_ms"),
                       "running": bool(t.get("running"))} for t in cfg.get("triggers", [])]
    out["macros"] = copy.deepcopy(cfg.get("macros", []))
    _ = saved
    return out


def parse(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):                       # pasted straight from a chat code block
        text = text.strip("`")
        text = text[text.find("{"):] if "{" in text else text
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"That isn't valid setup text (line {e.lineno}, column {e.colno}: {e.msg}).")
    if not isinstance(data, dict):
        raise ValueError("Setup text must be one { ... } block.")
    if data.get("format", FORMAT) != FORMAT:
        raise ValueError("That text is for a different program.")
    return data


def _num(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{what} must be a number (got {v!r}).")
    if not lo <= v <= hi:
        raise ValueError(f"{what} must be between {lo:g} and {hi:g} (got {v:g}).")
    return v


def apply_setup(cfg: dict, data: dict) -> Tuple[dict, List[str], List[str]]:
    """Returns (new cfg, what changes, notes). Raises ValueError with a plain message if anything is wrong
    - then NOTHING is applied."""
    new = copy.deepcopy(cfg)
    changes, notes = [], []
    unknown = set(data) - {"format", "version", "profile", "settings", "flasks", "watches", "macros", "note"}
    if unknown:
        raise ValueError(f"Unknown section(s): {', '.join(sorted(unknown))}.")

    # settings
    s_in = data.get("settings") or {}
    if s_in:
        bad = [k for k in s_in if k not in core.DEFAULT_SETTINGS or k in NOT_EXPORTED]
        if bad:
            raise ValueError(f"Unknown setting(s): {', '.join(bad)}.")
        old = core.get_settings(new)
        st = new.setdefault("settings", {})
        for k, v in s_in.items():
            if k.startswith("hotkey_") and isinstance(v, str):
                v = core.normalize_hotkey(v) if v else ""
            if old.get(k) != v:
                changes.append(f"Setting {k}: {old.get(k)!r} → {v!r}")
            st[k] = v
        problems = core.validate_settings(core.get_settings(new))
        if problems:
            raise ValueError("Settings: " + " ".join(problems))

    # flasks
    for f in data.get("flasks") or []:
        bad = set(f) - FLASK_KEYS
        if bad:
            raise ValueError(f"Flask entry: unknown key(s) {', '.join(sorted(bad))}.")
        slot = f.get("slot")
        sc = next((x for x in new.get("slots", []) if x["slot"] == slot), None)
        if sc is None:
            raise ValueError(f"There's no flask {slot!r} (flasks are 1-5).")
        name = f"Flask {slot}"
        if "role" in f:
            role = ROLE_NAMES.get(str(f["role"]).lower())
            if role is None:
                raise ValueError(f"{name}: role must be one of {', '.join(core.KIND_NAMES.values())}.")
            if sc.get("kind") != role:
                changes.append(f"{name}: role {core.KIND_NAMES.get(sc.get('kind'), sc.get('kind'))} → {core.KIND_NAMES[role]}")
            sc["kind"] = role
        if "delay_min_ms" in f or "delay_max_ms" in f:
            lo = _num(f.get("delay_min_ms", f.get("delay_max_ms")), 0, 10000, f"{name} delay_min_ms")
            hi = _num(f.get("delay_max_ms", lo), 0, 10000, f"{name} delay_max_ms")
            if hi < lo:
                raise ValueError(f"{name}: delay_max_ms can't be less than delay_min_ms.")
            sc["delay_min_ms"], sc["delay_max_ms"] = int(lo), int(hi)
            changes.append(f"{name}: press delay {int(lo)}-{int(hi)} ms")
        if "globe" in f:
            g_in = f["globe"] or {}
            bad = set(g_in) - GLOBE_KEYS - {"linked"}
            if bad:
                raise ValueError(f"{name} globe: unknown key(s) {', '.join(sorted(bad))}.")
            g = sc.get("globe") or {}
            if "below" in g_in:
                g["below"] = _num(g_in["below"], 1, 99, f"{name} globe below")
            if "again_s" in g_in:
                g["again_ms"] = int(_num(g_in["again_s"], 0.02, 60, f"{name} globe again_s") * 1000)
                g.setdefault("again_max_ms", g["again_ms"])
            if "again_max_s" in g_in:
                g["again_max_ms"] = int(_num(g_in["again_max_s"], 0.02, 60, f"{name} globe again_max_s") * 1000)
            if g.get("again_max_ms", 0) < g.get("again_ms", 0):
                g["again_max_ms"] = g["again_ms"]
            if "only" in g_in:
                if g_in["only"]:
                    g["only"] = True
                else:
                    g.pop("only", None)
            sc["globe"] = g
            desc = (f"below {g.get('below', core.GLOBE_BELOW):g}%, again after "
                    f"{g.get('again_ms', core.GLOBE_AGAIN_MS) / 1000:g}-{g.get('again_max_ms', g.get('again_ms', core.GLOBE_AGAIN_MS)) / 1000:g} s"
                    + (", ONLY when the globe is low" if g.get("only") else ""))
            changes.append(f"{name}: globe {desc}")
            if not g.get("box"):
                notes.append(f"{name} isn't linked to a globe yet - use 'Link to a globe…' on its name menu; "
                             "these numbers are kept for it.")
        if "while_running" in f:
            wr = f["while_running"]
            if wr not in ("wait", "allow"):
                raise ValueError(f"{name}: while_running must be \"wait\" or \"allow\".")
            if wr == "allow":
                sc["use_while_running"] = True
            else:
                sc.pop("use_while_running", None)
            changes.append(f"{name}: while running → {'can be used anyway' if wr == 'allow' else 'wait until nearly over'}")
        if "nearly_over_pct" in f:
            sc["refresh_below"] = _num(f["nearly_over_pct"], 1, 100, f"{name} nearly_over_pct")
            changes.append(f"{name}: nearly over = less than {sc['refresh_below']:g}% left")

    # watches (matched by name; new names become new, uncalibrated watches)
    for w in data.get("watches") or []:
        bad = set(w) - WATCH_KEYS
        if bad:
            raise ValueError(f"Watch entry: unknown key(s) {', '.join(sorted(bad))}.")
        if not w.get("name"):
            raise ValueError("Every watch needs a \"name\".")
        t = next((x for x in new.setdefault("triggers", []) if x["name"].lower() == str(w["name"]).lower()), None)
        if t is None:
            t = core.new_trigger(new)
            t["name"] = str(w["name"])
            new["triggers"].append(t)
            changes.append(f"New watch “{t['name']}”")
            notes.append(f"Watch “{t['name']}” is new - click its Calibrate button to pick its area and colour.")
        name = f"Watch “{t['name']}”"
        if "key" in w:
            k = core.normalize_hotkey(str(w["key"]))
            if not k:
                raise ValueError(f"{name}: key {w['key']!r} isn't a key the app knows.")
            t["key"] = k
        if "start_below" in w:
            t["fire_below"] = _num(w["start_below"], 0, 100, f"{name} start_below")
        if "stop_above" in w:
            t["rearm_above"] = _num(w["stop_above"], 0, 100, f"{name} stop_above")
        if t.get("rearm_above", 50) <= t.get("fire_below", 20):
            raise ValueError(f"{name}: stop_above must be higher than start_below.")
        if "repeat" in w:
            t["repeat"] = bool(w["repeat"])
        for k2, fk in (("repeat_min_ms", "repeat_min_ms"), ("repeat_max_ms", "repeat_max_ms")):
            if k2 in w:
                t[fk] = int(_num(w[k2], 20, 60000, f"{name} {k2}"))
        if t.get("repeat_max_ms", 0) < t.get("repeat_min_ms", 0):
            raise ValueError(f"{name}: repeat_max_ms can't be less than repeat_min_ms.")
        if "running" in w:
            t["running"] = bool(w["running"]) and bool(t.get("box"))
            if w["running"] and not t.get("box"):
                notes.append(f"{name} can't run until it's calibrated.")
        t["enabled"] = True
        changes.append(f"{name}: key {core.hotkey_label(t['key'])}, starts below {t['fire_below']:g}%, stops above "
                       f"{t['rearm_above']:g}%" + (f", repeats every {t['repeat_min_ms']}-{t['repeat_max_ms']} ms"
                                                    if t.get("repeat") else ", once"))

    # macros (matched by name: replaced, keeping their place; new names are added)
    for m_in in data.get("macros") or []:
        m = _clean_macro(m_in, new)
        old = next((x for x in new.setdefault("macros", []) if x["name"].lower() == m["name"].lower()), None)
        if old is not None:
            m["id"] = old["id"]
            new["macros"][new["macros"].index(old)] = m
            changes.append(f"Macro “{m['name']}” replaced")
        else:
            new["macros"].append(m)
            changes.append(f"New macro “{m['name']}”")
    return new, changes, notes


def _clean_macro(m_in: dict, cfg: dict) -> dict:
    if not isinstance(m_in, dict) or not m_in.get("name"):
        raise ValueError("Every macro needs a \"name\".")
    name = str(m_in["name"])
    m = mc.new_macro(cfg.get("macros", []), name)
    st_in = m_in.get("start") or {}
    m["enabled"] = bool(m_in.get("enabled", True))
    st = m["start"]
    for k, v in st_in.items():
        st[k] = copy.deepcopy(v)
    if st.get("type") not in mc.START_TYPES:
        raise ValueError(f"Macro “{name}”: start type must be one of {', '.join(mc.START_TYPES)}.")
    if st.get("key"):
        k = core.normalize_hotkey(str(st["key"])) if st["key"] not in mc.MOUSE_KEY_NAMES else st["key"]
        if not k:
            raise ValueError(f"Macro “{name}”: start key {st['key']!r} isn't a key the app knows.")
        st["key"] = k
    if st.get("type") == "when":
        st["cond"] = _clean_cond(st.get("cond"), name)
    for lst in ("steps", "hold_steps", "release_steps"):
        if lst in m_in:
            m[lst] = [_clean_step(s, name) for s in m_in[lst]]
    return m


def _clean_cond(c, name):
    if not isinstance(c, dict) or c.get("kind") not in mc.COND_KINDS:
        raise ValueError(f"Macro “{name}”: each check needs a kind: {', '.join(mc.COND_KINDS)}.")
    out = mc.new_cond(c["kind"])
    out.update(copy.deepcopy(c))
    return out


def _clean_step(s, name):
    if not isinstance(s, dict) or s.get("type") not in mc.STEP_KINDS:
        raise ValueError(f"Macro “{name}”: each step needs a type: {', '.join(mc.STEP_KINDS)}.")
    out = mc.new_step(s["type"])
    for k, v in s.items():
        if k == "id":
            continue
        if k in ("steps", "then", "else", "on_timeout"):
            out[k] = [_clean_step(x, name) for x in v]
        elif k == "cond":
            out[k] = _clean_cond(v, name)
        elif k == "key" and v:
            kk = core.normalize_hotkey(str(v)) or ("+".join(mc.key_parts(str(v))) if mc.key_parts(str(v)) else "")
            if not kk:
                raise ValueError(f"Macro “{name}”: key {v!r} isn't a key the app knows.")
            out[k] = kk
        else:
            out[k] = copy.deepcopy(v)
    return out


def backup(cfg: dict) -> str:
    """Saves the current profile before an import; returns the file name."""
    d = core.profile_dir()
    d.mkdir(parents=True, exist_ok=True)
    name = f"before_import_{time.strftime('%Y%m%d_%H%M%S')}.json"
    (d / name).write_text(json.dumps(export_setup(cfg), indent=1), encoding="utf-8")
    return name
