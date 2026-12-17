"""Main window: wires scanners, views and panels together."""
from __future__ import annotations

import json
import os
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .. import APP_NAME, __version__
from ..hardware import all_modules
from ..insights import InsightEngine
from ..lessons import LESSONS
from ..models import DeviceStore
from ..scanners.bluetooth import BleScanner, PairedBtScanner
from ..scanners.demo import DemoScanner
from ..scanners.network import LanScanner, TrafficScanner, local_ip, ping_sweep
from ..scanners.wifi import WifiScanner
from . import theme as T
from .channels import ChannelView
from .flow import FlowView
from .panels import DetailsPanel, DeviceList, EventFeed, LabView, LessonsView
from .radar import RadarView
from .spectrum import SpectrumView

STATUS_COLORS = {"ok": "#69db7c", "scanning": "#69db7c", "blocked": "#ffa94d", "missing": "#ff8787",
                 "error": "#ff6b6b", "off": T.DIM}
SOURCES = [("wifi", "WiFi"), ("ble", "BLE"), ("bt", "Paired BT"), ("lan", "LAN"), ("traffic", "Traffic")]


class App:
    FRAME_MS = 33

    def __init__(self, demo: bool = False):
        if sys.platform.startswith("win"):
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
        self.root = tk.Tk()
        T.init(self.root)
        self.root.title(f"{APP_NAME} {__version__} - RF learning & recon")
        self.root.geometry(f"{T.S(1400)}x{T.S(860)}")
        self.root.minsize(T.S(1000), T.S(640))
        self.store = DeviceStore()
        self.insights = InsightEngine(self.store)
        self.selected = None
        self.devices = []
        self.paused = False
        self.modules = all_modules()
        self.scanners = [WifiScanner(self.store), BleScanner(self.store), PairedBtScanner(self.store),
                         LanScanner(self.store), TrafficScanner(self.store)]
        self.demo = None
        self.demo_var = tk.BooleanVar(value=demo)
        self._banner_dismissed = False
        self._build()
        for s in self.scanners:
            s.start()
        if demo:
            self.toggle_demo()
        self.store.log("learn", "Welcome! Everything here is passive listening. Start with the Lessons tab "
                                "or click anything on the radar.", "start")
        self._t_last = time.time()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(200, self._refresh)
        self.root.after(self.FRAME_MS, self._frame)

    # ================================================================ layout
    def _build(self):
        r = self.root
        top = ttk.Frame(r, style="Bg.TFrame")
        top.pack(fill="x", padx=T.S(10), pady=(T.S(8), T.S(4)))
        ttk.Label(top, text="📡 MasterVox", style="Title.TLabel").pack(side="left")
        self.status_frame = ttk.Frame(top, style="Bg.TFrame")
        self.status_frame.pack(side="left", padx=T.S(18))
        self.status_labels = {}
        for key, label in SOURCES:
            l = tk.Label(self.status_frame, text=f"● {label}", bg=T.BG, fg=T.DIM, font=(T.FONT, 9))
            l.pack(side="left", padx=T.S(6))
            self.status_labels[key] = l
            l.bind("<Enter>", lambda e, k=key: self._status_tip(k))
            l.bind("<Leave>", lambda e: self.tip_var.set(""))
        ttk.Button(top, text="⤓ Export", command=self.export).pack(side="right", padx=T.S(3))
        self.pause_b = ttk.Button(top, text="⏸ Pause", command=self.toggle_pause)
        self.pause_b.pack(side="right", padx=T.S(3))
        ttk.Button(top, text="🔎 Ping-sweep LAN", command=self.ping_sweep).pack(side="right", padx=T.S(3))
        ttk.Checkbutton(top, text="Demo devices", variable=self.demo_var,
                        command=self.toggle_demo).pack(side="right", padx=T.S(8))
        self.tip_var = tk.StringVar()
        tk.Label(r, textvariable=self.tip_var, bg=T.BG, fg=T.DIM, font=(T.FONT, 8), anchor="w").pack(
            fill="x", padx=T.S(14))

        # banner for permission problems
        self.banner = ttk.Frame(r, style="Banner.TFrame")
        self.banner_msg = ttk.Label(self.banner, text="", style="Banner.TLabel", wraplength=T.S(900), justify="left")
        self.banner_msg.pack(side="left", padx=T.S(10), pady=T.S(6))
        ttk.Button(self.banner, text="✕", width=3, command=self._dismiss_banner).pack(side="right", padx=T.S(4))
        ttk.Button(self.banner, text="Use demo data", command=lambda: (self.demo_var.set(True),
                                                                       self.toggle_demo())).pack(side="right")
        self.banner_btn = ttk.Button(self.banner, text="Open Location settings", style="Accent.TButton",
                                     command=self._open_location)
        self.banner_btn.pack(side="right", padx=T.S(6))

        main = self.main_pane = ttk.PanedWindow(r, orient="vertical")
        main.pack(fill="both", expand=True, padx=T.S(8), pady=T.S(4))
        upper = ttk.PanedWindow(main, orient="horizontal")
        main.add(upper, weight=5)
        self.nb = ttk.Notebook(upper)
        upper.add(self.nb, weight=3)
        self.radar = RadarView(self.nb, self)
        self.channels = ChannelView(self.nb, self)
        self.flow = FlowView(self.nb, self)
        self.spectrum = SpectrumView(self.nb, self)
        self.lessons = LessonsView(self.nb, self)
        self.lab = LabView(self.nb, self, self.modules)
        self.views = [self.radar, self.channels, self.flow, self.spectrum, self.lab, self.lessons]
        icons = ["◎ ", "▤ ", "⇄ ", "〰 ", "🔧 ", "📖 "]
        for v, ic in zip(self.views, icons):
            self.nb.add(v.frame, text=ic + v.title)
        side = ttk.PanedWindow(upper, orient="vertical")
        upper.add(side, weight=2)
        self.devlist = DeviceList(side, self)
        side.add(self.devlist.frame, weight=3)
        self.details = DetailsPanel(side, self)
        side.add(self.details.frame, weight=4)
        self.feed = EventFeed(main, self)
        main.add(self.feed.frame, weight=1)

    # ================================================================ API for views
    def visible(self, d) -> bool:
        return self.devlist.visible(d)

    def select(self, key, from_list=False):
        self.selected = key
        d = next((x for x in self.devices if x.key == key), None)
        self.details.show(d)
        if not from_list:
            self.devlist.update(self.devices)

    def open_lesson(self, key):
        if key in LESSONS:
            self.lessons.show(key)
            self.nb.select(self.lessons.frame)

    def lesson_title(self, key):
        return LESSONS.get(key, ("?", ""))[0]

    def refresh_now(self):
        self.devlist.update(self.devices)

    # ================================================================ loops
    def _frame(self):
        now = time.time()
        dt = min(0.1, now - self._t_last)
        self._t_last = now
        try:
            view = self.views[self.nb.index("current")]
            view.tick(now, dt)
        except tk.TclError:
            pass
        except Exception:
            if not getattr(self, "_frame_err", False):   # report once, keep animating
                self._frame_err = True
                import traceback
                traceback.print_exc()
        finally:
            self.root.after(self.FRAME_MS, self._frame)

    def _refresh(self):
        try:
            if not self.paused:
                self.store.prune()
                self.devices = self.store.snapshot()
                traffic = self.store.traffic_copy()
                self.insights.update(self.devices, traffic)
                for v in self.views:
                    v.set_data(self.devices, traffic)
                self.devlist.update(self.devices)
                if self.selected:
                    d = next((x for x in self.devices if x.key == self.selected), None)
                    if d:
                        self.details.show(d)
            self.feed.poll(self.store)
            self._update_status()
        finally:
            self.root.after(1000, self._refresh)

    def _update_status(self):
        st = self.store.status_copy()
        counts = {}
        for d in self.devices:
            counts[d.kind] = counts.get(d.kind, 0) + 1
        for key, label in SOURCES:
            state, msg = st.get(key, ("off", "starting..."))
            n = counts.get(key)
            text = f"● {label}" + (f" {n}" if n else "")
            if key == "traffic":
                tr = self.store.traffic_copy()
                if tr.get("down_bps") is not None:
                    from ..rf import human_rate
                    text = f"● ↓{human_rate(tr['down_bps'])} ↑{human_rate(tr.get('up_bps', 0))}"
            self.status_labels[key].configure(text=text, fg=STATUS_COLORS.get(state, T.DIM))
        wifi_state, wifi_msg = st.get("wifi", ("off", ""))
        ble_state, ble_msg = st.get("ble", ("off", ""))
        msgs = []
        if wifi_state in ("blocked", "missing", "error"):
            msgs.append("WiFi: " + wifi_msg)
        if ble_state in ("blocked", "missing", "error"):
            msgs.append("Bluetooth: " + ble_msg)
        if msgs and not self._banner_dismissed:
            self.banner_msg.configure(text="\n".join(msgs))
            show_loc = sys.platform.startswith("win") and "Location" in wifi_msg
            if show_loc:
                self.banner_btn.pack(side="right", padx=T.S(6))
            else:
                self.banner_btn.pack_forget()
            if not self.banner.winfo_ismapped():
                self.banner.pack(fill="x", padx=T.S(8), pady=T.S(2), before=self.main_pane)
        elif self.banner.winfo_ismapped():
            self.banner.pack_forget()

    def _status_tip(self, key):
        state, msg = self.store.status_copy().get(key, ("off", "not started"))
        self.tip_var.set(f"{key}: {state} - {msg}")

    # ================================================================ actions
    def _dismiss_banner(self):
        self._banner_dismissed = True
        self.banner.pack_forget()

    def _open_location(self):
        try:
            os.startfile("ms-settings:privacy-location")  # type: ignore[attr-defined]
        except Exception as e:
            messagebox.showinfo(APP_NAME, f"Open Settings > Privacy & security > Location manually.\n({e})")

    def toggle_demo(self):
        if self.demo_var.get():
            if not self.demo or not self.demo.is_alive():
                tr = self.store.traffic_copy()
                self.demo = DemoScanner(self.store, fake_traffic=not tr.get("down_bps") and not tr.get("iface"))
                self.demo.start()
                self.store.log("info", "Demo devices ON - a simulated neighbourhood (marked DEMO) is mixed in.",
                               "start")
        else:
            if self.demo:
                self.demo.stop()
                self.demo = None
                self.store.log("info", "Demo devices OFF.")

    def toggle_pause(self):
        self.paused = not self.paused
        for s in self.scanners:
            s.paused = self.paused
        self.pause_b.configure(text="▶ Resume" if self.paused else "⏸ Pause")

    def ping_sweep(self):
        ip = local_ip()
        if not ip:
            messagebox.showwarning(APP_NAME, "No network connection found.")
            return
        cidr = ".".join(ip.split(".")[:3]) + ".0/24"
        if not messagebox.askyesno(
                APP_NAME, f"Ping every address in {cidr}?\n\nThis is ACTIVE scanning: it sends one ping to each "
                          f"of 254 addresses so devices appear in the LAN list. Only do this on a network you own "
                          f"or have permission to test."):
            return
        import threading

        def work():
            self.store.log("info", f"Ping sweep of {cidr} started...", "traffic")
            try:
                alive = ping_sweep(cidr)
                self.store.log("good", f"Ping sweep done: {alive} hosts answered. Devices that ignore ping "
                                       f"still appear if they replied to ARP.", "mac")
            except Exception as e:
                self.store.log("warn", f"Ping sweep failed: {e}")
        threading.Thread(target=work, daemon=True).start()

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile=f"mastervox-{time.strftime('%Y%m%d-%H%M%S')}.json",
                                            filetypes=[("JSON", "*.json")])
        if not path:
            return
        data = {"exported": time.strftime("%Y-%m-%d %H:%M:%S"), "version": __version__,
                "devices": [{"kind": d.kind, "id": d.uid, "name": d.name, "rssi": d.rssi, "vendor": d.vendor,
                             "category": d.category, "connected": d.connected, "simulated": d.simulated,
                             "tags": sorted(d.tags), "first_seen": d.first_seen, "last_seen": d.last_seen,
                             "props": d.props} for d in self.devices],
                "traffic": self.store.traffic_copy()}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, default=str)
        self.store.log("good", f"Exported {len(self.devices)} devices to {path}")

    def close(self):
        for s in self.scanners:
            s.stop()
        if self.demo:
            self.demo.stop()
        for m in self.modules:
            if m.running:
                m.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()
