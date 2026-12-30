"""Colour themes for Daniels Macro Recorder.

Every colour the app draws comes from one of these names, so a new screen or widget automatically
works in every theme (Dan's rule: changes must land in all themes). Add a new colour name here to
ALL themes at once (the test checks every theme has every name)."""

NAMES = ("BG", "PANEL", "PANEL_2", "BORDER", "GOLD", "TEXT", "MUTED", "GREEN", "RED", "ORANGE", "YELLOW", "GREY",
         "ON_ACCENT", "ON_COLOUR", "ACCENT_HOVER", "NORMAL_HOVER", "RED_HOVER", "GREEN_HOVER", "IMG_BG", "SELECT",
         "ACCENT_DARK", "INFO", "BLUE",
         "STEP_KEY", "STEP_MOUSE", "STEP_WAIT", "STEP_COND", "STEP_LOOP", "STEP_START", "FONT_FAMILY", "FONT_BOLD",
         "MONO")

THEMES = {
    "graphite": {
        "label": "Graphite & gold",
        "BG": "#14110e", "PANEL": "#201b16", "PANEL_2": "#2a231c", "BORDER": "#3a3026", "GOLD": "#c9a45c",
        "TEXT": "#ece4d4", "MUTED": "#9c917f", "GREEN": "#3fae5a", "RED": "#c94a43", "ORANGE": "#d9822b",
        "YELLOW": "#f2cf86", "GREY": "#4a4339", "ON_ACCENT": "#1a140c", "ON_COLOUR": "#1a140c",
        "ACCENT_HOVER": "#dcb873", "NORMAL_HOVER": "#3a3128", "RED_HOVER": "#d9605a", "GREEN_HOVER": "#4fc46b",
        "IMG_BG": "#0c0a08", "SELECT": "#6b5222", "ACCENT_DARK": "#a8853f", "INFO": "#3d7fc9", "BLUE": "#7fb4e6",
        "STEP_KEY": "#5aa9e6", "STEP_MOUSE": "#b48ce6", "STEP_WAIT": "#8c836f", "STEP_COND": "#e6a23c",
        "STEP_LOOP": "#4fc1b0", "STEP_START": "#e0b15a",
        "FONT_FAMILY": "Segoe UI", "FONT_BOLD": "Segoe UI Semibold", "MONO": "Consolas",
    },
    "neon": {
        "label": "Midnight neon",
        "BG": "#0b1020", "PANEL": "#121a33", "PANEL_2": "#182446", "BORDER": "#26335c", "GOLD": "#38e1ff",
        "TEXT": "#dfe7ff", "MUTED": "#7d8ab3", "GREEN": "#2fd48a", "RED": "#ff4d6d", "ORANGE": "#ff9f43",
        "YELLOW": "#ffd166", "GREY": "#3a4670", "ON_ACCENT": "#06121f", "ON_COLOUR": "#06121f",
        "ACCENT_HOVER": "#7ff0ff", "NORMAL_HOVER": "#22305a", "RED_HOVER": "#ff7088", "GREEN_HOVER": "#5ee6a6",
        "IMG_BG": "#070b16", "SELECT": "#154a6b", "ACCENT_DARK": "#1a9ab3", "INFO": "#3d7fff", "BLUE": "#8ab4ff",
        "STEP_KEY": "#38e1ff", "STEP_MOUSE": "#ff5fd2", "STEP_WAIT": "#6c7aa6", "STEP_COND": "#ffd166",
        "STEP_LOOP": "#7cf29c", "STEP_START": "#38e1ff",
        "FONT_FAMILY": "Segoe UI", "FONT_BOLD": "Segoe UI Semibold", "MONO": "Consolas",
    },
    "arcane": {
        "label": "Arcane violet",
        "BG": "#140f1f", "PANEL": "#1d1630", "PANEL_2": "#261d3d", "BORDER": "#3a2d5c", "GOLD": "#b98cff",
        "TEXT": "#ece6ff", "MUTED": "#9486b8", "GREEN": "#4cc38a", "RED": "#e0507a", "ORANGE": "#ff9a5c",
        "YELLOW": "#ffd27f", "GREY": "#3e3360", "ON_ACCENT": "#170d2b", "ON_COLOUR": "#170d2b",
        "ACCENT_HOVER": "#d1b3ff", "NORMAL_HOVER": "#312650", "RED_HOVER": "#ef7397", "GREEN_HOVER": "#6fd6a3",
        "IMG_BG": "#0d0916", "SELECT": "#4b3380", "ACCENT_DARK": "#7d5cc7", "INFO": "#6c8cff", "BLUE": "#9fb8ff",
        "STEP_KEY": "#8fb8ff", "STEP_MOUSE": "#e08cff", "STEP_WAIT": "#8a7fae", "STEP_COND": "#ffb36b",
        "STEP_LOOP": "#6be0c8", "STEP_START": "#b98cff",
        "FONT_FAMILY": "Segoe UI", "FONT_BOLD": "Segoe UI Semibold", "MONO": "Consolas",
    },
    "ember": {
        "label": "Ember forge",
        "BG": "#120d0b", "PANEL": "#1c1411", "PANEL_2": "#261a15", "BORDER": "#3d2620", "GOLD": "#ff6a2b",
        "TEXT": "#f2e4dc", "MUTED": "#9a7e72", "GREEN": "#4caf50", "RED": "#e53935", "ORANGE": "#ff9800",
        "YELLOW": "#ffd84a", "GREY": "#4a332b", "ON_ACCENT": "#1a0a04", "ON_COLOUR": "#1a0a04",
        "ACCENT_HOVER": "#ff8f5c", "NORMAL_HOVER": "#33221b", "RED_HOVER": "#ef5a56", "GREEN_HOVER": "#66c26a",
        "IMG_BG": "#0b0706", "SELECT": "#7a2e14", "ACCENT_DARK": "#b3471a", "INFO": "#3d7fc9", "BLUE": "#8fb6e6",
        "STEP_KEY": "#ffb02e", "STEP_MOUSE": "#ff5e7a", "STEP_WAIT": "#9a7e72", "STEP_COND": "#ffd84a",
        "STEP_LOOP": "#ff8a4c", "STEP_START": "#ff6a2b",
        "FONT_FAMILY": "Segoe UI", "FONT_BOLD": "Segoe UI Semibold", "MONO": "Consolas",
    },
    "terminal": {
        "label": "Terminal",
        "BG": "#050805", "PANEL": "#0a110a", "PANEL_2": "#0f1a0f", "BORDER": "#1d3a1d", "GOLD": "#39ff6e",
        "TEXT": "#b8f5b8", "MUTED": "#4f8a4f", "GREEN": "#1fbf4f", "RED": "#ff4d4d", "ORANGE": "#ffb347",
        "YELLOW": "#e8ff5a", "GREY": "#1f3a1f", "ON_ACCENT": "#021204", "ON_COLOUR": "#021204",
        "ACCENT_HOVER": "#8affa8", "NORMAL_HOVER": "#153015", "RED_HOVER": "#ff7070", "GREEN_HOVER": "#5ee68a",
        "IMG_BG": "#020402", "SELECT": "#145a24", "ACCENT_DARK": "#1f9e43", "INFO": "#2fbf9f", "BLUE": "#7fe0c8",
        "STEP_KEY": "#39ff6e", "STEP_MOUSE": "#8affc1", "STEP_WAIT": "#4f8a4f", "STEP_COND": "#e8ff5a",
        "STEP_LOOP": "#5affd6", "STEP_START": "#39ff6e",
        "FONT_FAMILY": "Consolas", "FONT_BOLD": "Consolas", "MONO": "Consolas",
    },
}

DEFAULT = "graphite"


def palette(name: str) -> dict:
    t = THEMES.get(name) or THEMES[DEFAULT]
    return {k: t[k] for k in NAMES}


def labels() -> dict:
    return {k: v["label"] for k, v in THEMES.items()}
