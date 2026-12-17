"""Colours, fonts and small drawing helpers shared by all views."""
from __future__ import annotations

import hashlib
import math
import tkinter as tk
from tkinter import font as tkfont, ttk

BG = "#0a0f1c"
PANEL = "#111a2c"
PANEL2 = "#16223a"
GRID = "#1d2b45"
GRID2 = "#2a3c5c"
TEXT = "#e6edf3"
DIM = "#8b98a9"
ACCENT = "#00e5ff"

KIND_COLORS = {
    "wifi": "#4dabf7", "ble": "#b197fc", "bt": "#e599f7", "lan": "#69db7c",
    "sdr": "#ffa94d", "lora": "#ff8787", "adsb": "#ffd43b",
}
KIND_ICON = {"wifi": "📶", "ble": "ᛒ", "bt": "🎧", "lan": "🖧", "sdr": "📻", "lora": "📡", "adsb": "✈"}
GRADE_COLORS = {"A": "#40c057", "B": "#a9e34b", "C": "#ffd43b", "D": "#ff922b", "F": "#ff6b6b", "?": DIM}
LEVEL_COLORS = {"info": TEXT, "good": "#69db7c", "warn": "#ffa94d", "alert": "#ff6b6b", "learn": "#74c0fc"}
DOWN_COLOR = "#4dabf7"
UP_COLOR = "#ffa94d"

PALETTE = ["#4dabf7", "#ff8787", "#69db7c", "#ffd43b", "#da77f2", "#38d9a9", "#ffa94d",
           "#748ffc", "#f783ac", "#a9e34b", "#3bc9db", "#e599f7", "#ffc078", "#8ce99a"]

SCALE = 1.0
FONT = "TkDefaultFont"
MONO = "TkFixedFont"


def S(v: float) -> int:
    """Scale a pixel size for the screen DPI."""
    return int(round(v * SCALE))


def init(root: tk.Tk) -> None:
    global SCALE, FONT, MONO
    SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    fams = set(tkfont.families(root))
    for f in ("Segoe UI", "Inter", "Cantarell", "Ubuntu", "DejaVu Sans", "Helvetica"):
        if f in fams:
            FONT = f
            break
    for f in ("Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", "Courier New"):
        if f in fams:
            MONO = f
            break
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(bg=BG)
    style.configure(".", background=PANEL, foreground=TEXT, fieldbackground=PANEL2,
                    bordercolor=GRID, lightcolor=PANEL, darkcolor=PANEL, font=(FONT, 10))
    style.configure("TFrame", background=PANEL)
    style.configure("Bg.TFrame", background=BG)
    style.configure("TLabel", background=PANEL, foreground=TEXT)
    style.configure("Bg.TLabel", background=BG, foreground=TEXT)
    style.configure("Dim.TLabel", background=PANEL, foreground=DIM)
    style.configure("Title.TLabel", background=BG, foreground=ACCENT, font=(FONT, 16, "bold"))
    style.configure("H.TLabel", background=PANEL, foreground=ACCENT, font=(FONT, 12, "bold"))
    style.configure("TButton", background=PANEL2, foreground=TEXT, borderwidth=1, focusthickness=0,
                    padding=(S(8), S(3)))
    style.map("TButton", background=[("active", GRID2), ("disabled", PANEL)],
              foreground=[("disabled", DIM)])
    style.configure("Accent.TButton", background="#0b7285", foreground="white")
    style.map("Accent.TButton", background=[("active", "#0c8599")])
    style.configure("TCheckbutton", background=BG, foreground=TEXT)
    style.map("TCheckbutton", background=[("active", BG)])
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(S(4), S(4), 0, 0))
    style.configure("TNotebook.Tab", background=PANEL, foreground=DIM, padding=(S(14), S(5)),
                    font=(FONT, 10, "bold"), borderwidth=0)
    style.map("TNotebook.Tab", background=[("selected", PANEL2)], foreground=[("selected", ACCENT)])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=S(22), borderwidth=0, font=(FONT, 9))
    style.configure("Treeview.Heading", background=PANEL2, foreground=DIM, font=(FONT, 9, "bold"),
                    borderwidth=0, relief="flat")
    style.map("Treeview", background=[("selected", "#1c3d5a")], foreground=[("selected", "white")])
    style.map("Treeview.Heading", background=[("active", GRID2)])
    style.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=TEXT,
                    arrowcolor=TEXT)
    style.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", PANEL2)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    style.configure("TEntry", fieldbackground=PANEL2, foreground=TEXT, insertcolor=TEXT)
    style.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=PANEL, arrowcolor=DIM,
                    bordercolor=PANEL)
    style.configure("TPanedwindow", background=BG)
    style.configure("Banner.TFrame", background="#3d2e00")
    style.configure("Banner.TLabel", background="#3d2e00", foreground="#ffe066", font=(FONT, 10))


# ---------------------------------------------------------------- colour maths
def _rgb(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def blend(c1: str, c2: str, t: float) -> str:
    """Mix colour c1 -> c2 by t (0..1). Used for fades since Tk has no alpha."""
    t = max(0.0, min(1.0, t))
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def fade(c: str, alpha: float) -> str:
    """Pretend-alpha: blend colour towards the background."""
    return blend(BG, c, alpha)


def stable_hash(s: str) -> int:
    return int(hashlib.md5(s.encode("utf-8", "replace")).hexdigest()[:8], 16)


def color_for(s: str) -> str:
    return PALETTE[stable_hash(s) % len(PALETTE)]


def ease(cur: float, target: float, dt: float, speed: float = 4.0) -> float:
    return cur + (target - cur) * min(1.0, dt * speed)


# ---------------------------------------------------------------- icons
def draw_laptop(c: tk.Canvas, x, y, s, color, tags="dyn"):
    w, h = s * 1.4, s * 0.9
    c.create_rectangle(x - w / 2, y - h, x + w / 2, y, outline=color, width=S(2), fill=PANEL2, tags=tags)
    c.create_rectangle(x - w / 2 + 4, y - h + 4, x + w / 2 - 4, y - 4, outline="", fill=fade(color, 0.25), tags=tags)
    c.create_polygon(x - w / 2 - s * 0.2, y + s * 0.22, x + w / 2 + s * 0.2, y + s * 0.22,
                     x + w / 2, y + 2, x - w / 2, y + 2, outline=color, fill=PANEL2, width=S(2), tags=tags)


def draw_router(c: tk.Canvas, x, y, s, color, tags="dyn"):
    w, h = s * 1.5, s * 0.5
    c.create_rectangle(x - w / 2, y - h / 2, x + w / 2, y + h / 2, outline=color, width=S(2),
                       fill=PANEL2, tags=tags)
    for dx in (-w / 3, w / 3):
        c.create_line(x + dx, y - h / 2, x + dx * 1.2, y - h / 2 - s * 0.6, fill=color, width=S(2), tags=tags)
    for i in range(4):
        c.create_oval(x - w / 3 + i * w / 5 - 2, y - 2, x - w / 3 + i * w / 5 + 2, y + 2,
                      fill="#69db7c", outline="", tags=tags)


def draw_cloud(c: tk.Canvas, x, y, s, color, tags="dyn"):
    for dx, dy, r in ((-0.6, 0.1, 0.45), (0, -0.2, 0.6), (0.6, 0.05, 0.5), (0.2, 0.25, 0.45), (-0.25, 0.25, 0.45)):
        c.create_oval(x + (dx - r) * s, y + (dy - r) * s, x + (dx + r) * s, y + (dy + r) * s,
                      fill=PANEL2, outline=color, width=S(2), tags=tags)
    for dx, dy, r in ((-0.6, 0.1, 0.45), (0, -0.2, 0.6), (0.6, 0.05, 0.5), (0.2, 0.25, 0.45), (-0.25, 0.25, 0.45)):
        r2 = r - 0.06
        c.create_oval(x + (dx - r2) * s, y + (dy - r2) * s, x + (dx + r2) * s, y + (dy + r2) * s,
                      fill=PANEL2, outline="", tags=tags)


def draw_headphones(c: tk.Canvas, x, y, s, color, tags="dyn"):
    c.create_arc(x - s * 0.6, y - s * 0.7, x + s * 0.6, y + s * 0.5, start=0, extent=180, style="arc",
                 outline=color, width=S(3), tags=tags)
    for dx in (-0.6, 0.6):
        c.create_rectangle(x + dx * s - s * 0.15, y - s * 0.1, x + dx * s + s * 0.15, y + s * 0.35,
                           fill=color, outline="", tags=tags)


def pulse(t: float, period: float = 1.5) -> float:
    return 0.5 + 0.5 * math.sin(t * 2 * math.pi / period)
