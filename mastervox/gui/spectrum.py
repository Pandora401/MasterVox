"""Spectrum view: the electromagnetic spectrum on a log scale, from AM radio to UV."""
from __future__ import annotations

import math
import tkinter as tk

from ..rf import human_freq, human_length, wavelength_m
from . import theme as T
from .theme import ACCENT, BG, DIM, GRID, GRID2, S, TEXT, fade

# name, f_lo, f_hi, colour, lesson, live-key (what in MasterVox detects it)
BANDS = [
    ("LF RFID (125 kHz)", 120e3, 135e3, "#adb5bd", "nfc", None),
    ("AM radio", 530e3, 1.7e6, "#ffa8a8", "rf", None),
    ("Shortwave", 3e6, 30e6, "#ffc9c9", "rf", None),
    ("NFC 13.56 MHz", 13.4e6, 13.7e6, "#e599f7", "nfc", None),
    ("FM radio", 87.5e6, 108e6, "#ff8787", "sdr", None),
    ("Air band", 118e6, 137e6, "#ffd8a8", "sdr", None),
    ("NOAA sats / AIS", 137e6, 162e6, "#ffc078", "sdr", None),
    ("ISM 433 (sensors, LoRa)", 433.05e6, 434.79e6, "#ffa94d", "sdr", "sdr"),
    ("TV broadcast", 470e6, 694e6, "#fcc2d7", "rf", None),
    ("LoRa / ISM 868", 863e6, 870e6, "#ff6b6b", "lora", "lora"),
    ("LoRa / ISM 915", 902e6, 928e6, "#ff6b6b", "lora", "lora"),
    ("UHF RFID", 860e6, 960e6, "#e599f7", "nfc", None),
    ("Cellular 2G-5G", 600e6, 3.8e9, "#748ffc", "cellular", None),
    ("ADS-B 1090", 1.088e9, 1.092e9, "#ffd43b", "adsb", "adsb"),
    ("GPS L5/L2", 1.176e9, 1.228e9, "#66d9e8", "gnss", None),
    ("GPS L1", 1.574e9, 1.577e9, "#66d9e8", "gnss", None),
    ("WiFi 2.4 GHz", 2.401e9, 2.495e9, "#4dabf7", "wifi", "wifi24"),
    ("Bluetooth", 2.402e9, 2.480e9, "#b197fc", "bluetooth", "ble"),
    ("Zigbee/Thread", 2.405e9, 2.480e9, "#38d9a9", "zigbee", None),
    ("Microwave oven", 2.45e9, 2.46e9, "#868e96", "rf", None),
    ("WiFi 5 GHz", 5.15e9, 5.895e9, "#4dabf7", "channels", "wifi5"),
    ("WiFi 6 GHz", 5.925e9, 7.125e9, "#4dabf7", "channels", "wifi6"),
    ("UWB", 6.0e9, 8.5e9, "#20c997", "uwb", None),
    ("5G mmWave", 24e9, 40e9, "#748ffc", "cellular", None),
    ("60 GHz WiGig", 57e9, 71e9, "#4dabf7", "wifi", None),
    ("Infrared (remotes)", 3e11, 4.3e14, "#c92a2a", "lifi", None),
    ("Visible light / LiFi", 4.3e14, 7.5e14, "rainbow", "lifi", None),
    ("Ultraviolet", 7.5e14, 3e16, "#9775fa", "spectrum", None),
]

COMPARE = [(1000, "a small town"), (50, "a football pitch"), (5, "a car"), (1, "a person's height"),
           (0.1, "a pen / your hand"), (0.02, "a fingertip"), (2e-3, "a grain of rice"),
           (5e-5, "a human hair"), (1e-6, "a bacterium"), (0, "a virus")]


def _compare(m: float) -> str:
    for size, what in COMPARE:
        if m >= size:
            return what
    return COMPARE[-1][1]


class SpectrumView:
    title = "Spectrum"

    def __init__(self, parent, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=BG)
        self.c = tk.Canvas(self.frame, bg=BG, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Button-1>", self._click)
        self.c.bind("<Motion>", self._motion)
        self.c.bind("<MouseWheel>", self._wheel)
        self.c.bind("<Button-4>", lambda e: self._zoom(e.x, 0.8))
        self.c.bind("<Button-5>", lambda e: self._zoom(e.x, 1.25))
        self.c.bind("<B1-Motion>", self._drag)
        self.c.bind("<Double-Button-1>", lambda e: self._reset())
        self.lo, self.hi = 5.0, 16.0          # log10(Hz) visible range
        self.selected = 16                    # WiFi 2.4 by default
        self.hover = None
        self.boxes = []
        self.live = {}
        self.phase = 0.0
        self._drag_x = None

    def set_data(self, devices, traffic):
        live = {"wifi24": 0, "wifi5": 0, "wifi6": 0, "ble": 0, "sdr": 0, "lora": 0, "adsb": 0}
        for d in devices:
            if d.kind == "wifi":
                live[{"2.4 GHz": "wifi24", "5 GHz": "wifi5", "6 GHz": "wifi6"}.get(d.props.get("band"), "wifi24")] += 1
            elif d.kind in ("ble", "bt"):
                live["ble"] += 1
            elif d.kind in live:
                live[d.kind] += 1
        self.live = live

    def _x(self, f, x0, x1):
        return x0 + (math.log10(f) - self.lo) / (self.hi - self.lo) * (x1 - x0)

    def tick(self, t, dt):
        c = self.c
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < S(200) or h < S(150):
            return                      # not laid out yet
        x0, x1 = S(20), w - S(20)
        self.phase += dt
        # ---------------- wave for selected band
        name, flo, fhi, col, lesson, live = BANDS[self.selected]
        fc = math.sqrt(flo * fhi)
        lam = wavelength_m(fc)
        wave_y, amp = h * 0.13, h * 0.06
        lam_px = max(S(8), min(w * 0.6, S(18) * (math.log10(lam) + 7.5) ** 1.6))
        pts = []
        for x in range(int(x0), int(x1), 3):
            pts += [x, wave_y + amp * math.sin(2 * math.pi * (x - x0) / lam_px - self.phase * 4)]
        wcol = "#ffd43b" if col == "rainbow" else col
        c.create_line(*pts, fill=wcol, width=S(2), smooth=True)
        c.create_line(x0 + S(10), wave_y + amp + S(14), x0 + S(10) + lam_px, wave_y + amp + S(14),
                      fill=TEXT, arrow="both")
        c.create_text(x0 + S(14) + lam_px, wave_y + amp + S(14), anchor="w", fill=TEXT, font=(T.FONT, 10),
                      text=f"one wavelength λ = {human_length(lam)}  (about {_compare(lam)})")
        c.create_text(x0, S(14), anchor="w", fill=ACCENT, font=(T.FONT, 12, "bold"),
                      text=f"{name}:  {human_freq(flo)} – {human_freq(fhi)}")
        c.create_text(x1, S(14), anchor="e", fill=DIM, font=(T.FONT, 9),
                      text="click a band · scroll to zoom · drag to pan · double-click to reset")

        # ---------------- axis
        axis_y = h * 0.30
        c.create_line(x0, axis_y, x1, axis_y, fill=GRID2, width=S(2))
        for e in range(int(math.floor(self.lo)), int(math.ceil(self.hi)) + 1):
            x = self._x(10 ** e, x0, x1)
            if x0 <= x <= x1:
                c.create_line(x, axis_y - S(4), x, h * 0.9, fill=GRID, dash=(1, 6))
                c.create_text(x, axis_y - S(12), text=human_freq(10 ** e), fill=DIM, font=(T.FONT, 8))
                c.create_text(x, axis_y + S(10), text=human_length(wavelength_m(10 ** e)),
                              fill=fade(DIM, 0.6), font=(T.FONT, 7))
        # ---------------- bands, packed into lanes so they don't overlap
        lanes: list[float] = []
        lane_h = S(22)
        top = axis_y + S(26)
        self.boxes = []
        for i, (bname, blo, bhi, bcol, _, bkey) in enumerate(BANDS):
            bx0, bx1 = self._x(blo, x0, x1), self._x(bhi, x0, x1)
            if bx1 < x0 or bx0 > x1:
                continue
            bx0, bx1 = max(bx0, x0), min(bx1, x1)
            if bx1 - bx0 < S(6):
                mid = (bx0 + bx1) / 2
                bx0, bx1 = mid - S(3), mid + S(3)
            n_live = self.live.get(bkey, 0) if bkey else 0
            lbl = bname + (f"  ● {n_live} live" if n_live else "")
            label_w = len(lbl) * S(6.2) + S(8)
            inside = (bx1 - bx0) >= label_w
            need_end = bx1 if inside else bx1 + label_w
            lane = next((j for j, end in enumerate(lanes) if end < bx0 - S(4)), None)
            if lane is None:
                lanes.append(0)
                lane = len(lanes) - 1
            lanes[lane] = need_end
            y = top + lane * lane_h
            on = i == self.selected or i == self.hover
            if bcol == "rainbow":
                steps = ["#ff0000", "#ff7f00", "#ffff00", "#00ff00", "#0000ff", "#8b00ff"]
                sw = (bx1 - bx0) / len(steps)
                for k, sc in enumerate(reversed(steps)):
                    c.create_rectangle(bx0 + k * sw, y, bx0 + (k + 1) * sw, y + lane_h - S(6), fill=sc, outline="")
                fill_col = "#ffffff"
            else:
                fill_col = bcol
                c.create_rectangle(bx0, y, bx1, y + lane_h - S(6), fill=fade(bcol, 0.9 if on else 0.55),
                                   outline="white" if on else "")
            if n_live:
                pr = S(3) + S(2) * T.pulse(t + i, 1.0)
                c.create_oval(bx0 - pr - S(6), y + S(8) - pr, bx0 - S(6) + pr, y + S(8) + pr, fill="#69db7c",
                              outline="")
            tx = bx0 + S(4) if inside else bx1 + S(4)
            fg = "#0a0f1c" if inside else ("#69db7c" if n_live else (TEXT if on else fade(fill_col, 0.9)))
            c.create_text(tx, y + (lane_h - S(6)) / 2, anchor="w", text=lbl, fill=fg,
                          font=(T.FONT, 8, "bold" if on else "normal"))
            self.boxes.append((bx0 - S(10), y, max(bx1, tx + label_w), y + lane_h - S(6), i))
        # ---------------- info footer
        fy = top + max(1, len(lanes)) * lane_h + S(16)
        c.create_text(x0, fy, anchor="nw", fill=TEXT, font=(T.FONT, 10), width=x1 - x0,
                      text=self._footer(self.selected))

    def _footer(self, i):
        name, flo, fhi, col, lesson, live = BANDS[i]
        title = self.app.lesson_title(lesson)
        hear = {"wifi24": "Your WiFi card hears this ✓", "wifi5": "Your WiFi card hears this (if dual-band) ✓",
                "wifi6": "Needs a Wi-Fi 6E card", "ble": "Your Bluetooth adapter hears this ✓",
                "sdr": "Needs an RTL-SDR (see Lab)", "lora": "Needs a LoRa board or SDR (see Lab)",
                "adsb": "Needs an RTL-SDR + dump1090 (see Lab)"}.get(live, "Not receivable with PC radios")
        return (f"{name}  ·  wavelength {human_length(wavelength_m(fhi))} – {human_length(wavelength_m(flo))}"
                f"  ·  {hear}\nLesson: '{title}' - click the band again to open it.")

    def _hit(self, x, y):
        for (bx0, by0, bx1, by1, i) in self.boxes:
            if bx0 <= x <= bx1 and by0 <= y <= by1:
                return i
        return None

    def _click(self, e):
        self._drag_x = e.x
        i = self._hit(e.x, e.y)
        if i is not None:
            if i == self.selected:
                self.app.open_lesson(BANDS[i][4])
            self.selected = i

    def _motion(self, e):
        self.hover = self._hit(e.x, e.y)

    def _drag(self, e):
        if self._drag_x is None:
            return
        w = self.c.winfo_width()
        d = (e.x - self._drag_x) / max(1, w - S(40)) * (self.hi - self.lo)
        self.lo, self.hi = self.lo - d, self.hi - d
        self._drag_x = e.x

    def _wheel(self, e):
        self._zoom(e.x, 0.8 if e.delta > 0 else 1.25)

    def _zoom(self, x, factor):
        w = self.c.winfo_width()
        f = (x - S(20)) / max(1, w - S(40))
        center = self.lo + f * (self.hi - self.lo)
        span = max(0.4, min(14, (self.hi - self.lo) * factor))
        self.lo, self.hi = center - f * span, center + (1 - f) * span

    def _reset(self):
        self.lo, self.hi = 5.0, 16.0
