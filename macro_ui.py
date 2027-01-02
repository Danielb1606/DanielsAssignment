"""Daniels Macro Recorder - the Macros page, step editor, colour checks, screen picker, recorder and
the Settings page. All colours/fonts come from gui's theme names (gui.X is read at draw time, so every
theme works)."""

from __future__ import annotations

import copy
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

import daniels_assignment as core
import gui as G
import macros as mc
import themes


def group_colour(step_type: str) -> str:
    return {"key": G.STEP_KEY, "mouse": G.STEP_MOUSE, "wait": G.STEP_WAIT, "cond": G.STEP_COND,
            "loop": G.STEP_LOOP, "start": G.STEP_START}[mc.STEP_GROUP.get(step_type, "wait")]


def label(parent, text, fg=None, font=None, bg=None, **kw):
    return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=fg or G.TEXT, font=font or G.FONT, **kw)


def entry(parent, var, width=8):
    return tk.Entry(parent, textvariable=var, width=width, bg=G.PANEL_2, fg=G.TEXT, insertbackground=G.TEXT,
                    relief="flat", font=G.FONT, highlightthickness=1, highlightbackground=G.BORDER,
                    highlightcolor=G.GOLD)


def check(parent, text, var, cmd=None):
    bg = parent.cget("bg")
    return tk.Checkbutton(parent, text=text, variable=var, command=cmd, bg=bg, fg=G.TEXT, selectcolor=G.PANEL_2,
                          activebackground=bg, activeforeground=G.TEXT, font=G.FONT, highlightthickness=0)


def combo(parent, values: Dict[str, str], current: str, width=24, cmd=None) -> Tuple[ttk.Combobox, Callable[[], str]]:
    keys = list(values)
    var = tk.StringVar(value=values.get(current, values[keys[0]]))
    cb = ttk.Combobox(parent, textvariable=var, values=[values[k] for k in keys], state="readonly", width=width,
                      style="Dark.TCombobox", font=G.FONT)
    if cmd:
        cb.bind("<<ComboboxSelected>>", lambda _e: cmd())

    def get():
        return next((k for k in keys if values[k] == var.get()), keys[0])
    return cb, get


def num(var: tk.StringVar, default: float = 0, lo: Optional[float] = None, hi: Optional[float] = None, integer=True):
    try:
        v = float(var.get().strip())
    except ValueError:
        v = default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return int(round(v)) if integer else v


# ================================================================ screen picker
class ScreenPick(tk.Toplevel):
    """Pick from a picture of the game: a point (pixel colour + position), a box, or a box and then
    colours inside it. The magnifier shows the exact pixel. Results are in picture (= window or
    screen) coordinates."""

    def __init__(self, parent, img: np.ndarray, mode: str, title: str = "Pick on screen",
                 box: Optional[List[int]] = None, colours: Optional[List] = None):
        super().__init__(parent, bg=G.BG)
        self.title(f"{core.APP} | {title}")
        self.transient(parent)
        self.grab_set()
        self.img, self.mode = img, mode           # mode: point | box | box_colours
        self.result = None
        self.box = box if box and self._fits(box) else None
        self.colours: List[List[int]] = [list(c) for c in (colours or [])]
        self.stage = "box" if mode in ("box", "box_colours") and not (mode == "box_colours" and self.box) else (
            "colours" if mode == "box_colours" else "point")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.max_w, self.max_h = sw - 80, sh - 230        # as big as the screen allows: exact pixels
        self.geometry("+20+10")
        self.head = label(self, "", fg=G.GOLD, font=G.H_FONT)
        self.head.pack(anchor="w", padx=16, pady=(12, 0))
        self.instr = label(self, "", font=(G.FONT_FAMILY, 11), justify="left", wraplength=900)
        self.instr.pack(anchor="w", padx=16)
        self.canvas = tk.Canvas(self, bg=G.IMG_BG, highlightthickness=0, cursor="crosshair")
        self.canvas.pack(padx=16, pady=8)
        self.canvas.bind("<ButtonPress-1>", self._down)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._up)
        G.Loupe(self.canvas, lambda: self.img, self._to_img, lambda: self.stage in ("point", "colours"))
        self.swatches = tk.Frame(self, bg=G.BG)
        self.swatches.pack(fill="x", padx=16)
        bar = tk.Frame(self, bg=G.BG)
        bar.pack(fill="x", padx=16, pady=(6, 14))
        G.button(bar, "Cancel", self.destroy, kind="ghost").pack(side="left")
        self.back_btn = G.button(bar, "◀  Redraw box", self._redraw)
        self.undo_btn = G.button(bar, "Undo colour", self._undo, kind="ghost")
        self.ok_btn = G.button(bar, "Use this", self._ok, kind="primary")
        self.ok_btn.pack(side="right")
        self._drag0 = None
        self._render()

    def _fits(self, b):
        x, y, w, h = b
        return w > 0 and h > 0 and x >= 0 and y >= 0 and x + w <= self.img.shape[1] and y + h <= self.img.shape[0]

    def _view_region(self):
        if self.stage == "colours" and self.box:
            x, y, w, h = self.box
            pad = max(6, int(max(w, h) * 0.15))
            x0, y0 = max(0, x - pad), max(0, y - pad)
            x1, y1 = min(self.img.shape[1], x + w + pad), min(self.img.shape[0], y + h + pad)
            return [x0, y0, x1 - x0, y1 - y0]
        return [0, 0, self.img.shape[1], self.img.shape[0]]

    def _render(self):
        self.region = self._view_region()
        x, y, w, h = self.region
        crop = self.img[y:y + h, x:x + w].copy()
        if self.stage == "colours" and self.colours:
            hit = mc.match_colours(crop, self.colours, getattr(self, "sim", core.DEFAULT_SIMILARITY))
            crop[hit] = (crop[hit] * 0.4 + np.array([255, 0, 255]) * 0.6).astype(np.uint8)
        s = min(self.max_w / w, self.max_h / h, 8.0)
        self.scale = s
        disp = cv2.resize(crop, (max(1, int(w * s)), max(1, int(h * s))),
                          interpolation=cv2.INTER_NEAREST if s > 1 else cv2.INTER_AREA)
        self._photo = G.to_photo(disp, disp.shape[1], disp.shape[0])
        self.canvas.config(width=disp.shape[1], height=disp.shape[0])
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self._photo, anchor="nw")
        if self.box and self.stage != "point":
            bx, by, bw, bh = self.box
            self.canvas.create_rectangle((bx - x) * s, (by - y) * s, (bx + bw - x) * s, (by + bh - y) * s,
                                         outline=G.GOLD, width=2)
        if self.stage == "box":
            self.head.config(text="Draw a box")
            self.instr.config(text="Drag a box around the area to check." +
                              (" Then you'll click the colour(s) inside it." if self.mode == "box_colours" else ""))
        elif self.stage == "colours":
            self.head.config(text="Click the colour")
            self.instr.config(text="Click the colour to look for (the magnifier shows the exact pixel). Click more "
                              "shades if it changes (lighter / darker parts) - any of them counts. Pink = matching.")
        else:
            self.head.config(text="Click a pixel")
            self.instr.config(text="Click the exact pixel to check. Its position and colour are both saved.")
        for b in (self.back_btn, self.undo_btn):
            b.pack_forget()
        if self.stage == "colours":
            self.back_btn.pack(side="left", padx=8)
            self.undo_btn.pack(side="left")
        for w_ in self.swatches.winfo_children():
            w_.destroy()
        for c in self.colours:
            tk.Label(self.swatches, text="  ", bg=mc.bgr_to_hex(c), width=3).pack(side="left", padx=2)
            label(self.swatches, mc.bgr_to_hex(c), fg=G.MUTED, font=G.SMALL).pack(side="left", padx=(0, 8))
        G.set_button(self.ok_btn, enabled=(self.stage == "box" and self.box is not None and self.mode == "box")
                     or (self.stage == "colours" and bool(self.colours)) or (self.stage == "point" and self.result is not None))

    def _to_img(self, cx, cy):
        x, y, _w, _h = self.region
        return int(x + cx / self.scale), int(y + cy / self.scale)

    def _down(self, e):
        if self.stage == "box":
            self._drag0 = self._to_img(e.x, e.y)
        elif self.stage == "colours":
            ix, iy = self._to_img(e.x, e.y)
            if 0 <= ix < self.img.shape[1] and 0 <= iy < self.img.shape[0]:
                self.colours.append([int(v) for v in self.img[iy, ix]])
                self._render()
        elif self.stage == "point":
            ix, iy = self._to_img(e.x, e.y)
            if 0 <= ix < self.img.shape[1] and 0 <= iy < self.img.shape[0]:
                self.result = {"x": ix, "y": iy, "colour": [int(v) for v in self.img[iy, ix]]}
                self._render()
                s = self.scale
                self.canvas.create_oval(e.x - 6, e.y - 6, e.x + 6, e.y + 6, outline=G.GOLD, width=2)
                self.instr.config(text=f"Picked {ix},{iy}  {mc.bgr_to_hex(self.result['colour'])}. Click again to change.")

    def _drag(self, e):
        if self.stage != "box" or self._drag0 is None:
            return
        x0, y0 = self._drag0
        x1, y1 = self._to_img(e.x, e.y)
        self.box = [min(x0, x1), min(y0, y1), max(1, abs(x1 - x0)), max(1, abs(y1 - y0))]
        self.box = [max(0, self.box[0]), max(0, self.box[1]),
                    min(self.box[2], self.img.shape[1] - max(0, self.box[0])),
                    min(self.box[3], self.img.shape[0] - max(0, self.box[1]))]
        self._render()

    def _up(self, e):
        if self.stage == "box" and self.box and self.box[2] >= 2 and self.box[3] >= 2 and self.mode == "box_colours":
            self.stage = "colours"
            self._render()
        self._drag0 = None

    def _redraw(self):
        self.stage, self.box = "box", None
        self._render()

    def _undo(self):
        if self.colours:
            self.colours.pop()
            self._render()

    def _ok(self):
        if self.mode == "point":
            if self.result is None:
                return
        elif self.mode == "box":
            if not self.box:
                return
            self.result = {"box": list(self.box)}
        else:
            if not (self.box and self.colours):
                return
            self.result = {"box": list(self.box), "colours": self.colours}
        self.destroy()


# ================================================================ condition editor
class CondEditor(tk.Frame):
    """Edits one colour check (in place). Shows a live reading while the dialog is open."""

    def __init__(self, parent, app, cond: dict):
        super().__init__(parent, bg=G.PANEL)
        self.app, self.c = app, cond
        r = tk.Frame(self, bg=G.PANEL)
        r.pack(fill="x", pady=3)
        label(r, "Check", fg=G.GOLD, font=G.H_FONT, width=12, anchor="w").pack(side="left")
        self.kind_cb, self.kind_get = combo(r, mc.COND_KINDS, cond["kind"], width=26, cmd=self._kind_changed)
        self.kind_cb.pack(side="left")
        self.neg = tk.BooleanVar(value=bool(cond.get("negate")))
        check(r, "NOT (true when it doesn't match)", self.neg).pack(side="left", padx=12)
        self.body = tk.Frame(self, bg=G.PANEL)
        self.body.pack(fill="x")
        lr = tk.Frame(self, bg=G.PANEL)
        lr.pack(fill="x", pady=(6, 2))
        self.light = tk.Label(lr, text="●", bg=G.PANEL, fg=G.GREY, font=(G.FONT_BOLD, 14))
        self.light.pack(side="left")
        self.live = label(lr, "Live reading: -", fg=G.MUTED)
        self.live.pack(side="left", padx=6)
        self._build_body()
        self.after(400, self._tick)

    def _kind_changed(self):
        k = self.kind_get()
        if k != self.c["kind"]:
            keep = {"negate": self.c.get("negate"), "coords": self.c.get("coords", "window")}
            fresh = mc.new_cond(k)
            if k in ("area", "find", "image") and self.c.get("box"):
                fresh["box"] = self.c.get("box")
            if self.c.get("colours") and k not in ("trigger", "image"):
                fresh["colours"] = self.c["colours"]
            self.c.clear()
            self.c.update(fresh)
            self.c.update(keep)
        self._build_body()

    def _row(self, title):
        r = tk.Frame(self.body, bg=G.PANEL)
        r.pack(fill="x", pady=3)
        label(r, title, fg=G.MUTED, width=16, anchor="w").pack(side="left")
        return r

    def _build_body(self):
        for w in self.body.winfo_children():
            w.destroy()
        c, k = self.c, self.c["kind"]
        self.vars = {}
        if k == "trigger":
            srcs = {}
            for t in self.app.cfg.get("triggers", []):
                srcs[f"trigger:{t['id']}"] = f"Watch: {t.get('name') or t['id']}"
            for s in self.app.cfg.get("slots", []):
                if (s.get("globe") or {}).get("box"):
                    srcs[f"globe:{s['slot']}"] = f"Flask {s['slot']}'s globe link"
            if not srcs:
                label(self.body, "You haven't set up any watches or globe links yet (Watches page / a flask's menu).",
                      fg=G.ORANGE).pack(anchor="w", pady=4)
                return
            cur = f"{c.get('source', 'trigger')}:{c.get('ref')}"
            r = self._row("Use")
            self.src_cb, self.src_get = combo(r, srcs, cur, width=30)
            self.src_cb.pack(side="left")
            r = self._row("True when it's")
            self.op_cb, self.op_get = combo(r, {"below": "below", "above": "at least"}, c.get("op", "below"), width=10)
            self.op_cb.pack(side="left")
            self.vars["value"] = tk.StringVar(value=str(c.get("value", 30)))
            entry(r, self.vars["value"], 6).pack(side="left", padx=6)
            label(r, "% showing").pack(side="left")
            return
        r = self._row("Measured from")
        self.coord_cb, self.coord_get = combo(r, {"window": "Game window", "screen": "Whole screen"},
                                              c.get("coords", "window"), width=16)
        self.coord_cb.pack(side="left")
        if k == "pixel":
            r = self._row("Pixel")
            self.vars["x"] = tk.StringVar(value=str(c.get("x", 0)))
            self.vars["y"] = tk.StringVar(value=str(c.get("y", 0)))
            label(r, "x").pack(side="left")
            entry(r, self.vars["x"], 6).pack(side="left", padx=4)
            label(r, "y").pack(side="left")
            entry(r, self.vars["y"], 6).pack(side="left", padx=4)
            G.button(r, "Pick on screen…", self._pick_point, font=G.SMALL, pady=3).pack(side="left", padx=8)
        elif k == "image":
            self._build_picture_body()
            return
        else:
            r = self._row("Area")
            self.box_lbl = label(r, self._box_text(), fg=G.TEXT)
            self.box_lbl.pack(side="left")
            G.button(r, "Pick on screen…", self._pick_box, font=G.SMALL, pady=3).pack(side="left", padx=8)
        r = self._row("Colour(s)")
        self.sw = tk.Frame(r, bg=G.PANEL)
        self.sw.pack(side="left")
        self._swatches()
        self.vars["hex"] = tk.StringVar()
        entry(r, self.vars["hex"], 9).pack(side="left", padx=(8, 2))
        G.button(r, "+ hex", self._add_hex, kind="ghost", font=G.SMALL, pady=2).pack(side="left")
        G.button(r, "Live pick", self._live_pick, kind="ghost", font=G.SMALL, pady=2).pack(side="left", padx=4)
        G.button(r, "Clear", self._clear_colours, kind="ghost", font=G.SMALL, pady=2).pack(side="left")
        r = self._row("Similarity")
        self.vars["similarity"] = tk.StringVar(value=str(c.get("similarity", core.DEFAULT_SIMILARITY)))
        entry(r, self.vars["similarity"], 5).pack(side="left")
        label(r, "1 = exact … 100 = loose (shading and shimmer count)", fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)
        if k == "area":
            r = self._row("True when it's")
            self.op_cb, self.op_get = combo(r, {"below": "below", "above": "at least"}, c.get("op", "below"), width=10)
            self.op_cb.pack(side="left")
            self.vars["value"] = tk.StringVar(value=str(c.get("value", 30)))
            entry(r, self.vars["value"], 6).pack(side="left", padx=6)
            label(r, "% of the area").pack(side="left")
        if k == "find":
            r = self._row("At least")
            self.vars["min_pixels"] = tk.StringVar(value=str(c.get("min_pixels", 3)))
            entry(r, self.vars["min_pixels"], 6).pack(side="left")
            label(r, "matching pixels  (its spot can be used by a following click / move: 'Where a colour was found')",
                  fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)

    # -- picture anywhere in area
    def _build_picture_body(self):
        c = self.c
        r = self._row("Picture")
        self.pic_img = tk.Label(r, bg=G.IMG_BG, text="none yet", fg=G.ORANGE, font=G.SMALL, padx=6, pady=4)
        self.pic_img.pack(side="left")
        G.button(r, "Grab the picture…", self._grab_picture, font=G.SMALL, pady=3).pack(side="left", padx=8)
        self._show_picture()
        r = self._row("Search in area")
        self.box_lbl = label(r, self._box_text(), fg=G.TEXT)
        self.box_lbl.pack(side="left")
        G.button(r, "Pick on screen…", self._pick_area, font=G.SMALL, pady=3).pack(side="left", padx=8)
        label(self.body, "The picture can turn up anywhere inside this area. A smaller area is checked faster.",
              fg=G.MUTED, font=G.SMALL).pack(anchor="w", padx=(118, 0))
        r = self._row("Alike enough at")
        self.vars["similarity"] = tk.StringVar(value=str(c.get("similarity", 85)))
        entry(r, self.vars["similarity"], 5).pack(side="left")
        label(r, "%   100 = identical · 85 = normal · 70 = loose (allows small differences)",
              fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)
        self.vars["shape_only"] = tk.BooleanVar(value=bool(c.get("shape_only")))
        self.vars["sizes"] = tk.BooleanVar(value=bool(c.get("sizes")))
        r = self._row("")
        check(r, "Shape only (ignore colour / brightness changes)", self.vars["shape_only"]).pack(side="left")
        r = self._row("")
        check(r, "Also find it slightly bigger or smaller (±10%, a bit slower)", self.vars["sizes"]).pack(side="left")
        label(self.body, "Where it's found can be used by a following click or move: 'Where a colour / picture "
                         "was found'.", fg=G.MUTED, font=G.SMALL).pack(anchor="w", padx=(118, 0), pady=(2, 0))

    def _show_picture(self):
        pic = mc.Conditions(self.app.macro_screen, self.app.cfg).picture(self.c.get("pic", ""))
        if pic is None:
            self.pic_img.config(image="", text="none yet", fg=G.ORANGE)
            return
        h, w = pic.shape[:2]
        sc = min(1.0, 160 / max(w, 1), 70 / max(h, 1))
        if sc < 1:
            pic = cv2.resize(pic, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_AREA)
        elif max(w, h) < 40:                              # tiny pictures shown bigger so they can be seen
            f = max(1, 40 // max(w, h))
            pic = cv2.resize(pic, (w * f, h * f), interpolation=cv2.INTER_NEAREST)
        self._pic_photo = G.to_photo(pic, pic.shape[1], pic.shape[0])
        self.pic_img.config(image=self._pic_photo, text=f"  {w}×{h}", compound="left", fg=G.MUTED)

    def _grab_picture(self):
        img = self._capture()
        if img is None:
            return
        d = ScreenPick(self.winfo_toplevel(), img, "box", "Drag a box tightly around the picture to look for")
        self.wait_window(d)
        if not d.result:
            return
        x, y, w, h = d.result["box"]
        crop = img[y:y + h, x:x + w].copy()
        if crop.size == 0 or min(w, h) < 4:
            messagebox.showinfo(core.APP, "That's too small - drag a box of at least 4×4 pixels.", parent=self)
            return
        if mc.picture_detail(crop) < 3:
            messagebox.showinfo(core.APP, "That picture is one flat colour, so it can't be told apart from anything "
                                "else that colour. Grab something with more detail, or use an 'Area colour %' / "
                                "'Colour anywhere' check instead.", parent=self)
            return
        self.c["pic"] = mc.save_picture(crop)
        if not self.c.get("box"):
            # until an area is picked: around where it was grabbed, with room to move (3x its size each way)
            ih, iw = img.shape[:2]
            bx, by = max(0, x - w * 3), max(0, y - h * 3)
            self.c["box"] = [bx, by, min(iw, x + w * 4) - bx, min(ih, y + h * 4) - by]
            self.box_lbl.config(text=self._box_text() + "  (around where you grabbed it - pick your own)")
        self._show_picture()

    def _pick_area(self):
        img = self._capture()
        if img is None:
            return
        d = ScreenPick(self.winfo_toplevel(), img, "box", "Drag a box around the area where the picture can appear",
                       box=self.c.get("box"))
        self.wait_window(d)
        if d.result:
            self.c["box"] = d.result["box"]
            self.box_lbl.config(text=self._box_text())

    def _box_text(self):
        b = self.c.get("box")
        return f"{b[2]}×{b[3]} at {b[0]},{b[1]}" if b else "not picked yet"

    def _swatches(self):
        for w in self.sw.winfo_children():
            w.destroy()
        cols = self.c.get("colours", [])
        if not cols:
            label(self.sw, "none yet", fg=G.ORANGE).pack(side="left")
        for col in cols[:8]:
            tk.Label(self.sw, text="  ", bg=mc.bgr_to_hex(col), width=2).pack(side="left", padx=1)

    def _add_hex(self):
        bgr = mc.hex_to_bgr(self.vars["hex"].get())
        if bgr is None:
            messagebox.showinfo(core.APP, "Type a colour like #3A6FD8.", parent=self)
            return
        self.c.setdefault("colours", []).append(bgr)
        self.vars["hex"].set("")
        self._swatches()

    def _clear_colours(self):
        self.c["colours"] = []
        self._swatches()

    def _capture(self) -> Optional[np.ndarray]:
        top = self.winfo_toplevel()
        top.withdraw()
        try:
            self.app.update()
            img = self.app._capture_for_macro(self.coord_get() if hasattr(self, "coord_get") else "window")
        finally:
            top.deiconify()
            top.lift()
        return img

    def _pick_point(self):
        img = self._capture()
        if img is None:
            return
        d = ScreenPick(self.winfo_toplevel(), img, "point", "Pick a pixel")
        self.wait_window(d)
        if d.result:
            self.vars["x"].set(str(d.result["x"]))
            self.vars["y"].set(str(d.result["y"]))
            self.c["colours"] = [d.result["colour"]]
            self._swatches()

    def _pick_box(self):
        img = self._capture()
        if img is None:
            return
        d = ScreenPick(self.winfo_toplevel(), img, "box_colours", "Pick the area and colour",
                       box=self.c.get("box"), colours=self.c.get("colours"))
        self.wait_window(d)
        if d.result:
            self.c["box"] = d.result["box"]
            self.c["colours"] = d.result["colours"]
            self.box_lbl.config(text=self._box_text())
            self._swatches()

    def _live_pick(self):
        key = core.hotkey_label(core.get_settings(self.app.cfg).get("hotkey_pick", ""))
        if not key or key == "None":
            messagebox.showinfo(core.APP, "Set a 'Pick the colour under the mouse' hotkey in Settings first.", parent=self)
            return

        def got(x, y, bgr):
            self.c.setdefault("colours", []).append(bgr)
            if self.c["kind"] == "pixel":
                org = (0, 0) if self.c.get("coords") == "screen" else (self.app.macro_screen.window_origin() or (0, 0))
                self.vars["x"].set(str(x - org[0]))
                self.vars["y"].set(str(y - org[1]))
                self.c["colours"] = [bgr]
            self._swatches()
            self.app.write_log(f"Picked {mc.bgr_to_hex(bgr)} at {x},{y}.")
        self.app.arm_live_pick(got)
        self.live.config(text=f"Move the mouse over the colour in your program and press {key}.", fg=G.GOLD)

    def apply(self) -> List[str]:
        """Copy the fields into the condition; returns problems (empty = fine)."""
        c, k, errs = self.c, self.c["kind"], []
        c["negate"] = bool(self.neg.get())
        if k == "trigger":
            if not hasattr(self, "src_get"):
                return ["Set up a watch or globe link first."]
            src, ref = self.src_get().split(":")
            c["source"], c["ref"] = src, int(ref)
            c["op"] = self.op_get()
            c["value"] = num(self.vars["value"], 30, 0, 100, integer=False)
            return errs
        c["coords"] = self.coord_get()
        if k == "image":
            c["similarity"] = num(self.vars["similarity"], 85, 1, 100)
            c["shape_only"] = bool(self.vars["shape_only"].get())
            c["sizes"] = bool(self.vars["sizes"].get())
            if not c.get("pic"):
                errs.append("Grab the picture to look for.")
            if not c.get("box"):
                errs.append("Pick the area to search in.")
            return errs
        c["similarity"] = num(self.vars["similarity"], core.DEFAULT_SIMILARITY, 1, 100)
        if k == "pixel":
            c["x"], c["y"] = num(self.vars["x"]), num(self.vars["y"])
        elif not c.get("box"):
            errs.append("Pick the area on screen.")
        if not c.get("colours"):
            errs.append("Pick at least one colour.")
        if k == "area":
            c["op"] = self.op_get()
            c["value"] = num(self.vars["value"], 30, 0, 100, integer=False)
        if k == "find":
            c["min_pixels"] = num(self.vars["min_pixels"], 3, 1)
        return errs

    def _tick(self):
        if not self.winfo_exists():
            return
        try:
            probe = copy.deepcopy(self.c)
            tmp_errs = []
            if probe["kind"] != "trigger" and hasattr(self, "vars"):
                if "similarity" in self.vars:
                    probe["similarity"] = num(self.vars["similarity"], 85 if probe["kind"] == "image"
                                              else core.DEFAULT_SIMILARITY, 1, 100)
                if probe["kind"] == "image":
                    probe["shape_only"] = bool(self.vars["shape_only"].get())
                    probe["sizes"] = bool(self.vars["sizes"].get())
                if probe["kind"] == "pixel" and "x" in self.vars:
                    probe["x"], probe["y"] = num(self.vars["x"]), num(self.vars["y"])
                if "value" in self.vars:
                    probe["value"] = num(self.vars["value"], 30, 0, 100, integer=False)
                    probe["op"] = self.op_get()
                if hasattr(self, "coord_get"):
                    probe["coords"] = self.coord_get()
            elif probe["kind"] == "trigger" and hasattr(self, "src_get"):
                src, ref = self.src_get().split(":")
                probe.update(source=src, ref=int(ref), op=self.op_get(), value=num(self.vars["value"], 30, 0, 100, False))
            probe["negate"] = bool(self.neg.get())
            conds = mc.Conditions(self.app.macro_screen, self.app.cfg)
            v, found = conds.value(probe)
            ok, _ = conds.evaluate(probe)
            if not self.live.cget("text").startswith("Move the mouse"):
                if v is None:
                    self.live.config(text="Live reading: can't read it (game window not open, or nothing picked yet)",
                                     fg=G.MUTED)
                else:
                    unit = {"pixel": "", "find": " matching pixels", "area": "% of area", "trigger": "%",
                            "image": "% alike (best spot)"}[probe["kind"]]
                    shown = ("matches" if v > 0 else "doesn't match") if probe["kind"] == "pixel" else f"{v:.0f}{unit}"
                    if probe["kind"] == "image" and found:
                        shown += f" at {found[0]},{found[1]}"
                    self.live.config(text=f"Live reading: {shown}  →  {'TRUE' if ok else 'false'}",
                                     fg=G.GREEN if ok else G.MUTED)
            self.light.config(fg=G.GREEN if ok else G.GREY)
        except Exception:
            pass
        self.after(400, self._tick)


class TextDialog(tk.Toplevel):
    """Export (read-only text + Copy) or Import (paste -> Check -> Import)."""

    def __init__(self, parent, app, mode: str, text: str = ""):
        super().__init__(parent, bg=G.BG)
        import setup_io
        self.io, self.app, self.mode = setup_io, app, mode
        self.title(f"{core.APP} | {'Import setup' if mode == 'import' else 'Export setup'}")
        self.transient(parent)
        self.geometry("860x640")
        self.after_idle(lambda: G.center_over(self, parent.winfo_toplevel()))
        self.result = None
        label(self, "Import setup" if mode == "import" else "Your setup as text", fg=G.GOLD, font=G.TITLE_FONT,
              bg=G.BG).pack(anchor="w", padx=16, pady=(12, 0))
        label(self, "Paste the setup text below, then Check." if mode == "import" else
              "Copy this and paste it to Claude (or keep it as a backup). Calibration isn't in it.",
              fg=G.MUTED, bg=G.BG).pack(anchor="w", padx=16)
        bar = tk.Frame(self, bg=G.BG)
        bar.pack(side="bottom", fill="x", padx=16, pady=(4, 14))
        self.txt = tk.Text(self, bg=G.PANEL_2, fg=G.TEXT, insertbackground=G.TEXT, font=(G.MONO, 10), relief="flat",
                           highlightthickness=1, highlightbackground=G.BORDER, highlightcolor=G.GOLD, wrap="none",
                           height=14, undo=True)
        self.txt.pack(fill="both", expand=True, padx=16, pady=6)
        if text:
            self.txt.insert("1.0", text)
        if mode == "import":
            self.report = tk.Text(self, bg=G.PANEL, fg=G.TEXT, font=(G.FONT_FAMILY, 10), relief="flat", height=9,
                                  highlightthickness=1, highlightbackground=G.BORDER, wrap="word")
            self.report.pack(fill="x", padx=16, pady=(0, 4))
            self.report.tag_configure("bad", foreground=G.RED)
            self.report.tag_configure("note", foreground=G.ORANGE)
            self.report.tag_configure("head", foreground=G.GOLD)
            self.report.insert("1.0", "Nothing checked yet.")
            self.report.config(state="disabled")
            self.go_btn = G.button(bar, "⇩  Import", self._import, kind="primary")
            self.go_btn.pack(side="right")
            G.set_button(self.go_btn, enabled=False)
            G.button(bar, "Check", self._check).pack(side="right", padx=8)
            G.button(bar, "Paste", self._paste).pack(side="left")
            self.txt.bind("<<Modified>>", self._edited)
        else:
            self.txt.config(state="disabled")
            G.button(bar, "Copy to clipboard", self._copy, kind="primary").pack(side="right")
        G.button(bar, "Close" if mode == "export" else "Cancel", self.destroy).pack(side="right", padx=8)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.txt.get("1.0", "end").strip())
        messagebox.showinfo(core.APP, "Copied.", parent=self)

    def _paste(self):
        try:
            t = self.clipboard_get()
        except tk.TclError:
            return
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", t)
        self._check()

    def _edited(self, _e=None):
        self.txt.edit_modified(False)
        self._plan = None
        G.set_button(self.go_btn, enabled=False)

    def _say(self, parts):
        self.report.config(state="normal")
        self.report.delete("1.0", "end")
        for text, tag in parts:
            self.report.insert("end", text + "\n", tag)
        self.report.config(state="disabled")

    def _check(self):
        self._plan = None
        try:
            data = self.io.parse(self.txt.get("1.0", "end"))
            new, changes, notes = self.io.apply_setup(self.app.cfg, data)
        except ValueError as e:
            self._say([("Can't import this - nothing was changed:", "head"), (str(e), "bad")])
            G.set_button(self.go_btn, enabled=False)
            return
        except Exception as e:
            core.note_error("import check")
            self._say([("Can't import this:", "head"), (f"{e.__class__.__name__}: {e}", "bad")])
            return
        if not changes:
            self._say([("This text doesn't change anything.", "head")])
            return
        parts = [(f"Importing will change {len(changes)} thing(s):", "head")] + [("•  " + c, "") for c in changes]
        parts += [("•  " + n, "note") for n in notes]
        self._say(parts)
        self._plan = (new, changes, notes)
        G.set_button(self.go_btn, enabled=True)

    def _import(self):
        if not self._plan:
            return
        self.result = self._plan
        self.destroy()


class CheckDialog(tk.Toplevel):
    """Edit the check that starts a 'When a check becomes true' macro."""

    def __init__(self, parent, app, cond: dict):
        super().__init__(parent, bg=G.BG)
        self.title(f"{core.APP} | Starts when")
        self.transient(parent)
        self.after_idle(lambda: G.center_over(self, parent.winfo_toplevel()))
        self.saved = False
        label(self, "Starts when this check is true", fg=G.GOLD, font=G.TITLE_FONT, bg=G.BG).pack(anchor="w", padx=16,
                                                                                                    pady=(12, 4))
        box = tk.Frame(self, bg=G.PANEL, highlightthickness=1, highlightbackground=G.BORDER)
        box.pack(fill="x", padx=16, pady=6)
        self.ed = CondEditor(box, app, cond)
        self.ed.pack(fill="x", padx=12, pady=8)
        self.err = label(self, "", fg=G.RED, bg=G.BG)
        self.err.pack(anchor="w", padx=16)
        bar = tk.Frame(self, bg=G.BG)
        bar.pack(fill="x", padx=16, pady=(4, 14))
        G.button(bar, "Save", self._save, kind="primary").pack(side="right")
        G.button(bar, "Cancel", self.destroy).pack(side="right", padx=8)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()

    def _save(self):
        errs = self.ed.apply()
        if errs:
            self.err.config(text="  ".join(errs))
            return
        self.saved = True
        self.destroy()


# ================================================================ position editor
class PosEditor(tk.Frame):
    def __init__(self, parent, app, pos: dict, allow_cursor=True):
        super().__init__(parent, bg=G.PANEL)
        self.app, self.p = app, pos
        modes = dict(mc.POS_MODES)
        if not allow_cursor:
            modes.pop("cursor")
        label(self, "Where", fg=G.MUTED, width=16, anchor="w").pack(side="left")
        self.cb, self.get_mode = combo(self, modes, pos.get("mode", "cursor" if allow_cursor else "window"), width=26,
                                       cmd=self._mode)
        self.cb.pack(side="left")
        self.x, self.y = tk.StringVar(value=str(pos.get("x", 0))), tk.StringVar(value=str(pos.get("y", 0)))
        self.xy = tk.Frame(self, bg=G.PANEL)
        self.xy.pack(side="left", padx=8)
        self.xl = label(self.xy, "x")
        self.xl.pack(side="left")
        entry(self.xy, self.x, 6).pack(side="left", padx=3)
        label(self.xy, "y").pack(side="left")
        entry(self.xy, self.y, 6).pack(side="left", padx=3)
        self.pick = G.button(self.xy, "Pick on screen…", self._pick, font=G.SMALL, pady=3)
        self.pick.pack(side="left", padx=6)
        self._mode()

    def _mode(self):
        m = self.get_mode()
        if m == "cursor":
            self.xy.pack_forget()
        else:
            self.xy.pack(side="left", padx=8)
            self.xl.config(text="offset x" if m in ("found", "relative") else "x")
            if m in ("window", "screen"):
                self.pick.pack(side="left", padx=6)
            else:
                self.pick.pack_forget()

    def _pick(self):
        top = self.winfo_toplevel()
        top.withdraw()
        try:
            self.app.update()
            img = self.app._capture_for_macro(self.get_mode())
        finally:
            top.deiconify()
            top.lift()
        if img is None:
            return
        d = ScreenPick(top, img, "point", "Pick the spot")
        self.wait_window(d)
        if d.result:
            self.x.set(str(d.result["x"]))
            self.y.set(str(d.result["y"]))

    def apply(self):
        self.p.clear()
        self.p.update(mode=self.get_mode(), x=num(self.x), y=num(self.y))


# ================================================================ step dialog
class StepDialog(tk.Toplevel):
    def __init__(self, parent, app, step: dict, macros_list: List[dict], this_macro: dict):
        super().__init__(parent, bg=G.BG)
        self.app, self.step = app, copy.deepcopy(step)
        self.saved = False
        self.title(f"{core.APP} | {mc.STEP_KINDS[step['type']]}")
        self.transient(parent)
        self.after_idle(lambda: G.center_over(self, parent.winfo_toplevel()))
        self.grab_set()
        t = step["type"]
        top = tk.Frame(self, bg=G.BG)
        top.pack(fill="x", padx=18, pady=(14, 4))
        tk.Frame(top, bg=group_colour(t), width=4, height=26).pack(side="left", padx=(0, 10))
        label(top, mc.STEP_KINDS[t], fg=G.GOLD, font=G.TITLE_FONT).pack(side="left")
        box = tk.Frame(self, bg=G.PANEL, highlightthickness=1, highlightbackground=G.BORDER)
        box.pack(fill="both", expand=True, padx=18, pady=6)
        self.box = tk.Frame(box, bg=G.PANEL)
        self.box.pack(fill="both", expand=True, padx=14, pady=10)
        self.v: Dict[str, tk.Variable] = {}
        self.parts: List = []
        s = self.step
        if t == "key":
            r = self._row("Key")
            self.key_val = s.get("key", "")
            self.key_lbl = label(r, mc.key_text(self.key_val) if self.key_val else "not set", font=G.H_FONT, width=16,
                                 bg=G.PANEL_2)
            self.key_lbl.pack(side="left")
            G.button(r, "Set key…", self._record_key, font=G.SMALL, pady=3).pack(side="left", padx=8)
            self.v["keytext"] = tk.StringVar(value=self.key_val)
            label(r, "or type it:", fg=G.MUTED, font=G.SMALL).pack(side="left")
            entry(r, self.v["keytext"], 14).pack(side="left", padx=4)
            r = self._row("Do")
            self.act_cb, self.act_get = combo(r, {"tap": "Press (down + up)", "down": "Hold down", "up": "Release"},
                                              s.get("action", "tap"), width=20)
            self.act_cb.pack(side="left")
            r = self._row("Hold for")
            self._range(r, "hold_min", "hold_max", s.get("hold_min", 20), s.get("hold_max", 90), "ms (random in range)")
        elif t == "click":
            r = self._row("Button")
            self.btn_cb, self.btn_get = combo(r, mc.MOUSE_BUTTONS, s.get("button", "left"), width=18)
            self.btn_cb.pack(side="left")
            r = self._row("Do")
            self.act_cb, self.act_get = combo(r, {"click": "Click", "double": "Double-click", "down": "Hold down",
                                                  "up": "Release"}, s.get("action", "click"), width=18)
            self.act_cb.pack(side="left")
            pe = PosEditor(self.box, app, s.setdefault("pos", {"mode": "cursor"}))
            pe.pack(fill="x", pady=4)
            self.parts.append(pe)
        elif t == "move":
            pe = PosEditor(self.box, app, s.setdefault("pos", {"mode": "window"}), allow_cursor=False)
            pe.pack(fill="x", pady=4)
            self.parts.append(pe)
            r = self._row("Glide over")
            self.v["duration_ms"] = tk.StringVar(value=str(s.get("duration_ms", 0)))
            entry(r, self.v["duration_ms"], 7).pack(side="left")
            label(r, "ms  (0 = jump straight there)", fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)
        elif t == "scroll":
            r = self._row("Direction")
            amt = int(s.get("amount", -1))
            self.dir_cb, self.dir_get = combo(r, {"down": "Down", "up": "Up", "left": "Left", "right": "Right"},
                                              ("right" if amt > 0 else "left") if s.get("horizontal") else
                                              ("up" if amt > 0 else "down"), width=10)
            self.dir_cb.pack(side="left")
            r = self._row("Notches")
            self.v["notches"] = tk.StringVar(value=str(abs(amt) or 1))
            entry(r, self.v["notches"], 5).pack(side="left")
        elif t == "wait":
            r = self._row("Wait")
            self._range(r, "min_ms", "max_ms", s.get("min_ms", 150), s.get("max_ms", 250),
                        "ms  (same numbers = fixed, different = random in between)")
        elif t == "text":
            r = self._row("Text")
            self.text = tk.Text(r, width=46, height=4, bg=G.PANEL_2, fg=G.TEXT, insertbackground=G.TEXT,
                                relief="flat", font=G.FONT, highlightthickness=1, highlightbackground=G.BORDER)
            self.text.insert("1.0", s.get("text", ""))
            self.text.pack(side="left")
            r = self._row("Between letters")
            self._range(r, "min_ms", "max_ms", s.get("min_ms", 20), s.get("max_ms", 60), "ms")
            label(self.box, "Typed key by key with hardware scan codes (like the flask presses). New lines press Enter.",
                  fg=G.MUTED, font=G.SMALL).pack(anchor="w", pady=(4, 0))
        elif t == "repeat":
            r = self._row("Repeat")
            self.v["count"] = tk.StringVar(value=str(s.get("count", 3)))
            entry(r, self.v["count"], 6).pack(side="left")
            label(r, "times  (0 = forever, until the macro stops)", fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)
            label(self.box, "Add the steps to repeat inside it in the step list.", fg=G.MUTED, font=G.SMALL).pack(anchor="w")
        elif t in ("if", "wait_until"):
            ce = CondEditor(self.box, app, s["cond"])
            ce.pack(fill="x")
            self.parts.append(ce)
            if t == "wait_until":
                r = self._row("Give up after")
                self.v["timeout_ms"] = tk.StringVar(value=str(s.get("timeout_ms", 5000)))
                entry(r, self.v["timeout_ms"], 7).pack(side="left")
                label(r, "ms  (0 = wait forever)", fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)
                r = self._row("Check every")
                self.v["every_ms"] = tk.StringVar(value=str(s.get("every_ms", 50)))
                entry(r, self.v["every_ms"], 7).pack(side="left")
                label(r, "ms", fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)
                self.v["stop_on_timeout"] = tk.BooleanVar(value=bool(s.get("stop_on_timeout")))
                check(self.box, "If it gives up: stop the macro (after its 'if it gives up' steps)",
                      self.v["stop_on_timeout"]).pack(anchor="w", pady=(4, 0))
            else:
                label(self.box, "Put steps under 'then' and 'else' in the step list.", fg=G.MUTED,
                      font=G.SMALL).pack(anchor="w", pady=(4, 0))
        elif t == "run":
            others = {m["id"]: m["name"] for m in macros_list}
            if not others:
                label(self.box, "Make another macro first.", fg=G.ORANGE).pack(anchor="w")
            else:
                r = self._row("Macro")
                self.run_cb, self.run_get = combo(r, others, s.get("macro") if s.get("macro") in others
                                                  else next(iter(others)), width=28)
                self.run_cb.pack(side="left")
                self.v["wait"] = tk.BooleanVar(value=bool(s.get("wait", True)))
                check(self.box, "Wait for it to finish before carrying on (off = start it and carry on at once)",
                      self.v["wait"]).pack(anchor="w", pady=(4, 0))
        elif t == "stop":
            label(self.box, "Ends this macro here (any keys it was holding are released).", fg=G.MUTED).pack(anchor="w")
        self.err = label(self, "", fg=G.RED, bg=G.BG, justify="left")
        self.err.pack(anchor="w", padx=18)
        bar = tk.Frame(self, bg=G.BG)
        bar.pack(fill="x", padx=18, pady=(4, 14))
        G.button(bar, "Cancel", self.destroy, kind="ghost").pack(side="left")
        G.button(bar, "Save", self._save, kind="primary").pack(side="right")
        self.bind("<Escape>", lambda _e: self.destroy())

    def _row(self, title):
        r = tk.Frame(self.box, bg=G.PANEL)
        r.pack(fill="x", pady=4)
        label(r, title, fg=G.MUTED, width=16, anchor="w").pack(side="left")
        return r

    def _range(self, r, a, b, va, vb, unit):
        self.v[a] = tk.StringVar(value=str(va))
        self.v[b] = tk.StringVar(value=str(vb))
        entry(r, self.v[a], 7).pack(side="left")
        label(r, "to").pack(side="left", padx=4)
        entry(r, self.v[b], 7).pack(side="left")
        label(r, unit, fg=G.MUTED, font=G.SMALL).pack(side="left", padx=6)

    def _record_key(self):
        self.key_lbl.config(text="press a key…", fg=G.GOLD)
        self.app.pause_hotkeys(True)
        if not getattr(self, "_unpause_bound", False):      # closed while waiting: hotkeys come back
            self._unpause_bound = True
            self.bind("<Destroy>", lambda e: self.app.pause_hotkeys(False) if e.widget is self else None, add="+")
        self.focus_force()

        def on_key(e):
            if e.keysym in G.MODIFIER_KEYSYMS:
                name = {"Shift_L": "shift", "Shift_R": "shift", "Control_L": "ctrl", "Control_R": "ctrl",
                        "Alt_L": "alt", "Alt_R": "alt"}.get(e.keysym)
                if not name:
                    return "break"
                self._pending_mod = name
                self.after(700, lambda: self._mod_only(name))
                return "break"
            self._pending_mod = None
            self._set_key(G.combo_from_event(e))
            return "break"
        self._pending_mod = None
        self.bind("<KeyPress>", on_key)

    def _mod_only(self, name):
        if getattr(self, "_pending_mod", None) == name:       # only the modifier was pressed: that's the key
            self._set_key(name)

    def _set_key(self, combo_):
        self.unbind("<KeyPress>")
        self.app.pause_hotkeys(False)
        self.key_val = combo_
        self.v["keytext"].set(combo_)
        self.key_lbl.config(text=mc.key_text(combo_), fg=G.TEXT)

    def _save(self):
        s, t, v = self.step, self.step["type"], self.v
        errs = []
        for p in self.parts:
            if isinstance(p, CondEditor):
                errs += p.apply()
            else:
                p.apply()
        if t == "key":
            typed = v["keytext"].get().strip().lower()
            s["key"] = typed or self.key_val
            if not mc.key_parts(s["key"]):
                errs.append("Pick a key (Set key…), or type one like q, f2, shift+e, space, esc.")
            else:
                bad = [p for p in mc.key_parts(s["key"]) if p not in core.KeySender.NAME_TO_VK]
                if bad:
                    errs.append(f"Unknown key: {', '.join(bad)}.")
            s["action"] = self.act_get()
            s["hold_min"], s["hold_max"] = self._minmax("hold_min", "hold_max", 20, 90)
        elif t == "click":
            s["button"], s["action"] = self.btn_get(), self.act_get()
        elif t == "move":
            s["duration_ms"] = num(v["duration_ms"], 0, 0, 60000)
        elif t == "scroll":
            d = self.dir_get()
            n = num(v["notches"], 1, 1, 100)
            s["horizontal"] = d in ("left", "right")
            s["amount"] = n if d in ("up", "right") else -n
        elif t in ("wait", "text"):
            s["min_ms"], s["max_ms"] = self._minmax("min_ms", "max_ms", 0, 0)
            if t == "text":
                s["text"] = self.text.get("1.0", "end-1c")
        elif t == "repeat":
            s["count"] = num(v["count"], 3, 0, 1_000_000)
        elif t == "wait_until":
            s["timeout_ms"] = num(v["timeout_ms"], 5000, 0)
            s["every_ms"] = num(v["every_ms"], 50, 10, 60000)
            s["stop_on_timeout"] = bool(v["stop_on_timeout"].get())
        elif t == "run":
            if not hasattr(self, "run_get"):
                errs.append("Make another macro first.")
            else:
                s["macro"] = self.run_get()
                s["wait"] = bool(v["wait"].get())
        if errs:
            self.err.config(text="\n".join(errs))
            return
        self.saved = True
        self.destroy()

    def _minmax(self, a, b, da, db):
        lo = num(self.v[a], da, 0, 600000)
        hi = num(self.v[b], db, 0, 600000)
        return min(lo, hi), max(lo, hi)


# ================================================================ the Macros page
class MacrosPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=G.BG)
        self.app = app
        self.sel_id: Optional[int] = None
        self.sel_step: Optional[Tuple[int, int]] = None      # (id(list), index); index -1 = the list's header
        self._lists: Dict[int, List[dict]] = {}
        self._row_widgets: Dict[Tuple[int, int], tk.Frame] = {}
        self.running_step: Dict[int, int] = {}
        # left: list of macros
        left = tk.Frame(self, bg=G.BG, width=230)
        left.pack(side="left", fill="y", padx=(18, 8), pady=12)
        left.pack_propagate(False)
        hr = tk.Frame(left, bg=G.BG)
        hr.pack(fill="x")
        label(hr, "MACROS", fg=G.MUTED, font=(G.FONT_BOLD, 9), bg=G.BG).pack(side="left")
        self.on_var = tk.BooleanVar(value=bool(core.get_settings(app.cfg).get("macros_on", True)))
        check(hr, "on", self.on_var, self._toggle_on).pack(side="right")
        self.list_frame = tk.Frame(left, bg=G.BG)
        self.list_frame.pack(fill="both", expand=True, pady=(6, 0))
        lb = tk.Frame(left, bg=G.BG)
        lb.pack(fill="x", pady=(6, 0))
        G.button(lb, "+ New macro", self.new_macro, font=G.SMALL, pady=4).pack(side="left")
        self.rec_btn = G.button(lb, "● Record", self.app.toggle_recording, kind="ghost", font=G.SMALL, pady=4)
        self.rec_btn.pack(side="right")
        # right: editor
        self.editor = tk.Frame(self, bg=G.BG)
        self.editor.pack(side="left", fill="both", expand=True, padx=(0, 18), pady=12)
        self.refresh_list()
        self.show_editor()

    # -- data
    @property
    def macros(self) -> List[dict]:
        return self.app.cfg.setdefault("macros", [])

    def current(self) -> Optional[dict]:
        return next((m for m in self.macros if m["id"] == self.sel_id), None)

    def save(self, rebuild=True):
        core.save_config(self.app.cfg)
        self.app.macros_changed()
        if rebuild:
            self.refresh_list()

    def _toggle_on(self):
        on = bool(self.on_var.get())
        self.app.cfg.setdefault("settings", {})["macros_on"] = on
        core.save_config(self.app.cfg)
        self.app.macros_changed()
        self.app.write_log("Macros ON - their hotkeys work." if on else "Macros OFF - no macro hotkey does anything.")

    # -- list
    def refresh_list(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        if not self.macros:
            label(self.list_frame, "No macros yet.\nClick + New macro, or ● Record\nto record one.", fg=G.MUTED,
                  bg=G.BG, justify="left").pack(anchor="w", pady=10)
        mgr = getattr(self.app, "macro_mgr", None)
        for m in self.macros:
            on = m["id"] == self.sel_id
            row = tk.Frame(self.list_frame, bg=G.PANEL_2 if on else G.BG, highlightthickness=1,
                           highlightbackground=G.GOLD if on else G.BORDER, cursor="hand2")
            row.pack(fill="x", pady=2)
            running = mgr is not None and mgr.running(m["id"])
            dot = G.GREEN if running else (G.GOLD if m.get("enabled", True) else G.GREY)
            top = tk.Frame(row, bg=row.cget("bg"))
            top.pack(fill="x", padx=8, pady=(5, 0))
            tk.Label(top, text="●", bg=row.cget("bg"), fg=dot, font=G.SMALL).pack(side="left")
            tk.Label(top, text=m["name"], bg=row.cget("bg"), fg=G.TEXT, font=G.H_FONT, anchor="w").pack(side="left", padx=4)
            st = m["start"]
            k = mc.start_key(m)
            sub = (f"{mc.key_label(k)} · " if k and st["type"] not in mc.NO_KEY_STARTS else "") + mc.START_TYPES[st["type"]].lower()
            if running:
                sub = "running · " + sub
            elif not m.get("enabled", True):
                sub = "off · " + sub
            tk.Label(row, text=sub, bg=row.cget("bg"), fg=G.MUTED, font=G.SMALL, anchor="w").pack(fill="x", padx=22, pady=(0, 5))
            for w in (row, top, *row.winfo_children(), *top.winfo_children()):
                w.bind("<Button-1>", lambda _e, mid=m["id"]: self.select(mid))

    def select(self, mid):
        self.sel_id = mid
        self.sel_step = None
        self.refresh_list()
        self.show_editor()

    def new_macro(self, steps: Optional[List[dict]] = None, name: str = ""):
        m = mc.new_macro(self.macros, name)
        if steps:
            m["steps"] = steps
        self.macros.append(m)
        self.sel_id = m["id"]
        self.save()
        self.show_editor()
        return m

    # -- editor
    def show_editor(self):
        for w in self.editor.winfo_children():
            w.destroy()
        m = self.current()
        if m is None:
            box = tk.Frame(self.editor, bg=G.PANEL, highlightthickness=1, highlightbackground=G.BORDER)
            box.pack(fill="both", expand=True)
            label(box, "Pick a macro on the left, or make a new one.", fg=G.MUTED, bg=G.PANEL).pack(pady=40)
            k = core.hotkey_label(core.get_settings(self.app.cfg).get("hotkey_record", ""))
            label(box, f"Tip: press {k} anywhere to start / stop recording a macro.", fg=G.MUTED, bg=G.PANEL,
                  font=G.SMALL).pack()
            return
        head = tk.Frame(self.editor, bg=G.BG)
        head.pack(fill="x")
        self.name_var = tk.StringVar(value=m["name"])
        e = tk.Entry(head, textvariable=self.name_var, bg=G.BG, fg=G.TEXT, insertbackground=G.TEXT, relief="flat",
                     font=(G.FONT_BOLD, 15), width=24, highlightthickness=0)
        e.pack(side="left")
        e.bind("<FocusOut>", lambda _e: self._rename())
        e.bind("<Return>", lambda _e: self._rename())
        self.en_var = tk.BooleanVar(value=bool(m.get("enabled", True)))
        check(head, "on", self.en_var, self._set_enabled).pack(side="left", padx=8)
        mgr = getattr(self.app, "macro_mgr", None)
        running = mgr is not None and mgr.running(m["id"])
        G.button(head, "Delete", self._delete, kind="ghost", font=G.SMALL, pady=4).pack(side="right")
        G.button(head, "Duplicate", self._duplicate, kind="ghost", font=G.SMALL, pady=4).pack(side="right", padx=4)
        self.run_btn = G.button(head, "■ Stop" if running else "▶ Run now", self._run_now,
                                kind="danger" if running else "normal", font=G.SMALL, pady=4)
        self.run_btn.pack(side="right", padx=4)

        # starts when
        sbox = tk.Frame(self.editor, bg=G.PANEL, highlightthickness=1, highlightbackground=G.BORDER)
        sbox.pack(fill="x", pady=(8, 6))
        tk.Frame(sbox, bg=G.STEP_START, width=4).pack(side="left", fill="y")
        inner = tk.Frame(sbox, bg=G.PANEL)
        inner.pack(side="left", fill="x", expand=True, padx=12, pady=8)
        label(inner, "STARTS WHEN", fg=G.MUTED, font=(G.FONT_BOLD, 9)).pack(anchor="w")
        st = m["start"]
        r = tk.Frame(inner, bg=G.PANEL)
        r.pack(fill="x", pady=(4, 2))
        self.type_cb, self.type_get = combo(r, mc.START_TYPES, st["type"], width=34, cmd=self._start_changed)
        self.type_cb.pack(side="left")
        if st["type"] == "when":
            self._when_card(inner, r, m)
            self.steps_box = tk.Frame(self.editor, bg=G.BG)
            self.steps_box.pack(fill="both", expand=True)
            self.draw_steps()
            return
        label(r, "  key", fg=G.MUTED).pack(side="left")
        k = mc.start_key(m)
        self.key_lbl = label(r, mc.key_label(k) if k else "none", font=G.H_FONT, bg=G.PANEL_2, width=14)
        self.key_lbl.pack(side="left", padx=6)
        G.button(r, "Set key…", self._record_start_key, font=G.SMALL, pady=3).pack(side="left")
        mouse = {"": "or mouse…", "mouse3": "Mouse 3 (middle)", "mouse4": "Mouse 4", "mouse5": "Mouse 5"}
        self.mouse_cb, self.mouse_get = combo(r, mouse, k if k in mc.MOUSE_KEY_NAMES else "", width=15,
                                              cmd=self._mouse_key)
        self.mouse_cb.pack(side="left", padx=6)
        r2 = tk.Frame(inner, bg=G.PANEL)
        r2.pack(fill="x", pady=2)
        self.pass_var = tk.BooleanVar(value=not st.get("block", True))
        check(r2, "Game still gets the key", self.pass_var, self._start_opts).pack(side="left")
        self.win_var = tk.BooleanVar(value=bool(st.get("only_in_window")))
        check(r2, "Only when the game window is in front", self.win_var, self._start_opts).pack(side="left", padx=10)
        if st["type"] == "press":
            r3 = tk.Frame(inner, bg=G.PANEL)
            r3.pack(fill="x", pady=2)
            label(r3, "Pressed again while running:", fg=G.MUTED).pack(side="left", padx=(0, 4))
            self.rep_cb, self.rep_get = combo(r3, mc.REPRESS, st.get("repress", "restart"), width=18,
                                              cmd=self._start_opts)
            self.rep_cb.pack(side="left")
        if needs := mc.needs_hook(m):
            label(inner, "Uses the input hook (mouse button or 'game still gets the key') - it's only on while a "
                         "macro needs it.", fg=G.MUTED, font=G.SMALL).pack(anchor="w")
        del needs

        # steps
        self.steps_box = tk.Frame(self.editor, bg=G.BG)
        self.steps_box.pack(fill="both", expand=True)
        self.draw_steps()

    def draw_steps(self):
        for w in self.steps_box.winfo_children():
            w.destroy()
        m = self.current()
        if m is None:
            return
        self._lists = {}
        self._row_widgets = {}
        # two rows so every button fits at the smallest window size: actions, then flow
        for row in ((("key", "+ Key"), ("click", "+ Mouse button"), ("move", "+ Move"), ("scroll", "+ Scroll"),
                     ("wait", "+ Wait"), ("text", "+ Text")),
                    (("repeat", "+ Repeat"), ("if", "+ If colour / picture"), ("wait_until", "+ Wait until"),
                     ("run", "+ Run macro"), ("stop", "+ Stop"))):
            tools = tk.Frame(self.steps_box, bg=G.BG)
            tools.pack(fill="x", pady=(2, 2))
            for kind, txt in row:
                b = tk.Label(tools, text=txt, bg=G.BG, fg=group_colour(kind), font=G.SMALL, padx=7, pady=3,
                             cursor="hand2", highlightthickness=1, highlightbackground=group_colour(kind))
                b.pack(side="left", padx=2)
                b.bind("<Button-1>", lambda _e, k=kind: self.add_step(k))
        ed = tk.Frame(self.steps_box, bg=G.BG)
        ed.pack(fill="x", pady=(0, 4))
        for txt, cmd in (("Edit", self.edit_step), ("▲", lambda: self.move_step(-1)), ("▼", lambda: self.move_step(1)),
                         ("Copy", self.dup_step), ("Delete", self.del_step)):
            G.button(ed, txt, cmd, kind="ghost", font=G.SMALL, pady=2, padx=8).pack(side="left", padx=2)
        hint = label(self.steps_box, "double-click = edit · new steps go after the selected step, or inside a "
                     "selected 'then / else / repeat these' line", fg=G.MUTED, font=G.SMALL, bg=G.BG,
                     justify="left", anchor="w")
        hint.pack(fill="x", padx=4, pady=(0, 4))
        hint.bind("<Configure>", lambda e: hint.config(wraplength=max(200, e.width - 8)))
        # scrollable list
        outer = tk.Frame(self.steps_box, bg=G.PANEL, highlightthickness=1, highlightbackground=G.BORDER)
        outer.pack(fill="both", expand=True)
        cv = tk.Canvas(outer, bg=G.PANEL, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        holder = tk.Frame(cv, bg=G.PANEL)
        holder.bind("<Configure>", lambda _e: cv.configure(scrollregion=cv.bbox("all")))
        win = cv.create_window((0, 0), window=holder, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        wheel = lambda e: cv.yview_scroll(-int(e.delta / 120), "units") if cv.winfo_exists() else None
        outer.bind("<Enter>", lambda _e: cv.bind_all("<MouseWheel>", wheel))
        outer.bind("<Leave>", lambda _e: cv.unbind_all("<MouseWheel>"))
        names = {x["id"]: x["name"] for x in self.macros}
        cnames = {("trigger", t["id"]): f"Watch “{t.get('name')}”" for t in self.app.cfg.get("triggers", [])}
        cnames.update({("globe", s["slot"]): f"flask {s['slot']} globe" for s in self.app.cfg.get("slots", [])})
        titles = {"steps": "ON PRESS" if m["start"]["type"] == "sequence" else "STEPS",
                  "hold_steps": "WHILE HELD (repeats)", "release_steps": "ON RELEASE"}
        for key, lst in mc.macro_lists(m):
            self._header(holder, lst, titles[key], 0)
            self._draw_list(holder, lst, 1, names, cnames)
        if not any(lst for _k, lst in mc.macro_lists(m)):
            label(holder, "No steps yet - use the coloured + buttons above.", fg=G.MUTED, bg=G.PANEL).pack(anchor="w",
                                                                                                         padx=20, pady=6)

    def _header(self, holder, lst, text, depth):
        self._lists[id(lst)] = lst
        key = (id(lst), -1)
        on = self.sel_step == key
        r = tk.Frame(holder, bg=G.PANEL_2 if on else G.PANEL, cursor="hand2")
        r.pack(fill="x")
        lab = tk.Label(r, text=text, bg=r.cget("bg"), fg=G.MUTED, font=(G.FONT_BOLD, 9), anchor="w",
                       padx=12 + 22 * depth, pady=3)
        lab.pack(fill="x")
        for w in (r, lab):
            w.bind("<Button-1>", lambda _e, k=key: self._sel(k))
        self._row_widgets[key] = r

    def _draw_list(self, holder, lst, depth, names, cnames):
        self._lists[id(lst)] = lst
        for i, s in enumerate(lst):
            key = (id(lst), i)
            on = self.sel_step == key
            col = group_colour(s["type"])
            r = tk.Frame(holder, bg=G.PANEL_2 if on else G.PANEL, cursor="hand2")
            r.pack(fill="x", padx=(8 + 22 * (depth - 1), 8), pady=1)
            tk.Frame(r, bg=col, width=3).pack(side="left", fill="y")
            n = tk.Label(r, text=f"{i + 1}", bg=r.cget("bg"), fg=G.MUTED, font=G.SMALL, width=3)
            n.pack(side="left")
            running = s.get("id") in self.running_step.values()
            txt = tk.Label(r, text=("▶ " if running else "") + mc.describe_step(s, names, cnames), bg=r.cget("bg"),
                           fg=G.GREEN if running else G.TEXT, font=G.FONT, anchor="w", pady=4)
            txt.pack(side="left", fill="x", expand=True)
            tag = tk.Label(r, text=mc.STEP_KINDS[s["type"]].lower(), bg=r.cget("bg"), fg=col, font=G.SMALL)
            tag.pack(side="right", padx=8)
            for w in (r, n, txt, tag):
                w.bind("<Button-1>", lambda _e, k=key: self._sel(k))
                w.bind("<Double-Button-1>", lambda _e, k=key: (self._sel(k), self.edit_step()))
            self._row_widgets[key] = r
            for kname, kids in mc.child_lists(s):
                title = {"steps": "repeat these:", "then": "then:", "else": "else:",
                         "on_timeout": "if it gives up:"}[kname]
                self._header_inside(holder, kids, title, depth)
                self._draw_list(holder, kids, depth + 1, names, cnames)

    def _header_inside(self, holder, lst, text, depth):
        self._lists[id(lst)] = lst
        key = (id(lst), -1)
        on = self.sel_step == key
        r = tk.Frame(holder, bg=G.PANEL_2 if on else G.PANEL, cursor="hand2")
        r.pack(fill="x", padx=(8 + 22 * depth, 8))
        lab = tk.Label(r, text=text + ("" if lst else "   (empty - select this line, then add steps)"), bg=r.cget("bg"),
                       fg=G.MUTED, font=G.SMALL, anchor="w", padx=6, pady=1)
        lab.pack(fill="x")
        for w in (r, lab):
            w.bind("<Button-1>", lambda _e, k=key: self._sel(k))
        self._row_widgets[key] = r

    def _sel(self, key):
        old = self.sel_step
        self.sel_step = key
        for k in (old, key):
            w = self._row_widgets.get(k) if k else None
            if w is not None and w.winfo_exists():
                bgc = G.PANEL_2 if k == key else G.PANEL
                w.config(bg=bgc)
                for c in w.winfo_children():
                    if isinstance(c, tk.Label):
                        c.config(bg=bgc)

    def _target(self) -> Tuple[List[dict], int]:
        """Where a new step goes: after the selected step, or at the start of a selected list."""
        m = self.current()
        if self.sel_step and self.sel_step[0] in self._lists:
            lst = self._lists[self.sel_step[0]]
            return lst, self.sel_step[1] + 1
        return m["steps"], len(m["steps"])

    def _selected(self) -> Optional[Tuple[List[dict], int]]:
        if self.sel_step and self.sel_step[0] in self._lists and self.sel_step[1] >= 0:
            lst = self._lists[self.sel_step[0]]
            if self.sel_step[1] < len(lst):
                return lst, self.sel_step[1]
        return None

    def add_step(self, kind):
        m = self.current()
        if m is None:
            return
        s = mc.new_step(kind)
        if kind in ("key", "click", "move", "scroll", "wait", "text", "repeat", "if", "wait_until", "run"):
            d = StepDialog(self.app, self.app, s, [x for x in self.macros if x["id"] != m["id"]], m)
            self.wait_window(d)
            if not d.saved:
                return
            s = d.step
        lst, at = self._target()
        lst.insert(at, s)
        self.sel_step = (id(lst), at)
        self.save(rebuild=False)
        self.draw_steps()

    def edit_step(self):
        sel = self._selected()
        if not sel:
            return
        lst, i = sel
        s = lst[i]
        if s["type"] == "stop":
            return
        m = self.current()
        d = StepDialog(self.app, self.app, s, [x for x in self.macros if x["id"] != m["id"]], m)
        self.wait_window(d)
        if d.saved:
            kids = {k: v for k, v in s.items() if k in ("steps", "then", "else", "on_timeout")}
            lst[i] = d.step
            lst[i].update({k: v for k, v in kids.items()})       # keep the steps inside blocks
            self.save(rebuild=False)
            self.draw_steps()

    def move_step(self, d):
        sel = self._selected()
        if not sel:
            return
        lst, i = sel
        j = i + d
        if 0 <= j < len(lst):
            lst[i], lst[j] = lst[j], lst[i]
            self.sel_step = (id(lst), j)
            self.save(rebuild=False)
            self.draw_steps()

    def dup_step(self):
        sel = self._selected()
        if not sel:
            return
        lst, i = sel
        lst.insert(i + 1, mc.clone_steps([lst[i]])[0])
        self.sel_step = (id(lst), i + 1)
        self.save(rebuild=False)
        self.draw_steps()

    def del_step(self):
        sel = self._selected()
        if not sel:
            return
        lst, i = sel
        s = lst[i]
        inside = sum(1 for _ in mc.walk([s])) - 1
        if inside and not messagebox.askyesno(core.APP, f"Delete this step and the {inside} step(s) inside it?"):
            return
        del lst[i]
        self.sel_step = (id(lst), i - 1) if i > 0 else (id(lst), -1)
        self.save(rebuild=False)
        self.draw_steps()

    # -- start options
    def _rename(self):
        m = self.current()
        if m is not None and self.name_var.get().strip() and self.name_var.get().strip() != m["name"]:
            m["name"] = self.name_var.get().strip()
            self.save()

    def _set_enabled(self):
        m = self.current()
        m["enabled"] = bool(self.en_var.get())
        self.save()

    def _start_changed(self):
        m = self.current()
        m["start"]["type"] = self.type_get()
        if m["start"]["type"] == "when":
            m["start"].setdefault("cond", mc.new_cond("image"))
            m["start"].setdefault("every_ms", 250)
            m["start"].setdefault("rearm", True)
        self.save()
        self.show_editor()
        if m["start"]["type"] == "when" and not self._when_ready(m):
            self.after(100, self._edit_when)

    # -- 'When a check becomes true'
    def _when_ready(self, m) -> bool:
        c = m["start"].get("cond") or {}
        if c.get("kind") == "image":
            return bool(c.get("pic") and c.get("box"))
        if c.get("kind") == "trigger":
            return c.get("ref") is not None
        return bool(c.get("colours")) and (c.get("kind") == "pixel" or bool(c.get("box")))

    def _when_card(self, inner, r, m):
        st = m["start"]
        c = st.setdefault("cond", mc.new_cond("image"))
        ready = self._when_ready(m)
        G.button(r, "Set the check…" if not ready else "Edit the check…", self._edit_when,
                 kind="primary" if not ready else "normal", font=G.SMALL, pady=3).pack(side="left", padx=8)
        r1 = tk.Frame(inner, bg=G.PANEL)
        r1.pack(fill="x", pady=(4, 2))
        label(r1, "Starts by itself when:", fg=G.MUTED).pack(side="left")
        label(r1, mc.describe_cond(c, self._cond_names()) if ready else "no check set yet",
              fg=G.STEP_COND if ready else G.ORANGE).pack(side="left", padx=6)
        r2 = tk.Frame(inner, bg=G.PANEL)
        r2.pack(fill="x", pady=2)
        label(r2, "Check every", fg=G.MUTED).pack(side="left")
        self.every_var = tk.StringVar(value=str(st.get("every_ms", 250)))
        e = entry(r2, self.every_var, 6)
        e.pack(side="left", padx=4)
        e.bind("<FocusOut>", lambda _e: self._when_opts())
        e.bind("<Return>", lambda _e: self._when_opts())
        label(r2, "ms", fg=G.MUTED).pack(side="left")
        self.rearm_var = tk.BooleanVar(value=bool(st.get("rearm", True)))
        check(r2, "Only again after it has gone away", self.rearm_var, self._when_opts).pack(side="left", padx=12)
        self.win_var = tk.BooleanVar(value=bool(st.get("only_in_window")))
        check(r2, "Only when the game window is in front", self.win_var, self._when_opts).pack(side="left", padx=4)
        hint = label(inner, "Off: it runs again each time it finishes while the check is still true. A following step "
                            "can click 'Where a colour / picture was found'.", fg=G.MUTED, font=G.SMALL,
                     justify="left", anchor="w")
        hint.pack(anchor="w", fill="x")
        hint.bind("<Configure>", lambda e: hint.config(wraplength=max(200, e.width - 6)))

    def _cond_names(self):
        names = {("trigger", t["id"]): t.get("name", "") for t in self.app.cfg.get("triggers", [])}
        names.update({("globe", s["slot"]): f"flask {s['slot']}'s globe" for s in self.app.cfg.get("slots", [])})
        return names

    def _when_opts(self):
        m = self.current()
        if m is None or m["start"]["type"] != "when":
            return
        st = m["start"]
        st["every_ms"] = num(self.every_var, 250, 20, 60000)
        st["rearm"] = bool(self.rearm_var.get())
        st["only_in_window"] = bool(self.win_var.get())
        self.save()

    def _edit_when(self):
        m = self.current()
        if m is None:
            return
        work = copy.deepcopy(m["start"].get("cond") or mc.new_cond("image"))
        d = CheckDialog(self.winfo_toplevel(), self.app, work)
        self.wait_window(d)
        if d.saved:
            m["start"]["cond"] = work
            self.save()
            self.show_editor()

    def _start_opts(self):
        m = self.current()
        st = m["start"]
        st["block"] = not self.pass_var.get()
        st["only_in_window"] = bool(self.win_var.get())
        if hasattr(self, "rep_get") and st["type"] == "press":
            st["repress"] = self.rep_get()
        self.save()
        self.show_editor()

    def _mouse_key(self):
        k = self.mouse_get()
        if k:
            clash = self.app.hotkey_clash(k, self.sel_id)
            if clash:
                messagebox.showinfo(core.APP, f"{mc.key_label(k)} is already used by {clash}.")
                self.show_editor()
                return
            m = self.current()
            m["start"]["key"] = k
            self.save()
            self.show_editor()

    def end_key_capture(self) -> None:
        """Stop waiting for a start key (page changed, timed out, or a key was pressed)."""
        if getattr(self, "_capturing", False):
            self._capturing = False
            try:
                self.winfo_toplevel().unbind("<KeyPress>")
            except tk.TclError:
                pass
            self.app.pause_hotkeys(False)

    def _record_start_key(self):
        self.key_lbl.config(text="press a key…  (Esc = cancel)", fg=G.GOLD)
        self.app.pause_hotkeys(True)
        self._capturing = True
        top = self.winfo_toplevel()
        top.focus_force()
        token = object()
        self._capture_token = token

        def give_up():
            if getattr(self, "_capture_token", None) is token and getattr(self, "_capturing", False):
                self.end_key_capture()
                if self.winfo_exists():
                    self.show_editor()
        self.after(15000, give_up)

        def on_key(e):
            if e.keysym in G.MODIFIER_KEYSYMS:
                return "break"
            combo_ = G.combo_from_event(e)
            self.end_key_capture()
            if combo_ == "esc":
                self.show_editor()
                return "break"
            clash = self.app.hotkey_clash(combo_, self.sel_id)
            if clash:
                messagebox.showinfo(core.APP, f"{core.hotkey_label(combo_)} is already used by {clash}.")
            else:
                m = self.current()
                m["start"]["key"] = core.normalize_hotkey(combo_)
                self.save()
            self.show_editor()
            return "break"
        top.bind("<KeyPress>", on_key)

    def _run_now(self):
        m = self.current()
        mgr = self.app.macro_mgr
        if mgr.running(m["id"]):
            mgr.stop(m["id"])
        else:
            self.app.write_log(f"Running “{m['name']}” in 3 s - click into your program.")
            self.after(3000, lambda: mgr.start(m["id"], why="Run now"))

    def _duplicate(self):
        m = self.current()
        c = copy.deepcopy(m)
        c["id"] = mc.new_id()
        c["name"] = m["name"] + " copy"
        c["start"]["key"] = ""
        for key, lst in mc.macro_lists(c):
            c[key] = mc.clone_steps(lst)
        self.macros.append(c)
        self.sel_id = c["id"]
        self.save()
        self.show_editor()

    def _delete(self):
        m = self.current()
        if not messagebox.askyesno(core.APP, f"Delete the macro “{m['name']}”?"):
            return
        self.app.macro_mgr.stop(m["id"], quiet=True)
        self.macros.remove(m)
        self.sel_id = self.macros[0]["id"] if self.macros else None
        self.save()
        self.show_editor()

    def live_update(self):
        """Called from the app's tick: running dots / highlighted step."""
        mgr = self.app.macro_mgr
        for mid in [k for k in self.running_step if k not in mgr.runs]:   # finished: no highlighted step
            del self.running_step[mid]
        sig = (tuple(sorted(mgr.runs)), tuple(sorted(self.running_step.items())))
        if sig != getattr(self, "_last_sig", None):
            self._last_sig = sig
            self.refresh_list()
            if self.current() is not None and hasattr(self, "run_btn") and self.run_btn.winfo_exists():
                running = mgr.running(self.sel_id)
                G.set_button(self.run_btn, text="■ Stop" if running else "▶ Run now",
                             kind="danger" if running else "normal")
                self.draw_steps()
        rec = self.app.recorder is not None and self.app.recorder.active
        G.set_button(self.rec_btn, text="■ Stop recording" if rec else "● Record", kind="danger" if rec else "ghost")


# ================================================================ Settings page
class SettingsPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=G.BG)
        self.app = app
        st = core.get_settings(app.cfg)
        # the page scrolls when the window is too short for it
        self.scroll = G.ScrollBody(self, G.BG)
        self.scroll.pack(fill="both", expand=True)
        self.root_ = self.scroll.inner
        label(self.root_, "Settings", fg=G.GOLD, font=G.TITLE_FONT, bg=G.BG).pack(anchor="w")
        # theme
        box = self._box("Look")
        r = tk.Frame(box, bg=G.PANEL)
        r.pack(fill="x", pady=4)
        label(r, "Theme", fg=G.MUTED, width=18, anchor="w").pack(side="left")
        self.theme_cb, self.theme_get = combo(r, themes.labels(), st.get("theme", themes.DEFAULT), width=22,
                                              cmd=self._theme)
        self.theme_cb.pack(side="left")
        label(r, "the app redraws in the new theme straight away", fg=G.MUTED, font=G.SMALL).pack(side="left", padx=8)
        sw = tk.Frame(box, bg=G.PANEL)
        sw.pack(fill="x", pady=(4, 2))
        for key, t in themes.THEMES.items():
            f = tk.Frame(sw, bg=t["BG"], highlightthickness=2,
                         highlightbackground=t["GOLD"] if key == st.get("theme", themes.DEFAULT) else t["BORDER"],
                         cursor="hand2")
            f.pack(side="left", padx=4)
            l1 = tk.Label(f, text=t["label"], bg=t["BG"], fg=t["GOLD"], font=(t["FONT_BOLD"], 9), padx=8, pady=2)
            l1.pack()
            strip = tk.Frame(f, bg=t["BG"])
            strip.pack(padx=6, pady=(0, 5))
            for c in ("STEP_KEY", "STEP_MOUSE", "STEP_WAIT", "STEP_COND", "STEP_LOOP"):
                tk.Frame(strip, bg=t[c], width=14, height=6).pack(side="left", padx=1)
            for w in (f, l1, strip):
                w.bind("<Button-1>", lambda _e, k=key: self._set_theme(k))
        # recording
        box = self._box("Recording macros")
        self.rv = {}
        for key, text in (("record_keys", "Keys (with their timings)"), ("record_clicks", "Mouse clicks (where they happen)"),
                          ("record_scroll", "Scroll wheel"),
                          ("record_moves", "Mouse movement path (lots of steps - off unless you need the exact path)")):
            self.rv[key] = tk.BooleanVar(value=bool(st.get(key)))
            check(box, text, self.rv[key], self._rec_opts).pack(anchor="w")
        label(box, f"Start / stop recording with {core.hotkey_label(st.get('hotkey_record', ''))} or the ● Record "
                   "button on the Macros page. Positions are saved relative to the game window.",
              fg=G.MUTED, font=G.SMALL).pack(anchor="w", pady=(4, 0))
        # watches
        box = self._box("Watches")
        self.wv = {}
        for key, text in (("watch_follow_pause", "F8 pause holds the watches too (and your program looking paused)"),
                          ("watch_follow_town", "Town mode holds the watches too")):
            self.wv[key] = tk.BooleanVar(value=bool(st.get(key, True)))
            check(box, text, self.wv[key], self._watch_opts).pack(anchor="w")
        label(box, "Watches are started and stopped on the Watches page"
                   + (f" or with {core.hotkey_label(st['hotkey_watches'])}." if st.get("hotkey_watches")
                      else " (you can give them a pause / resume hotkey in All settings)."),
              fg=G.MUTED, font=G.SMALL).pack(anchor="w", pady=(4, 0))
        # hotkeys + everything else
        box = self._box("Hotkeys and everything else")
        for k, name in core.HOTKEY_NAMES.items():
            r = tk.Frame(box, bg=G.PANEL)
            r.pack(fill="x")
            label(r, name, fg=G.MUTED, width=32, anchor="w").pack(side="left")
            label(r, core.hotkey_label(st.get(k, "")) if st.get(k) else "none", font=G.H_FONT,
                  fg=G.TEXT if st.get(k) else G.MUTED).pack(side="left")
        G.button(box, "⚙  All settings (hotkeys, flask keys, timing, Advanced)…", self.app.open_settings,
                 font=G.FONT, pady=5).pack(anchor="w", pady=(8, 2))
        # import / export as text
        box = self._box("Import / export")
        label(box, "Copy your setup as text, or paste in setup text (for example one Claude wrote for you). "
                   "An import shows exactly what it changes first, and keeps a backup. Calibration (boxes, colours, "
                   "pictures) isn't changed.", fg=G.MUTED, font=G.SMALL, wraplength=760, justify="left").pack(anchor="w")
        r = tk.Frame(box, bg=G.PANEL)
        r.pack(anchor="w", pady=(6, 2))
        G.button(r, "⇩  Import setup…", self.app.import_setup, kind="primary", font=G.FONT, pady=5).pack(side="left")
        G.button(r, "⇧  Export my setup…", self.app.export_setup, font=G.FONT, pady=5).pack(side="left", padx=8)

    def _box(self, title):
        f = tk.Frame(self.root_, bg=G.PANEL, highlightthickness=1, highlightbackground=G.BORDER)
        f.pack(fill="x", pady=6)
        label(f, title.upper(), fg=G.MUTED, font=(G.FONT_BOLD, 9)).pack(anchor="w", padx=12, pady=(8, 2))
        inner = tk.Frame(f, bg=G.PANEL)
        inner.pack(fill="x", padx=12, pady=(0, 10))
        return inner

    def _theme(self):
        self._set_theme(self.theme_get())

    def _set_theme(self, key):
        if key == core.get_settings(self.app.cfg).get("theme"):
            return
        self.app.cfg.setdefault("settings", {})["theme"] = key
        core.save_config(self.app.cfg)
        self.app.restart_ui()

    def _watch_opts(self):
        st = self.app.cfg.setdefault("settings", {})
        for k, v in self.wv.items():
            st[k] = bool(v.get())
        core.save_config(self.app.cfg)            # read live by the watches (no restart needed)

    def _rec_opts(self):
        st = self.app.cfg.setdefault("settings", {})
        for k, v in self.rv.items():
            st[k] = bool(v.get())
        core.save_config(self.app.cfg)
