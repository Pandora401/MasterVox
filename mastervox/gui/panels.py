"""Side panels: device list, details, event feed, lessons, hardware lab."""
from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import ttk

from ..lessons import FIELD_HELP, LESSONS
from ..models import KINDS
from ..rf import (ble_random_subtype, estimate_distance, mac_is_local, signal_quality)
from . import theme as T
from .theme import ACCENT, BG, DIM, GRADE_COLORS, KIND_COLORS, LEVEL_COLORS, PANEL, PANEL2, S, TEXT


def _bars(rssi):
    if rssi is None:
        return "  ·"
    n = 4 if rssi >= -55 else 3 if rssi >= -67 else 2 if rssi >= -78 else 1
    return f"{int(rssi):>4} " + "▮" * n + "▯" * (4 - n)


# =====================================================================
class DeviceList:
    FILTERS = ["All", "WiFi", "Bluetooth", "LAN", "SDR/LoRa/ADS-B"]

    def __init__(self, parent, app):
        self.app = app
        self.frame = ttk.Frame(parent)
        top = ttk.Frame(self.frame)
        top.pack(fill="x", padx=S(6), pady=(S(6), S(2)))
        ttk.Label(top, text="Devices", style="H.TLabel").pack(side="left")
        self.count = ttk.Label(top, text="", style="Dim.TLabel")
        self.count.pack(side="left", padx=S(8))
        self.filter = tk.StringVar(value="All")
        cb = ttk.Combobox(top, textvariable=self.filter, values=self.FILTERS, width=14, state="readonly")
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: app.refresh_now())
        srow = ttk.Frame(self.frame)
        srow.pack(fill="x", padx=S(6), pady=S(2))
        ttk.Label(srow, text="🔍", style="Dim.TLabel").pack(side="left")
        self.search = tk.StringVar()
        ent = ttk.Entry(srow, textvariable=self.search)
        ent.pack(side="left", fill="x", expand=True, padx=(S(4), 0))
        self.search.trace_add("write", lambda *a: app.refresh_now())
        cols = ("sig", "name", "type", "info")
        body = ttk.Frame(self.frame)
        body.pack(fill="both", expand=True, padx=S(6), pady=S(4))
        self.tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="browse")
        for col, txt, wdt, anchor in (("sig", "Signal", 80, "w"), ("name", "Name", 150, "w"),
                                      ("type", "Type", 90, "w"), ("info", "Info", 150, "w")):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=S(wdt), anchor=anchor, stretch=col in ("name", "info"))
        sb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for kind, col in KIND_COLORS.items():
            self.tree.tag_configure(kind, foreground=col)
        self.tree.tag_configure("alert", foreground="#ff6b6b")
        self.tree.tag_configure("connected", background="#13324a")
        self.tree.tag_configure("demo", foreground=DIM)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self._suppress = False

    def visible(self, d) -> bool:
        f = self.filter.get()
        if f == "WiFi" and d.kind != "wifi":
            return False
        if f == "Bluetooth" and d.kind not in ("ble", "bt"):
            return False
        if f == "LAN" and d.kind != "lan":
            return False
        if f.startswith("SDR") and d.kind not in ("sdr", "lora", "adsb"):
            return False
        q = self.search.get().strip().lower()
        if q:
            hay = f"{d.name} {d.uid} {d.vendor} {d.category} {d.props.get('security', '')} {' '.join(d.tags)}".lower()
            return q in hay
        return True

    def update(self, devices):
        vis = [d for d in devices if self.visible(d)]
        vis.sort(key=lambda d: (not d.connected, d.rssi is None, -(d.rssi or -999)))
        want = {f"{d.kind}|{d.uid}": d for d in vis}
        existing = set(self.tree.get_children())
        for iid in existing - set(want):
            self.tree.delete(iid)
        for idx, (iid, d) in enumerate(want.items()):
            if d.kind == "wifi":
                info = f"ch {d.props.get('channel')} · {d.props.get('security', '')}"
            elif d.kind in ("ble", "bt"):
                info = " · ".join(x for x in (d.vendor, d.category) if x and x != "unknown")
            elif d.kind == "lan":
                info = d.props.get("ip", "") + (f" · {d.vendor}" if d.vendor else "")
            else:
                info = d.category
            tags = [d.kind]
            if d.connected:
                tags.append("connected")
            if d.props.get("grade") == "F" or "tracker" in d.tags:
                tags.append("alert")
            if d.simulated:
                tags.append("demo")
            vals = (_bars(d.rssi), ("★ " if d.connected else "") + d.label, KINDS.get(d.kind, d.kind), info)
            if iid in existing:
                self.tree.item(iid, values=vals, tags=tags)
                if self.tree.index(iid) != idx:
                    self.tree.move(iid, "", idx)
            else:
                self.tree.insert("", idx, iid=iid, values=vals, tags=tags)
        self.count.configure(text=f"{len(vis)} shown")
        sel = self.app.selected
        if sel:
            iid = f"{sel[0]}|{sel[1]}"
            if iid in want and self.tree.selection() != (iid,):
                self._suppress = True
                self.tree.selection_set(iid)
                self._suppress = False

    def _on_select(self, _e):
        if self._suppress:
            return
        sel = self.tree.selection()
        if sel:
            kind, uid = sel[0].split("|", 1)
            self.app.select((kind, uid), from_list=True)


# =====================================================================
class DetailsPanel:
    def __init__(self, parent, app):
        self.app = app
        self.frame = ttk.Frame(parent)
        self.spark = tk.Canvas(self.frame, height=S(70), bg=PANEL2, highlightthickness=0)
        self.spark.pack(fill="x", padx=S(6), pady=(S(6), S(2)))
        body = ttk.Frame(self.frame)
        body.pack(fill="both", expand=True, padx=S(6), pady=S(4))
        self.text = tk.Text(body, bg=PANEL, fg=TEXT, wrap="word", relief="flat", borderwidth=0,
                            font=(T.FONT, 9), padx=S(6), pady=S(4), cursor="arrow", height=10)
        sb = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        t = self.text
        t.tag_configure("title", font=(T.FONT, 13, "bold"), foreground=ACCENT, spacing3=S(2))
        t.tag_configure("k", font=(T.FONT, 9, "bold"), foreground=TEXT)
        t.tag_configure("v", foreground=TEXT)
        t.tag_configure("help", foreground=DIM, font=(T.FONT, 8), lmargin1=S(14), lmargin2=S(14), spacing3=S(3))
        t.tag_configure("pill", foreground="#0a0f1c", background=ACCENT, font=(T.FONT, 8, "bold"))
        t.tag_configure("fact", foreground="#a5d8ff", lmargin1=S(6), lmargin2=S(16))
        t.tag_configure("link", foreground="#74c0fc", underline=True)
        t.tag_configure("h", font=(T.FONT, 10, "bold"), foreground=ACCENT, spacing1=S(6))
        for g, col in GRADE_COLORS.items():
            t.tag_configure(f"g{g}", foreground="#0a0f1c", background=col, font=(T.FONT, 9, "bold"))
        t.tag_bind("link", "<Enter>", lambda e: t.configure(cursor="hand2"))
        t.tag_bind("link", "<Leave>", lambda e: t.configure(cursor="arrow"))
        self._links = {}
        self._last = None
        self._yview = 0.0
        self.show(None)

    def _link(self, label, lesson):
        tag = f"lnk{len(self._links)}"
        self._links[tag] = lesson
        self.text.insert("end", label, ("link", tag))
        self.text.tag_bind(tag, "<Button-1>", lambda e, l=lesson: self.app.open_lesson(l))

    def _row(self, key, value, help_key=None, extra_tags=()):
        if value in (None, "", [], {}):
            return
        self.text.insert("end", f"{key}: ", "k")
        self.text.insert("end", f"{value}\n", ("v",) + tuple(extra_tags))
        h = FIELD_HELP.get(help_key or "")
        if h:
            self.text.insert("end", h + "\n", "help")

    def show(self, d):
        t = self.text
        same = self._last == (d.key if d else None)
        y = t.yview()[0] if same else 0.0
        t.configure(state="normal")
        t.delete("1.0", "end")
        self._links.clear()
        self._last = d.key if d else None
        if d is None:
            t.insert("end", "Select a device\n", "title")
            t.insert("end", "Click anything on the Radar or Channels view, or in the device list, to "
                            "see what it is and what every field means.\n\n", "v")
            self._link("→ Start here: what am I looking at?", "start")
            t.configure(state="disabled")
            self._spark(None)
            return
        p = d.props
        t.insert("end", f"{d.label}\n", "title")
        t.insert("end", f" {KINDS.get(d.kind, d.kind)} ", "pill")
        if d.connected:
            t.insert("end", "  ★ connected to you", "k")
        if d.simulated:
            t.insert("end", "  (DEMO)", "help")
        t.insert("end", "\n\n")
        q, qhelp = signal_quality(d.rssi)
        dist = estimate_distance(d.rssi, d.kind, p.get("freq_mhz"), p.get("tx_power"))
        if d.rssi is not None:
            self.text.insert("end", "Signal: ", "k")
            self.text.insert("end", f"{d.rssi:.0f} dBm  ·  {q}  ·  ≈{dist:.1f} m away (rough)\n", "v")
            self.text.insert("end", qhelp + "  ", "help")
            self._link("why only rough?", "distance")
            self.text.insert("end", "\n", "help")
        if d.kind == "wifi":
            self._row("SSID", p.get("ssid"), "ssid")
            local = " · randomised/virtual MAC" if mac_is_local(d.uid) else ""
            src = p.get("vendor_source")
            maker = f"  ({d.vendor}, per {src})" if d.vendor and src else ""
            self._row("BSSID", f"{d.uid}{maker}{local}", "bssid")
            self._row("Channel", f"{p.get('channel')}  ·  {p.get('band')}  ·  {p.get('width', 20)} MHz wide"
                                 + ("  ·  DFS" if "dfs" in d.tags else ""), "channel")
            self._row("Standard", p.get("standard"), "standard")
            t.insert("end", "Security: ", "k")
            g = p.get("grade", "?")
            t.insert("end", f" {g} ", f"g{g}")
            t.insert("end", f"  {p.get('security')}\n", "v")
            t.insert("end", FIELD_HELP["security"] + " ", "help")
            self._link("WiFi security lesson", "wifisec")
            t.insert("end", "\n")
            self._row("Cipher", p.get("cipher"), "cipher")
            self._row("Key management", p.get("akm"), "akm")
            pmf = p.get("pmf")
            if pmf:
                self._row("PMF (802.11w)", {"required": "required ✓", "capable": "supported",
                                            "no": "not supported ✗"}.get(pmf, pmf), "pmf")
            if p.get("wps"):
                self._row("WPS", "enabled", "wps")
            self._row("Device (via WPS)", p.get("wps_device"), "wps_device")
            if p.get("stations") is not None:
                self._row("Clients", f"{p['stations']} connected · channel {p.get('utilization', '?')}% busy",
                          "stations")
            self._row("Beacon interval", f"{p['beacon_ms']} ms" if p.get("beacon_ms") else None, "beacon_ms")
            self._row("Country", p.get("country"), "country")
            self._row("Chipset hint", p.get("chipset"), "chipset")
            if p.get("ie_count"):
                self._row("Beacon contents", f"{p['ie_count']} information elements, {p['ie_bytes']} bytes", "ie_count")
            self._row("Type", d.category)
            self._row("Note", p.get("note"))
            self._row("Source", p.get("backend"))
        elif d.kind in ("ble", "bt"):
            at = p.get("address_type")
            addr = d.uid
            if at == "random" or ("randomized" in d.tags and at != "public"):
                addr += f"  ·  random: {ble_random_subtype(d.uid)}"
            self._row("Address", addr, "address_type")
            self._row("Maker", d.vendor)
            self._row("Looks like", d.category)
            self._row("Transport", p.get("transport"), "transport")
            self._row("TX power", f"{p['tx_power']} dBm" if p.get("tx_power") is not None else None, "tx_power")
            self._row("Services", ", ".join(p.get("services", [])), "services")
            self._row("Connectable", {True: "yes", False: "no (broadcast only)"}.get(p.get("connectable")),
                      "connectable")
            if p.get("raw_mfg"):
                self._row("Raw manufacturer data", "  ".join(f"{k}: {v[:40]}" for k, v in p["raw_mfg"].items()))
            facts = p.get("facts", [])
            if facts:
                t.insert("end", "What the advertisement says\n", "h")
                for f in facts:
                    t.insert("end", f"• {f}\n", "fact")
            if d.kind == "ble":
                age = time.time() - d.first_seen
                t.insert("end", f"\nHeard {d.seen_count} advertisements in {age:.0f} s "
                                f"(≈{d.seen_count / max(age, 1):.1f}/s).\n", "help")
        elif d.kind == "lan":
            self._row("IP", p.get("ip"), "ip")
            self._row("MAC", d.uid + ("  · randomised" if "randomized" in d.tags else ""), "bssid")
            self._row("Maker", d.vendor or "(download vendor DB in Lab)")
            self._row("Role", "your router / default gateway" if p.get("gateway") else "device on your network")
        else:
            for k, v in p.items():
                if isinstance(v, (str, int, float)) and v != "":
                    self._row(k, v, k)
        lessons = {"wifi": [("How WiFi works", "wifi"), ("Channels", "channels")],
                   "ble": [("Bluetooth basics", "bluetooth"), ("Privacy addresses", "bleprivacy"),
                           ("Beacons & trackers", "beacons"), ("Continuity", "continuity")],
                   "bt": [("Bluetooth basics", "bluetooth")], "lan": [("MAC addresses", "mac"), ("Traffic", "traffic")],
                   "sdr": [("SDR", "sdr")], "lora": [("LoRa", "lora")], "adsb": [("ADS-B", "adsb")]}.get(d.kind, [])
        if lessons:
            t.insert("end", "\nLearn more: ", "h")
            for i, (label, key) in enumerate(lessons):
                if i:
                    t.insert("end", "  ·  ")
                self._link(label, key)
        t.insert("end", "\n\nFirst seen " + time.strftime("%H:%M:%S", time.localtime(d.first_seen)) +
                 "  ·  last " + time.strftime("%H:%M:%S", time.localtime(d.last_seen)), "help")
        t.configure(state="disabled")
        if same:
            t.yview_moveto(y)
        self._spark(d)

    def _spark(self, d):
        c = self.spark
        c.delete("all")
        w, h = c.winfo_width() or S(300), c.winfo_height() or S(70)
        c.create_text(S(6), S(4), anchor="nw", fill=DIM, font=(T.FONT, 8),
                      text="Signal over time (watch it change as you or others move)")
        if not d or len(d.history) < 2:
            c.create_text(w / 2, h / 2 + S(6), text="(no history yet)", fill=DIM, font=(T.FONT, 8))
            return
        pts = list(d.history)
        t1 = pts[-1][0]
        t0 = max(pts[0][0], t1 - 180)
        lo, hi = -100.0, -20.0
        coords = []
        for tt, v in pts:
            if tt < t0:
                continue
            x = S(4) + (tt - t0) / max(1, t1 - t0) * (w - S(8))
            y = h - S(4) - (v - lo) / (hi - lo) * (h - S(20))
            coords += [x, y]
        for ref in (-50, -67, -80):
            y = h - S(4) - (ref - lo) / (hi - lo) * (h - S(20))
            c.create_line(0, y, w, y, fill=T.GRID, dash=(2, 4))
            c.create_text(w - S(4), y, text=str(ref), anchor="e", fill=DIM, font=(T.FONT, 7))
        if len(coords) >= 4:
            col = KIND_COLORS.get(d.kind, ACCENT)
            c.create_line(*coords, fill=col, width=S(2))
            c.create_oval(coords[-2] - 3, coords[-1] - 3, coords[-2] + 3, coords[-1] + 3, fill=col, outline="")


# =====================================================================
class EventFeed:
    def __init__(self, parent, app):
        self.app = app
        self.frame = ttk.Frame(parent)
        hdr = ttk.Frame(self.frame)
        hdr.pack(fill="x", padx=S(6), pady=(S(4), 0))
        ttk.Label(hdr, text="Insights & events", style="H.TLabel").pack(side="left")
        ttk.Label(hdr, text="  click a → link to open its lesson", style="Dim.TLabel").pack(side="left")
        self.text = tk.Text(self.frame, height=6, bg=PANEL, fg=TEXT, relief="flat", wrap="word",
                            font=(T.FONT, 9), padx=S(8), pady=S(4), cursor="arrow")
        self.text.pack(fill="both", expand=True, padx=S(6), pady=S(4))
        for lvl, col in LEVEL_COLORS.items():
            self.text.tag_configure(lvl, foreground=col)
        self.text.tag_configure("time", foreground=DIM)
        self.text.tag_configure("link", foreground="#74c0fc", underline=True)
        self.seq = 0
        self.n = 0
        self.text.configure(state="disabled")

    def poll(self, store):
        self.seq, evs = store.events_since(self.seq)
        if not evs:
            return
        t = self.text
        t.configure(state="normal")
        icons = {"info": "•", "good": "✓", "warn": "⚠", "alert": "⛔", "learn": "💡"}
        for e in evs:
            t.insert("end", time.strftime("%H:%M:%S ", time.localtime(e.t)), "time")
            t.insert("end", f"{icons.get(e.level, '•')} {e.text}", e.level)
            if e.lesson:
                tag = f"ev{self.n}"
                self.n += 1
                t.insert("end", "  → learn", ("link", tag))
                t.tag_bind(tag, "<Button-1>", lambda ev, l=e.lesson: self.app.open_lesson(l))
            t.insert("end", "\n")
        lines = int(t.index("end-1c").split(".")[0])
        if lines > 400:
            t.delete("1.0", f"{lines - 400}.0")
        t.see("end")
        t.configure(state="disabled")


# =====================================================================
class LessonsView:
    title = "Lessons"
    ORDER = ["start", "rf", "spectrum", "dbm", "distance", "wifi", "channels", "wifisec", "bluetooth",
             "bleprivacy", "beacons", "continuity", "mac", "traffic", "lora", "lifi", "sdr", "adsb",
             "zigbee", "nfc", "uwb", "gnss", "cellular", "ethics"]

    def __init__(self, parent, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=BG)
        self.keys = [k for k in self.ORDER if k in LESSONS] + [k for k in LESSONS if k not in self.ORDER]
        self.lb = tk.Listbox(self.frame, bg=PANEL, fg=TEXT, selectbackground="#1c3d5a", relief="flat",
                             highlightthickness=0, font=(T.FONT, 10), activestyle="none", width=36,
                             exportselection=False)
        for k in self.keys:
            self.lb.insert("end", "  " + LESSONS[k][0])
        self.lb.pack(side="left", fill="y", padx=(S(6), 0), pady=S(6))
        self.lb.bind("<<ListboxSelect>>", lambda e: self._sel())
        self.text = tk.Text(self.frame, bg=PANEL2, fg=TEXT, wrap="word", relief="flat", padx=S(18), pady=S(12),
                            font=(T.FONT, 11), spacing1=S(2), spacing3=S(4))
        sb = ttk.Scrollbar(self.frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True, padx=(S(6), 0), pady=S(6))
        sb.pack(side="left", fill="y", pady=S(6))
        t = self.text
        t.tag_configure("title", font=(T.FONT, 18, "bold"), foreground=ACCENT, spacing3=S(10))
        t.tag_configure("h", font=(T.FONT, 13, "bold"), foreground="#74c0fc", spacing1=S(10))
        t.tag_configure("b", lmargin1=S(16), lmargin2=S(30))
        t.tag_configure("tip", foreground="#69db7c", lmargin1=S(10), lmargin2=S(10))
        t.tag_configure("warn", foreground="#ffa94d", lmargin1=S(10), lmargin2=S(10))
        t.tag_configure("code", font=(T.MONO, 11), foreground="#ffd43b", lmargin1=S(30))
        self.show("start")

    def _sel(self):
        s = self.lb.curselection()
        if s:
            self.show(self.keys[s[0]], from_list=True)

    def show(self, key, from_list=False):
        if key not in LESSONS:
            return
        title, body = LESSONS[key]
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", title + "\n", "title")
        for line in body.splitlines():
            if line.startswith("# "):
                t.insert("end", line[2:] + "\n", "h")
            elif line.startswith("- "):
                t.insert("end", "•  " + line[2:] + "\n", "b")
            elif line.startswith("> "):
                t.insert("end", "💡 " + line[2:] + "\n", "tip")
            elif line.startswith("! "):
                t.insert("end", "⚠ " + line[2:] + "\n", "warn")
            elif line.startswith("  "):
                t.insert("end", line.strip() + "\n", "code")
            else:
                t.insert("end", line + "\n")
        t.configure(state="disabled")
        if not from_list:
            i = self.keys.index(key)
            self.lb.selection_clear(0, "end")
            self.lb.selection_set(i)
            self.lb.see(i)

    def tick(self, t, dt):
        pass

    def set_data(self, devices, traffic):
        pass


# =====================================================================
class LabView:
    title = "Hardware Lab"

    def __init__(self, parent, app, modules):
        self.app = app
        self.modules = modules
        self.frame = tk.Frame(parent, bg=BG)
        left = tk.Frame(self.frame, bg=BG)
        left.pack(side="left", fill="y", padx=S(6), pady=S(6))
        tk.Label(left, text="Beyond WiFi & Bluetooth", bg=BG, fg=ACCENT, font=(T.FONT, 11, "bold")).pack(anchor="w")
        self.lb = tk.Listbox(left, bg=PANEL, fg=TEXT, selectbackground="#1c3d5a", relief="flat",
                             highlightthickness=0, font=(T.FONT, 10), activestyle="none", width=30,
                             exportselection=False)
        self.lb.pack(fill="y", expand=True, pady=(S(4), 0))
        self.lb.bind("<<ListboxSelect>>", lambda e: self._sel())
        right = ttk.Frame(self.frame)
        right.pack(side="left", fill="both", expand=True, padx=S(6), pady=S(6))
        self.title_l = ttk.Label(right, text="", style="H.TLabel")
        self.title_l.pack(anchor="w", padx=S(10), pady=(S(8), 0))
        self.meta = ttk.Label(right, text="", style="Dim.TLabel", justify="left")
        self.meta.pack(anchor="w", padx=S(10))
        self.summary = ttk.Label(right, text="", wraplength=S(640), justify="left")
        self.summary.pack(anchor="w", padx=S(10), pady=S(8))
        self.status = ttk.Label(right, text="", wraplength=S(640), justify="left")
        self.status.pack(anchor="w", padx=S(10))
        row = ttk.Frame(right)
        row.pack(anchor="w", padx=S(10), pady=S(8))
        self.opt_label = ttk.Label(row, text="")
        self.opt_label.pack(side="left")
        self.opt = tk.StringVar()
        self.opt_cb = ttk.Combobox(row, textvariable=self.opt, width=44)
        self.opt_cb.pack(side="left", padx=S(6))
        self.start_b = ttk.Button(row, text="▶ Start", style="Accent.TButton", command=self._start)
        self.start_b.pack(side="left", padx=S(4))
        self.stop_b = ttk.Button(row, text="■ Stop", command=self._stop)
        self.stop_b.pack(side="left", padx=S(4))
        self.redetect_b = ttk.Button(row, text="↻ Detect", command=self._detect_all)
        self.redetect_b.pack(side="left", padx=S(4))
        self.lesson_b = ttk.Button(row, text="📖 Lesson", command=self._lesson)
        self.lesson_b.pack(side="left", padx=S(4))
        self.log = tk.Text(right, bg=PANEL2, fg=TEXT, relief="flat", font=(T.MONO, 9), height=12,
                           padx=S(8), pady=S(6))
        self.log.pack(fill="both", expand=True, padx=S(10), pady=(0, S(10)))
        self.detected: dict[str, tuple[bool, str]] = {}
        self.cur = 0
        self._log_len = -1
        self._fill_list()
        self._detect_all()
        self.lb.selection_set(0)
        self._sel()

    def _fill_list(self):
        sel = self.lb.curselection()
        self.lb.delete(0, "end")
        for m in self.modules:
            ok = self.detected.get(m.key, (None, ""))[0]
            mark = "▶" if m.running else ("✓" if ok else ("ℹ" if not m.runnable else "✗"))
            self.lb.insert("end", f"  {mark}  {m.title}")
        if sel:
            self.lb.selection_set(sel[0])

    def _detect_all(self):
        def work():
            for m in self.modules:
                try:
                    self.detected[m.key] = m.detect()
                except Exception as e:
                    self.detected[m.key] = (False, f"detect failed: {e}")
        threading.Thread(target=work, daemon=True).start()

    def _sel(self):
        s = self.lb.curselection()
        if s:
            self.cur = s[0]
            self._log_len = -1
            self.refresh(force=True)

    def refresh(self, force=False):
        m = self.modules[self.cur]
        self.title_l.configure(text=m.title)
        self.meta.configure(text=f"Band: {m.band}\nHardware: {m.hardware}\nCost: {m.cost}")
        self.summary.configure(text=m.summary)
        ok, msg = self.detected.get(m.key, (None, "detecting..."))
        self.status.configure(text=("✓ " if ok else "• ") + msg,
                              foreground="#69db7c" if ok else ("#ffa94d" if m.runnable else DIM))
        if force:
            opts = list(m.options.items())
            if opts:
                name, values = opts[0]
                self.opt_label.configure(text=name.capitalize() + ":")
                self.opt_cb.configure(values=values, state="normal")
                self.opt.set(values[0])
            else:
                self.opt_label.configure(text="")
                self.opt_cb.configure(values=[], state="disabled")
                self.opt.set("")
        self.start_b.configure(state="normal" if m.runnable and not m.running else "disabled")
        self.stop_b.configure(state="normal" if m.running else "disabled")
        if len(m.log_lines) != self._log_len or force:
            self._log_len = len(m.log_lines)
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.insert("end", "\n".join(m.log_lines) or "(output appears here when running)")
            self.log.see("end")
            self.log.configure(state="disabled")
        self._fill_list()

    def _start(self):
        m = self.modules[self.cur]
        opts = {}
        if m.options:
            opts[list(m.options)[0]] = self.opt.get()
        m.start(self.app.store, opts)
        self.refresh()

    def _stop(self):
        self.modules[self.cur].stop()
        self.refresh()

    def _lesson(self):
        m = self.modules[self.cur]
        if m.lesson:
            self.app.open_lesson(m.lesson)

    def tick(self, t, dt):
        pass

    def set_data(self, devices, traffic):
        self.refresh()
