"""Data Flow view: YOUR traffic animated from PC -> radio link -> router -> internet."""
from __future__ import annotations

import math
import random
import tkinter as tk

from ..rf import human_rate
from . import theme as T
from .theme import ACCENT, BG, DIM, GRID2, KIND_COLORS, S, TEXT, fade


def _rate_for(bps: float) -> float:
    """Packets-per-second to DRAW for a real byte rate (log scale so it stays readable)."""
    if bps < 300:
        return 0.0
    return max(0.4, min(22.0, 2.4 * math.log10(bps / 300)))


class FlowView:
    title = "Data Flow"

    def __init__(self, parent, app):
        self.app = app
        self.frame = tk.Frame(parent, bg=BG)
        self.c = tk.Canvas(self.frame, bg=BG, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Motion>", self._motion)
        self.traffic = {}
        self.endpoints = []
        self.lan = []
        self.bt = []
        self.ap = None
        self.packets = []
        self.acc = {"down": 0.0, "up": 0.0, "bt": 0.0, "lan": 0.0}
        self.layer_idx = 0
        self.layer_t = 0.0
        self.hover_layer = None
        self.layer_boxes = []
        self.ep_pos = []

    # ------------------------------------------------------------- data
    def set_data(self, devices, traffic):
        self.traffic = traffic or {}
        conns = [c for c in self.traffic.get("connections", []) if not c.get("lan")]
        seen, eps = set(), []
        for c in sorted(conns, key=lambda c: (not c["encrypted"], c["proc"])):
            k = (c["proc"], c["rip"])
            if k in seen:
                continue
            seen.add(k)
            eps.append(c)
        # keep it readable: at most 9 endpoints, prefer variety of programs
        procs = {}
        for c in eps:
            procs.setdefault(c["proc"], []).append(c)
        picked = []
        while len(picked) < 9 and any(procs.values()):
            for p in list(procs):
                if procs[p]:
                    picked.append(procs[p].pop(0))
                if len(picked) >= 9:
                    break
        self.endpoints = picked
        self.lan = [d for d in devices if d.kind == "lan" and not d.props.get("gateway")][:8]
        self.bt = [d for d in devices if d.kind == "bt" and d.connected][:3]
        self.ap = next((d for d in devices if d.kind == "wifi" and d.connected), None)

    # ------------------------------------------------------------- geometry
    def _layout(self):
        w, h = self.c.winfo_width(), self.c.winfo_height()
        self.you = (w * 0.12, h * 0.40)
        self.rt = (w * 0.40, h * 0.40)
        self.cloud = (w * 0.62, h * 0.40)
        n = max(1, len(self.endpoints))
        top, bot = h * 0.10, h * 0.66
        self.ep_pos = [(w * 0.80, top + (bot - top) * (i + 0.5) / n) for i in range(len(self.endpoints))]
        self.lan_pos = []
        n_lan = len(self.lan)
        for i in range(n_lan):
            f = (i + 0.5) / n_lan - 0.5          # -0.5 .. 0.5 across the row
            self.lan_pos.append((self.rt[0] + f * w * 0.30, self.rt[1] + h * 0.19 + (i % 2) * S(28)))
        self.bt_pos = [(self.you[0] - w * 0.06 + i * w * 0.07, self.you[1] + h * 0.20) for i in range(len(self.bt))]
        return w, h

    @staticmethod
    def _air_point(a, b, p, phase, amp):
        """Point at fraction p along a wavy 'radio' path from a to b."""
        x = a[0] + (b[0] - a[0]) * p
        y = a[1] + (b[1] - a[1]) * p
        L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        nx, ny = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        off = amp * math.sin(p * L / S(22) * 2 * math.pi - phase)
        return x + nx * off, y + ny * off

    def _pos(self, seg, p, t):
        kind, a, b = seg
        if kind == "air":
            return self._air_point(a, b, p, t * 5, S(7))
        if kind == "hop":
            x, y = a[0] + (b[0] - a[0]) * p, a[1] + (b[1] - a[1]) * p
            return x + S(5) * math.sin(p * 40), y
        return a[0] + (b[0] - a[0]) * p, a[1] + (b[1] - a[1]) * p

    # ------------------------------------------------------------- frame
    def tick(self, t, dt):
        c = self.c
        c.delete("all")
        if c.winfo_width() < S(200) or c.winfo_height() < S(150):
            return
        w, h = self._layout()
        tr = self.traffic
        link = tr.get("wifi_link") or {}
        wireless = bool(link) or self.ap is not None
        wifi_col = KIND_COLORS["wifi"]

        # --- links
        if wireless:
            pts = []
            for i in range(0, 81):
                pts.extend(self._air_point(self.you, self.rt, i / 80, t * 5, S(7)))
            c.create_line(*pts, fill=fade(wifi_col, 0.55), width=S(2), smooth=True)
            mid = ((self.you[0] + self.rt[0]) / 2, self.you[1] - S(26))
            band = self.ap.props.get("band") if self.ap else ""
            ch = self.ap.props.get("channel") if self.ap else ""
            c.create_text(*mid, text=f"radio waves · {band} ch {ch}".strip(), fill=wifi_col, font=(T.FONT, 9))
        else:
            c.create_line(*self.you, *self.rt, fill=GRID2, width=S(3))
        c.create_line(*self.rt, *self.cloud, fill=GRID2, width=S(3))
        c.create_text((self.rt[0] + self.cloud[0]) / 2, self.rt[1] - S(14), text="ISP line (fibre/cable)",
                      fill=DIM, font=(T.FONT, 8))
        for (ex, ey), ep in zip(self.ep_pos, self.endpoints):
            col = "#69db7c" if ep["encrypted"] else ("#ff6b6b" if ep["rport"] in (80, 23) else "#ffd43b")
            c.create_line(self.cloud[0] + S(30), self.cloud[1], ex - S(8), ey, fill=fade(col, 0.35))
        for (lx, ly) in self.lan_pos:
            c.create_line(*self.rt, lx, ly, fill=fade(KIND_COLORS["lan"], 0.35), dash=(3, 3))
        for (bx, by) in self.bt_pos:
            c.create_line(*self.you, bx, by, fill=fade(KIND_COLORS["bt"], 0.45), dash=(2, 3))

        # --- spawn packets
        down, up = tr.get("down_bps", 0) or 0, tr.get("up_bps", 0) or 0
        for name, bps in (("down", down), ("up", up)):
            self.acc[name] += _rate_for(bps) * dt
            while self.acc[name] >= 1:
                self.acc[name] -= 1
                self._spawn(name, wireless)
        if self.bt:
            self.acc["bt"] += 5 * dt
            while self.acc["bt"] >= 1:
                self.acc["bt"] -= 1
                i = random.randrange(len(self.bt))
                self.packets.append({"path": [("hop", self.you, self.bt_pos[i])], "i": 0, "p": 0.0,
                                     "col": KIND_COLORS["bt"], "spd": 1.3})
        if self.lan:
            self.acc["lan"] += 0.6 * dt
            while self.acc["lan"] >= 1:
                self.acc["lan"] -= 1
                i = random.randrange(len(self.lan))
                self.packets.append({"path": [("line", self.rt, self.lan_pos[i])], "i": 0, "p": 0.0,
                                     "col": KIND_COLORS["lan"], "spd": 0.8})

        # --- move + draw packets
        keep = []
        for pk in self.packets:
            pk["p"] += dt * pk["spd"]
            while pk["p"] >= 1 and pk["i"] < len(pk["path"]):
                pk["p"] -= 1
                pk["i"] += 1
            if pk["i"] >= len(pk["path"]):
                continue
            keep.append(pk)
            x, y = self._pos(pk["path"][pk["i"]], pk["p"], t)
            s = S(4)
            c.create_rectangle(x - s, y - s, x + s, y + s, fill=pk["col"], outline="")
            c.create_rectangle(x - s - 2, y - s - 2, x + s + 2, y + s + 2, outline=fade(pk["col"], 0.35))
        self.packets = keep[-400:]

        # --- nodes
        T.draw_laptop(c, self.you[0], self.you[1] + S(8), S(26), ACCENT)
        c.create_text(self.you[0], self.you[1] + S(36), text="You", fill=ACCENT, font=(T.FONT, 11, "bold"))
        c.create_text(self.you[0], self.you[1] + S(52), text=f"{tr.get('local_ip') or '?'}  ({tr.get('iface') or '?'})",
                      fill=DIM, font=(T.FONT, 8))
        T.draw_router(c, self.rt[0], self.rt[1], S(30), wifi_col if wireless else KIND_COLORS["lan"])
        name = (self.ap.label if self.ap else link.get("ssid")) or "Router"
        c.create_text(self.rt[0], self.rt[1] + S(26), text=name, fill=TEXT, font=(T.FONT, 10, "bold"))
        sub = []
        if self.ap:
            sub.append(self.ap.props.get("security", ""))
        if link.get("rx_mbps"):
            sub.append(f"link {link['rx_mbps']:.0f}/{link.get('tx_mbps', 0):.0f} Mbit/s")
        c.create_text(self.rt[0], self.rt[1] + S(42), text=" · ".join(x for x in sub if x) or
                      f"gateway {tr.get('gateway') or '?'}", fill=DIM, font=(T.FONT, 8))
        T.draw_cloud(c, self.cloud[0], self.cloud[1], S(34), "#748ffc")
        c.create_text(self.cloud[0], self.cloud[1] + S(4), text="Internet", fill=TEXT, font=(T.FONT, 10, "bold"))
        for (ex, ey), ep in zip(self.ep_pos, self.endpoints):
            enc = ep["encrypted"]
            col = "#69db7c" if enc else ("#ff6b6b" if ep["rport"] in (80, 23) else "#ffd43b")
            c.create_oval(ex - S(6), ey - S(6), ex + S(6), ey + S(6), fill=fade(col, 0.6), outline=col)
            c.create_text(ex + S(12), ey - S(6), anchor="w", fill=TEXT, font=(T.FONT, 9),
                          text=f"{'🔒' if enc else '⚠'} {ep['proc'][:18]} → {ep['service']}")
            c.create_text(ex + S(12), ey + S(8), anchor="w", fill=DIM, font=(T.FONT, 8),
                          text=f"{ep['proto']} {ep['rip']}:{ep['rport']}")
        if not self.endpoints:
            c.create_text(w * 0.82, h * 0.38, text="(no internet connections\nseen yet)", fill=DIM,
                          font=(T.FONT, 9), justify="center")
        for (lx, ly), d in zip(self.lan_pos, self.lan):
            c.create_oval(lx - S(5), ly - S(5), lx + S(5), ly + S(5), fill=KIND_COLORS["lan"], outline="")
            c.create_text(lx, ly + S(14), text=(d.props.get("ip", "") + ("\n" + d.vendor[:14] if d.vendor else "")),
                          fill=DIM, font=(T.FONT, 7), justify="center")
        for (bx, by), d in zip(self.bt_pos, self.bt):
            T.draw_headphones(c, bx, by, S(14), KIND_COLORS["bt"])
            c.create_text(bx, by + S(22), text=d.label[:20], fill=KIND_COLORS["bt"], font=(T.FONT, 8))

        # --- stats
        c.create_text(S(12), S(14), anchor="w", fill=T.DOWN_COLOR, font=(T.FONT, 11, "bold"),
                      text=f"↓ {human_rate(down)}   ({tr.get('down_pps', 0):.0f} packets/s)")
        c.create_text(S(12), S(34), anchor="w", fill=T.UP_COLOR, font=(T.FONT, 11, "bold"),
                      text=f"↑ {human_rate(up)}   ({tr.get('up_pps', 0):.0f} packets/s)")
        unit = max(down, up) / max(0.4, _rate_for(max(down, up))) if max(down, up) > 300 else 0
        c.create_text(S(12), S(54), anchor="w", fill=DIM, font=(T.FONT, 8),
                      text=f"each ■ on screen ≈ {human_rate(unit).replace('/s', '')} of real data (log scale)"
                      if unit else "waiting for traffic... (open a web page or video)")
        if not tr:
            c.create_text(w / 2, h * 0.08, text="Traffic view needs psutil:  pip install psutil",
                          fill="#ffa94d", font=(T.FONT, 11))
        elif not wireless:
            c.create_text(w * 0.27, h * 0.40 + S(70), text="No WiFi link detected (Ethernet? or Location\n"
                          "permission off). Showing a wired link.", fill=DIM, font=(T.FONT, 8), justify="center")
        self._packet_anatomy(t, dt, w, h)

    def _spawn(self, direction, wireless):
        if self.endpoints:
            i = random.randrange(len(self.endpoints))
            ep = self.ep_pos[i]
        else:
            ep = (self.cloud[0] + S(30), self.cloud[1])
        first = "air" if wireless else "line"
        cl = (self.cloud[0] + S(30), self.cloud[1])
        if direction == "down":
            path = [("line", ep, cl), ("line", cl, self.rt), (first, self.rt, self.you)]
            col = T.DOWN_COLOR
        else:
            path = [(first, self.you, self.rt), ("line", self.rt, cl), ("line", cl, ep)]
            col = T.UP_COLOR
        self.packets.append({"path": path, "i": 0, "p": 0.0, "col": col, "spd": 1.1 + random.random() * 0.3})

    # ------------------------------------------------------------- anatomy
    def _layers(self):
        ep = self.endpoints[(int(self.layer_t / 12)) % len(self.endpoints)] if self.endpoints else \
            {"proc": "browser", "rip": "93.184.215.14", "rport": 443, "service": "HTTPS", "proto": "TCP",
             "encrypted": True}
        ap = self.ap
        p = ap.props if ap else {}
        tr = self.traffic
        wifi_enc = bool(ap) and p.get("grade") != "F"
        cipher = p.get("cipher") or "?"
        L = [("Radio preamble", "#495057", 1.0,
              f"Training symbols so the receiver can lock on: OFDM at {p.get('band', '?')} channel "
              f"{p.get('channel', '?')}, {p.get('width', 20)} MHz wide. Sent before every frame."),
             ("802.11 header", "#1971c2", 1.3,
              f"WiFi MAC addresses: you → AP {p.get('bssid', '?')}. Not encrypted - anyone nearby can see "
              f"WHICH devices talk, just not what they say.")]
        if wifi_enc:
            L.append(("CCMP hdr", "#5f3dc4", 0.8,
                      f"WPA encryption header: packet number (stops replay attacks). Everything after this "
                      f"is scrambled with {cipher}."))
        L += [("IP", "#2b8a3e", 0.9, f"IP header: {tr.get('local_ip', '?')} → {ep['rip']}. Routers use this "
                                     f"to forward the packet across the internet."),
              (ep.get("proto", "TCP"), "#e67700", 0.9,
               f"{ep.get('proto', 'TCP')} port {ep['rport']} = {ep['service']}. Ports tell the server which "
               f"program should get the data."),
              ("TLS" if ep["encrypted"] else "no TLS!", "#862e9c" if ep["encrypted"] else "#c92a2a", 0.9,
               f"End-to-end encryption between {ep['proc']} and the server. Even your router and ISP can't read it."
               if ep["encrypted"] else
               "No end-to-end encryption: every router on the path (and anyone on an open WiFi) can read this."),
              ("Data (~1400 bytes)", "#0b7285", 3.0,
               f"The actual {ep['service']} content for {ep['proc']}: part of a web page, video, message..."),
              ("MIC/FCS", "#5c940d", 0.8,
               "Integrity checks: the MIC proves nobody tampered with it; the FCS (checksum) catches radio "
               "noise. Fail either and the packet is dropped and re-sent.")]
        return L, wifi_enc, ep

    def _packet_anatomy(self, t, dt, w, h):
        c = self.c
        self.layer_t += dt
        layers, wifi_enc, ep = self._layers()
        if self.hover_layer is None and self.layer_t % 3.0 < dt:
            self.layer_idx = (self.layer_idx + 1) % len(layers)
        idx = self.hover_layer if self.hover_layer is not None else self.layer_idx
        idx = min(idx, len(layers) - 1)
        x0, x1 = S(16), w - S(16)
        y0 = h * 0.76
        bh = S(30)
        c.create_text(x0, y0 - S(12), anchor="w", fill=TEXT, font=(T.FONT, 10, "bold"),
                      text="Anatomy of one WiFi packet  (hover a block)")
        total = sum(L[2] for L in layers)
        x = x0
        self.layer_boxes = []
        enc_start = enc_end = None
        for i, (name, col, wt, _) in enumerate(layers):
            bw = (x1 - x0) * wt / total
            on = i == idx
            c.create_rectangle(x, y0, x + bw - 2, y0 + bh, fill=col if on else fade(col, 0.55),
                               outline="white" if on else "")
            c.create_text(x + bw / 2, y0 + bh / 2, text=name, fill="white", font=(T.FONT, 8, "bold"))
            self.layer_boxes.append((x, y0, x + bw, y0 + bh, i))
            if name == "IP":
                enc_start = x
            if name.startswith("MIC"):
                enc_end = x + bw - 2
            x += bw
        if wifi_enc and enc_start is not None:
            yb = y0 + bh + S(6)
            c.create_line(enc_start, yb, enc_start, yb + S(4), enc_end, yb + S(4), enc_end, yb, fill="#b197fc")
            c.create_text((enc_start + enc_end) / 2, yb + S(12), fill="#b197fc", font=(T.FONT, 8),
                          text="🔒 encrypted over the air by WPA (your WiFi password protects this part)")
        name, col, _, expl = layers[idx]
        c.create_text(x0, y0 + bh + S(34), anchor="nw", fill=TEXT, font=(T.FONT, 9), width=x1 - x0,
                      text=f"{name}: {expl}")

    def _motion(self, e):
        self.hover_layer = None
        for (x0, y0, x1, y1, i) in self.layer_boxes:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                self.hover_layer = i
                break
