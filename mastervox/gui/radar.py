"""Radar view: everything around you, distance from centre = signal strength."""
from __future__ import annotations

import math
import random
import tkinter as tk

from ..rf import estimate_distance
from . import theme as T
from .theme import ACCENT, BG, DIM, GRID, GRID2, KIND_COLORS, S, TEXT, blend, ease, fade

RSSI_NEAR, RSSI_FAR = -25.0, -100.0


class Blip:
    __slots__ = ("key", "x", "y", "tx", "ty", "flash", "angle", "color", "dev", "ripple_phase", "alive")

    def __init__(self, key, angle, color):
        self.key = key
        self.angle = angle
        self.color = color
        self.x = self.y = self.tx = self.ty = None
        self.flash = 0.0
        self.dev = None
        self.ripple_phase = random.random()
        self.alive = 1.0


class RadarView:
    title = "Radar"

    def __init__(self, parent, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=BG)
        self.c = tk.Canvas(self.frame, bg=BG, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Configure>", lambda e: self._static())
        self.c.bind("<Motion>", self._motion)
        self.c.bind("<Leave>", lambda e: setattr(self, "hover", None))
        self.c.bind("<Button-1>", self._click)
        self.blips: dict = {}
        self.sweep = 0.0
        self.hover = None
        self.packets: list[list] = []   # [progress, direction(+1 down,-1 up), target_key]
        self.traffic = {}
        self.spawn_acc = {"down": 0.0, "up": 0.0, "bt": 0.0}
        self.cx = self.cy = self.R = 0

    # ------------------------------------------------------------- geometry
    def _geom(self):
        w, h = self.c.winfo_width(), self.c.winfo_height()
        self.cx, self.cy = w / 2, h / 2 + S(6)
        self.R = max(50, min(w, h) / 2 - S(34))

    def _radius(self, rssi):
        if rssi is None:
            return self.R * 0.97
        f = (RSSI_NEAR - rssi) / (RSSI_NEAR - RSSI_FAR)
        return self.R * (0.12 + 0.85 * max(0.0, min(1.0, f)))

    def _static(self):
        self._geom()
        c, cx, cy, R = self.c, self.cx, self.cy, self.R
        c.delete("static")
        c.create_oval(cx - R, cy - R, cx + R, cy + R, fill="#07101e", outline=GRID2, width=S(2), tags="static")
        for rssi in (-40, -55, -70, -85):
            r = self._radius(rssi)
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=GRID, dash=(2, 4), tags="static")
            d = estimate_distance(rssi, "wifi", 2437)
            c.create_text(cx + S(4), cy - r - S(2), text=f"{rssi} dBm  ≈{d:.0f} m", anchor="sw",
                          fill=fade(DIM, 0.8), font=(T.FONT, 8), tags="static")
        for a in range(0, 360, 30):
            rad = math.radians(a)
            c.create_line(cx + math.cos(rad) * self.R * 0.12, cy + math.sin(rad) * self.R * 0.12,
                          cx + math.cos(rad) * R, cy + math.sin(rad) * R, fill="#0f1a2e", tags="static")
        c.create_text(S(12), c.winfo_height() - S(10), anchor="sw", fill=DIM, font=(T.FONT, 9),
                      text="Closer to centre = stronger signal (≈ closer). Angle is arbitrary: "
                           "one antenna can't tell direction.  Click a blip for details.",
                      tags="static")
        c.tag_lower("static")

    # ------------------------------------------------------------- data
    def set_data(self, devices, traffic):
        self.traffic = traffic
        keys = set()
        for d in devices:
            if d.kind in ("adsb", "lan"):
                continue          # not heard over the air by this PC
            keys.add(d.key)
            b = self.blips.get(d.key)
            if b is None:
                ang = (T.stable_hash(f"{d.kind}{d.uid}") % 3600) / 10.0
                b = self.blips[d.key] = Blip(d.key, ang, KIND_COLORS.get(d.kind, ACCENT))
                b.flash = 1.0
            b.dev = d
            b.alive = 1.0
        for k in list(self.blips):
            if k not in keys:
                self.blips[k].alive -= 0.34          # fade out over ~3 refreshes
                if self.blips[k].alive <= 0:
                    del self.blips[k]

    # ------------------------------------------------------------- frame
    def tick(self, t, dt):
        c = self.c
        if self.R == 0:
            self._static()
        cx, cy, R = self.cx, self.cy, self.R
        c.delete("dyn")
        prev = self.sweep
        self.sweep = (self.sweep + dt * 80) % 360
        # sweep trail
        for i in range(22):
            a = math.radians(self.sweep - i * 1.6)
            col = blend("#07101e", ACCENT, (1 - i / 22) ** 2 * 0.55)
            c.create_line(cx, cy, cx + math.cos(a) * R, cy + math.sin(a) * R, fill=col,
                          width=S(2) if i == 0 else 1, tags="dyn")
        sel = self.app.selected
        labels = sorted((b for b in self.blips.values() if b.dev and b.dev.rssi is not None
                         and "hidden" not in b.dev.tags),
                        key=lambda b: -(b.dev.rssi or -200))[:7]
        label_keys = {b.key for b in labels}
        strong = sorted((b for b in self.blips.values() if b.dev and b.dev.rssi is not None),
                        key=lambda b: -(b.dev.rssi or -200))[:30]
        ripple_keys = {b.key for b in strong}
        connected = []
        for b in self.blips.values():
            d = b.dev
            if not self.app.visible(d):
                continue
            r = self._radius(d.rssi)
            a = math.radians(b.angle)
            b.tx, b.ty = cx + math.cos(a) * r, cy + math.sin(a) * r
            if b.x is None:
                b.x, b.y = cx, cy
            b.x, b.y = ease(b.x, b.tx, dt, 3), ease(b.y, b.ty, dt, 3)
            # flash when the sweep passes over
            diff = (self.sweep - b.angle) % 360
            if diff < (self.sweep - prev) % 360 + 0.5:
                b.flash = 1.0
            b.flash = max(0.0, b.flash - dt * 0.45)
            bright = (0.35 + 0.65 * b.flash) * b.alive
            col = fade(b.color, bright)
            size = S(4 if d.kind in ("ble", "lan") else 5)
            if d.kind == "wifi":
                # beacons ripple out from APs
                ph = (t / 2.6 + b.ripple_phase) % 1.0
                if ph < 0.6 and b.key in ripple_keys:
                    rr = size + ph / 0.6 * S(26)
                    c.create_oval(b.x - rr, b.y - rr, b.x + rr, b.y + rr,
                                  outline=fade(b.color, 0.5 * (1 - ph / 0.6) * b.alive), tags="dyn")
                c.create_rectangle(b.x - size, b.y - size, b.x + size, b.y + size, fill=col, outline="",
                                   tags="dyn")
            elif d.kind in ("ble", "bt"):
                ph = (t / 1.7 + b.ripple_phase) % 1.0
                if ph < 0.4 and d.kind == "ble" and b.key in ripple_keys:
                    rr = size + ph / 0.4 * S(14)
                    c.create_oval(b.x - rr, b.y - rr, b.x + rr, b.y + rr,
                                  outline=fade(b.color, 0.45 * (1 - ph / 0.4) * b.alive), tags="dyn")
                c.create_oval(b.x - size, b.y - size, b.x + size, b.y + size, fill=col, outline="", tags="dyn")
            else:
                c.create_polygon(b.x, b.y - size - 1, b.x + size + 1, b.y + size, b.x - size - 1, b.y + size,
                                 fill=col, outline="", tags="dyn")
            if "tracker" in d.tags:
                c.create_oval(b.x - size - S(4), b.y - size - S(4), b.x + size + S(4), b.y + size + S(4),
                              outline=fade("#ff6b6b", 0.4 + 0.6 * T.pulse(t, 1.0)), width=S(2), tags="dyn")
            if d.kind == "wifi" and d.props.get("grade") == "F":
                c.create_text(b.x + size + S(2), b.y - size - S(2), text="!", fill="#ff6b6b",
                              font=(T.FONT, 9, "bold"), anchor="sw", tags="dyn")
            if d.connected:
                connected.append(b)
            if b.key == sel:
                rr = size + S(8) + S(3) * T.pulse(t, 0.8)
                c.create_oval(b.x - rr, b.y - rr, b.x + rr, b.y + rr, outline="white", width=S(2), tags="dyn")
            if b.key == sel or b.key in label_keys or d.connected:
                c.create_text(b.x + size + S(5), b.y, text=d.label[:22], anchor="w",
                              fill=fade(TEXT, 0.9 * b.alive), font=(T.FONT, 8), tags="dyn")
        self._links(t, dt, connected)
        # YOU in the middle
        pr = S(10) + S(4) * T.pulse(t, 2.0)
        c.create_oval(cx - pr - S(8), cy - pr - S(8), cx + pr + S(8), cy + pr + S(8),
                      outline=fade(ACCENT, 0.3), tags="dyn")
        T.draw_laptop(c, cx, cy + S(6), S(14), ACCENT)
        c.create_text(cx, cy + S(24), text="YOU", fill=ACCENT, font=(T.FONT, 9, "bold"), tags="dyn")
        self._legend()
        if self.hover and self.hover in self.blips:
            self._tooltip(self.blips[self.hover])

    def _links(self, t, dt, connected):
        """Animated packets between you and whatever you're connected to."""
        c = self.c
        tr = self.traffic or {}
        for b in connected:
            col = KIND_COLORS.get(b.dev.kind, ACCENT)
            c.create_line(self.cx, self.cy, b.x, b.y, fill=fade(col, 0.45), dash=(4, 4), width=S(2), tags="dyn")
        wifi_link = next((b for b in connected if b.dev.kind == "wifi"), None)
        bt_links = [b for b in connected if b.dev.kind == "bt"]
        if wifi_link:
            for name, bps in (("down", tr.get("down_bps", 0)), ("up", tr.get("up_bps", 0))):
                rate = 0 if bps < 50 else min(14.0, 1.5 * math.log10(bps))
                self.spawn_acc[name] += rate * dt
                while self.spawn_acc[name] >= 1:
                    self.spawn_acc[name] -= 1
                    self.packets.append([0.0, 1 if name == "down" else -1, wifi_link.key])
        if bt_links:
            self.spawn_acc["bt"] += 4 * dt
            while self.spawn_acc["bt"] >= 1:
                self.spawn_acc["bt"] -= 1
                self.packets.append([0.0, 1, random.choice(bt_links).key])
        keep = []
        for p in self.packets:
            p[0] += dt * 0.9
            b = self.blips.get(p[2])
            if p[0] >= 1 or b is None or b.x is None:
                continue
            keep.append(p)
            f = p[0] if p[1] < 0 else 1 - p[0]
            x = self.cx + (b.x - self.cx) * f
            y = self.cy + (b.y - self.cy) * f
            col = T.DOWN_COLOR if p[1] > 0 else T.UP_COLOR
            if b.dev and b.dev.kind == "bt":
                col = KIND_COLORS["bt"]
            s = S(3)
            c.create_rectangle(x - s, y - s, x + s, y + s, fill=col, outline="", tags="dyn")
        self.packets = keep[-200:]

    def _legend(self):
        c = self.c
        counts = {}
        for b in self.blips.values():
            if b.dev and self.app.visible(b.dev):
                counts[b.dev.kind] = counts.get(b.dev.kind, 0) + 1
        y = S(14)
        from ..models import KINDS
        for kind, n in sorted(counts.items(), key=lambda kv: list(KINDS).index(kv[0]) if kv[0] in KINDS else 99):
            col = KIND_COLORS.get(kind, ACCENT)
            c.create_oval(S(12), y - S(5), S(22), y + S(5), fill=col, outline="", tags="dyn")
            c.create_text(S(28), y, text=f"{KINDS.get(kind, kind)}: {n}", anchor="w", fill=TEXT,
                          font=(T.FONT, 9), tags="dyn")
            y += S(18)
        tr = self.traffic or {}
        if tr.get("down_bps") is not None:
            from ..rf import human_rate
            c.create_text(c.winfo_width() - S(12), S(14), anchor="e", fill=T.DOWN_COLOR, font=(T.FONT, 9),
                          text=f"↓ {human_rate(tr.get('down_bps', 0))}", tags="dyn")
            c.create_text(c.winfo_width() - S(12), S(32), anchor="e", fill=T.UP_COLOR, font=(T.FONT, 9),
                          text=f"↑ {human_rate(tr.get('up_bps', 0))}", tags="dyn")

    def _tooltip(self, b):
        d = b.dev
        if not d or b.x is None:
            return
        dist = estimate_distance(d.rssi, d.kind, d.props.get("freq_mhz"), d.props.get("tx_power"))
        lines = [d.label, f"{d.rssi} dBm" + (f"  ≈{dist:.1f} m" if dist else ""),
                 d.props.get("security") or d.category or ""]
        if d.vendor:
            lines.append(d.vendor)
        text = "\n".join(x for x in lines if x)
        x, y = b.x + S(14), b.y + S(10)
        tid = self.c.create_text(x + S(6), y + S(4), text=text, anchor="nw", fill=TEXT, font=(T.FONT, 9),
                                 tags="dyn")
        x0, y0, x1, y1 = self.c.bbox(tid)
        rid = self.c.create_rectangle(x0 - S(6), y0 - S(4), x1 + S(6), y1 + S(4), fill=T.PANEL2,
                                      outline=b.color, tags="dyn")
        self.c.tag_raise(tid, rid)

    # ------------------------------------------------------------- input
    def _nearest(self, x, y):
        best, bd = None, (S(12)) ** 2
        for b in self.blips.values():
            if b.x is None or not b.dev or not self.app.visible(b.dev):
                continue
            dd = (b.x - x) ** 2 + (b.y - y) ** 2
            if dd < bd:
                best, bd = b.key, dd
        return best

    def _motion(self, e):
        self.hover = self._nearest(e.x, e.y)

    def _click(self, e):
        k = self._nearest(e.x, e.y)
        if k:
            self.app.select(k)
