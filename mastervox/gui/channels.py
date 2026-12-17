"""Channel view: WiFi networks drawn as 'hills' over the frequencies they occupy."""
from __future__ import annotations

import tkinter as tk

from ..insights import channel_analysis
from ..rf import channel_to_freq
from . import theme as T
from .theme import ACCENT, BG, DIM, GRID, S, TEXT, color_for, ease, fade

BANDS = {
    "2.4 GHz": (2400, 2496, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]),
    "5 GHz": (5160, 5895, [36, 44, 52, 60, 100, 108, 116, 124, 132, 140, 149, 157, 165]),
    "6 GHz": (5935, 7125, [1, 33, 65, 97, 129, 161, 193, 225]),
}
TOP_DBM, FLOOR_DBM = -20.0, -100.0


class ChannelView:
    title = "Channels"

    def __init__(self, parent, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=BG)
        self.c = tk.Canvas(self.frame, bg=BG, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Motion>", self._motion)
        self.c.bind("<Button-1>", self._click)
        self.aps = []
        self.level: dict = {}      # key -> displayed dBm (animated)
        self.peaks: dict = {}      # key -> (x, y) for hit-testing
        self.analysis = {}
        self.hover = None

    def set_data(self, devices, traffic):
        self.aps = [d for d in devices if d.kind == "wifi" and d.props.get("channel") and self.app.visible(d)]
        self.analysis = channel_analysis(self.aps)

    def _panels(self):
        bands = ["2.4 GHz", "5 GHz"]
        if any(d.props.get("band") == "6 GHz" for d in self.aps):
            bands.append("6 GHz")
        return bands

    def tick(self, t, dt):
        c = self.c
        c.delete("all")
        if c.winfo_width() < S(200) or c.winfo_height() < S(150):
            return
        w, h = c.winfo_width(), c.winfo_height()
        bands = self._panels()
        top_pad = S(30)
        ph = (h - top_pad - S(10)) / len(bands)
        c.create_text(S(12), S(14), anchor="w", fill=TEXT, font=(T.FONT, 11, "bold"),
                      text="Who's using which slice of the airwaves?")
        c.create_text(w - S(12), S(14), anchor="e", fill=DIM, font=(T.FONT, 9),
                      text="Height = signal strength · width = channel width · same colour = same network name")
        self.peaks = {}
        for i, band in enumerate(bands):
            self._panel(band, S(54), top_pad + i * ph, w - S(16), top_pad + (i + 1) * ph - S(8), t, dt)
        if self.hover:
            self._tooltip()

    def _panel(self, band, x0, y0, x1, y1, t, dt):
        c = self.c
        fmin, fmax, ticks = BANDS[band]
        plot_top, plot_bot = y0 + S(22), y1 - S(24)

        def fx(f):
            return x0 + (f - fmin) / (fmax - fmin) * (x1 - x0)

        def dy(dbm):
            v = (dbm - FLOOR_DBM) / (TOP_DBM - FLOOR_DBM)
            return plot_bot - max(0, min(1, v)) * (plot_bot - plot_top)

        c.create_rectangle(x0, plot_top, x1, plot_bot, fill="#07101e", outline=GRID)
        if band == "5 GHz":
            c.create_rectangle(fx(5250), plot_top, fx(5730), plot_bot, fill="#151a2a", outline="", stipple="gray50")
            c.create_text((fx(5250) + fx(5730)) / 2, plot_top + S(8), text="DFS channels (shared with radar)",
                          fill=fade(DIM, 0.8), font=(T.FONT, 8))
        for dbm in (-90, -70, -50, -30):
            c.create_line(x0, dy(dbm), x1, dy(dbm), fill=GRID, dash=(2, 4))
            c.create_text(x0 - S(4), dy(dbm), text=str(dbm), anchor="e", fill=DIM, font=(T.FONT, 8))
        n_band = sum(1 for d in self.aps if d.props.get("band") == band)
        c.create_text(x0, y0 + S(8), anchor="w", fill=ACCENT, font=(T.FONT, 10, "bold"),
                      text=f"{band}  ·  {n_band} radios")
        for ch in ticks:
            f = channel_to_freq(ch, band)
            if f is None:
                continue
            x = fx(f)
            special = band == "2.4 GHz" and ch in (1, 6, 11)
            c.create_line(x, plot_bot, x, plot_bot + S(4), fill=ACCENT if special else DIM)
            c.create_text(x, plot_bot + S(12), text=str(ch), fill=ACCENT if special else DIM,
                          font=(T.FONT, 8, "bold" if special else "normal"))
        if band == "2.4 GHz":
            c.create_text(x1, y0 + S(8), anchor="e", fill=DIM, font=(T.FONT, 8),
                          text="channels 1 · 6 · 11 don't overlap - the only 'clean' choices")
        aps = sorted((d for d in self.aps if d.props.get("band") == band), key=lambda d: d.rssi or -200)
        labelled = 0
        used_label_boxes = []
        sel = self.app.selected
        for d in aps:
            f = d.props.get("freq_mhz") or channel_to_freq(d.props["channel"], band)
            if not f:
                continue
            width = d.props.get("width", 20)
            center = f
            if width >= 40 and band != "2.4 GHz":
                center = self._bonded_center(d.props["channel"], width, band) or f
            elif width >= 40:   # 2.4 GHz 40 MHz: secondary 20 MHz sits above or below the primary
                off = d.props.get("ht_offset") or (1 if d.props["channel"] <= 7 else -1)
                center = f + 10 * off
            lvl = self.level.get(d.key, FLOOR_DBM)
            lvl = ease(lvl, d.rssi or FLOOR_DBM, dt, 3)
            self.level[d.key] = lvl
            half = width / 2
            xa, xb = max(x0, fx(center - half)), min(x1, fx(center + half))
            ytop = dy(lvl)
            sh = (xb - xa) * 0.12
            pts = [max(x0, xa - sh), plot_bot, xa + sh * 0.3, ytop + (plot_bot - ytop) * 0.25, xa + sh, ytop,
                   xb - sh, ytop, xb - sh * 0.3, ytop + (plot_bot - ytop) * 0.25, min(x1, xb + sh), plot_bot]
            col = color_for(d.props.get("ssid", d.uid))
            is_sel = d.key == sel
            wline = S(3) if (d.connected or is_sel) else S(1)
            if d.connected:
                col_line = T.blend(col, "#ffffff", 0.3 + 0.4 * T.pulse(t, 1.2))
            else:
                col_line = col
            c.create_polygon(pts, smooth=True, fill=fade(col, 0.35), stipple="gray25", outline="")
            c.create_polygon(pts, smooth=True, fill="", outline=col_line, width=wline)
            mx = (xa + xb) / 2
            self.peaks[d.key] = (mx, ytop, d)
            hidden = "hidden" in d.tags
            if is_sel or d.connected or (labelled < 10 and not hidden):
                txt = d.label[:18] + (" ★" if d.connected else "")
                tw = len(txt) * S(6)
                ly = ytop - S(6)
                for _ in range(25):            # nudge upwards until it doesn't overlap another label
                    hit = next(((bx0, by0, bx1) for (bx0, by0, bx1) in used_label_boxes
                                if abs(by0 - ly) < S(12) and not (mx + tw / 2 < bx0 or mx - tw / 2 > bx1)), None)
                    if not hit:
                        break
                    ly = hit[1] - S(12)
                if ly > plot_top + S(10) or is_sel or d.connected:
                    used_label_boxes.append((mx - tw / 2, ly, mx + tw / 2))
                    c.create_text(mx, ly, text=txt, fill=col,
                                  font=(T.FONT, 8, "bold" if (is_sel or d.connected) else "normal"), anchor="s")
                    labelled += 1
        best = self.analysis.get("best", {}).get(band)
        if best:
            bx = fx(channel_to_freq(best, band))
            c.create_polygon(bx, plot_bot - S(2), bx - S(6), plot_bot - S(12), bx + S(6), plot_bot - S(12),
                             fill="#69db7c", outline="")
            tid = c.create_text(bx, plot_bot - S(16), text=f"least busy: ch {best}", fill="#69db7c",
                                font=(T.FONT, 8, "bold"), anchor="s")
            bb = c.bbox(tid)
            c.tag_lower(c.create_rectangle(bb[0] - 3, bb[1] - 1, bb[2] + 3, bb[3] + 1, fill="#07101e",
                                           outline=""), tid)

    @staticmethod
    def _bonded_center(ch, width, band):
        """Centre frequency of a 40/80/160 MHz channel containing primary channel ch."""
        if band == "5 GHz":
            groups = {40: [(36, 40), (44, 48), (52, 56), (60, 64), (100, 104), (108, 112), (116, 120),
                           (124, 128), (132, 136), (140, 144), (149, 153), (157, 161), (165, 169)],
                      80: [(36, 48), (52, 64), (100, 112), (116, 128), (132, 144), (149, 161)],
                      160: [(36, 64), (100, 128), (149, 177)]}
            for lo, hi in groups.get(width, []):
                if lo <= ch <= hi:
                    return 5000 + (lo + hi) / 2 * 5
        if band == "6 GHz":
            block = {40: 8, 80: 16, 160: 32, 320: 64}.get(width)
            if block:
                lo = ((ch - 1) // block) * block + 1
                return 5950 + (lo + (block - 4) / 2) * 5
        return None

    def _nearest(self, x, y):
        best, bd = None, S(30) ** 2
        for k, (px, py, d) in self.peaks.items():
            dd = (px - x) ** 2 + (py - y) ** 2
            if dd < bd:
                best, bd = k, dd
        return best

    def _motion(self, e):
        self.hover = self._nearest(e.x, e.y)

    def _click(self, e):
        k = self._nearest(e.x, e.y)
        if k:
            self.app.select(k)

    def _tooltip(self):
        if self.hover not in self.peaks:
            return
        px, py, d = self.peaks[self.hover]
        p = d.props
        txt = (f"{d.label}\nch {p.get('channel')} · {p.get('width', 20)} MHz · {d.rssi} dBm\n"
               f"{p.get('security', '')}\n{p.get('standard', '')}")
        tid = self.c.create_text(px + S(12), py + S(10), text=txt, anchor="nw", fill=TEXT, font=(T.FONT, 9))
        x0, y0, x1, y1 = self.c.bbox(tid)
        rid = self.c.create_rectangle(x0 - S(6), y0 - S(4), x1 + S(6), y1 + S(4), fill=T.PANEL2,
                                      outline=color_for(p.get("ssid", d.uid)))
        self.c.tag_raise(tid, rid)
