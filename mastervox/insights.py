"""The 'teacher': looks at what was found and explains / warns in plain words."""
from __future__ import annotations

import random
import time
from collections import defaultdict

from .models import Device, DeviceStore

FUN_FACTS = [
    ("A WiFi beacon is sent every 102.4 ms - that's ~850,000 beacons per AP per day.", "wifi"),
    ("2.4 GHz is also the frequency microwave ovens use: it heats water well, which is also why your body blocks WiFi.", "rf"),
    ("BLE advertises on channels 37, 38 and 39, placed in the gaps between WiFi channels 1, 6 and 11.", "bluetooth"),
    ("+3 dB means double the power; -10 dB is one tenth. dBm is a log scale.", "dbm"),
    ("Phones change their Bluetooth address about every 15 minutes so they can't be tracked.", "bleprivacy"),
    ("LoRa receivers can decode signals ~20 dB weaker than the background noise.", "lora"),
    ("Visible light used by LiFi oscillates ~500 trillion times a second.", "lifi"),
    ("Moving your laptop just 6 cm (half a 2.4 GHz wavelength) can swing RSSI by 10 dB due to multipath.", "dbm"),
    ("Planes broadcast their position on 1090 MHz in the clear - a $30 SDR can track them.", "adsb"),
    ("WPA3 makes offline password guessing useless: every guess needs a live handshake with the AP.", "wifisec"),
    ("GPS signals arrive at about -130 dBm, below the noise floor.", "gnss"),
    ("Bluetooth Classic hops between 79 channels 1,600 times per second.", "bluetooth"),
    ("A MAC address whose 2nd hex digit is 2, 6, A or E is locally administered - often a randomised privacy address.", "mac"),
]


def channel_analysis(devices: list[Device]) -> dict:
    """Interference score per channel and a recommendation per band."""
    aps = [d for d in devices if d.kind == "wifi" and d.rssi is not None and d.props.get("channel")]
    res = {"2.4 GHz": {}, "5 GHz": {}, "6 GHz": {}, "best": {}, "count": defaultdict(int)}
    # 2.4 GHz: overlapping channels interfere proportionally to how much they overlap
    for cand in range(1, 14):
        score = 0.0
        for d in aps:
            if d.props.get("band") != "2.4 GHz":
                continue
            ch = d.props["channel"]
            w_ch = max(1, d.props.get("width", 20) // 5)      # 20 MHz ~ 4 channels each side
            sep = abs(ch - cand)
            if sep < w_ch + 1:
                score += (1 - sep / (w_ch + 1)) * max(0.0, d.rssi + 100)
        res["2.4 GHz"][cand] = score
    for d in aps:
        res["count"][(d.props.get("band"), d.props["channel"])] += 1
    if any(d.props.get("band") == "2.4 GHz" for d in aps):
        res["best"]["2.4 GHz"] = min((1, 6, 11), key=lambda c: res["2.4 GHz"][c])
    five = [36, 40, 44, 48, 149, 153, 157, 161, 165]
    if any(d.props.get("band") == "5 GHz" for d in aps):
        def load5(c):
            s = 0.0
            for d in aps:
                if d.props.get("band") != "5 GHz":
                    continue
                half = d.props.get("width", 20) / 2
                lo, hi = d.props["channel"] * 5 - half, d.props["channel"] * 5 + half
                if lo < c * 5 + 10 and hi > c * 5 - 10:
                    s += max(0.0, d.rssi + 100)
            return s
        res["5 GHz"] = {c: load5(c) for c in five}
        res["best"]["5 GHz"] = min(five, key=lambda c: res["5 GHz"][c])
    return res


class InsightEngine:
    WARMUP = 12.0

    def __init__(self, store: DeviceStore):
        self.store = store
        self.t0 = time.time()
        self.summarised = False
        self.last_link = None
        self.next_fact = time.time() + 40
        self.tracker_first: dict[str, float] = {}
        self.known: set = set()

    def update(self, devices: list[Device], traffic: dict) -> None:
        s = self.store
        now = time.time()
        warm = now - self.t0 > self.WARMUP
        wifi = [d for d in devices if d.kind == "wifi"]
        ble = [d for d in devices if d.kind == "ble"]

        if warm and not self.summarised and (wifi or ble):
            self.summarised = True
            grades = defaultdict(int)
            for d in wifi:
                grades[d.props.get("grade", "?")] += 1
            ssids = {d.props.get("ssid") for d in wifi}
            s.log("info", f"First sweep: {len(wifi)} WiFi radios ({len(ssids)} network names) and "
                          f"{len(ble)} Bluetooth LE devices around you.", "start")
            if wifi:
                s.log("learn", f"Security mix: {grades.get('A', 0)} excellent (WPA3/Enterprise), "
                               f"{grades.get('B', 0)} good (WPA2), {grades.get('D', 0) + grades.get('C', 0)} weak, "
                               f"{grades.get('F', 0)} open/broken.", "wifisec")
            leaky = sum(1 for d in wifi if d.props.get("wps_device"))
            if leaky:
                s.log("learn", f"{leaky} nearby routers broadcast their make & model via WPS - click one "
                               f"and look at 'Device (via WPS)'.", "wifisec")
            apple = sum(1 for d in ble if d.vendor == "Apple")
            rnd = sum(1 for d in ble if "randomized" in d.tags)
            if ble:
                s.log("learn", f"{apple} of the BLE devices are Apple gadgets chatting via Continuity; "
                               f"{rnd} use randomised (private) addresses.", "continuity")

        for d in devices:
            key = d.key
            new = key not in self.known
            self.known.add(key)
            tag = " [demo]" if d.simulated else ""
            if d.kind == "wifi":
                p = d.props
                if new and warm and (d.rssi or -100) > -75:
                    s.log("info", f"New WiFi: '{d.name}' ch {p.get('channel')} {p.get('band')} "
                                  f"{p.get('security')} at {d.rssi} dBm{tag}", "wifi")
                if "open" in d.tags:
                    s.log("alert", f"'{d.name}' is OPEN: anything not using HTTPS can be read by anyone in range.{tag}",
                          "wifisec", once_key=f"open:{d.uid}")
                if "wep" in d.tags:
                    s.log("alert", f"'{d.name}' uses WEP - broken since 2001, crackable in minutes.{tag}",
                          "wifisec", once_key=f"wep:{d.uid}")
                if "weak" in d.tags:
                    s.log("warn", f"'{d.name}' uses legacy WPA/TKIP - deprecated security.{tag}",
                          "wifisec", once_key=f"tkip:{d.uid}")
                if p.get("wps_device") and d.connected:
                    s.log("learn", f"Your router '{d.name}' reveals its hardware via WPS: {p['wps_device']}. "
                                   f"Every beacon broadcasts this to anyone nearby.{tag}",
                          "wifisec", once_key=f"wpsdev:{d.uid}")
                if "hidden" in d.tags:
                    s.log("learn", "A hidden network (empty SSID) is nearby. Hiding the name doesn't add "
                                   "security - devices reveal it when they connect.", "wifi",
                          once_key="hidden-lesson")
            elif d.kind == "ble":
                if "tracker" in d.tags:
                    first = self.tracker_first.setdefault(d.uid, now)
                    if new:
                        what = ("Apple Find My beacon (an AirTag, or an Apple device that's offline/lost)"
                                if d.vendor == "Apple" else f"{d.vendor or 'unknown'} tracker")
                        s.log("warn", f"Tracker-type signal nearby: {what} at {d.rssi} dBm{tag}", "beacons",
                              once_key=f"trk:{d.uid}")
                    if now - first > 600 and now - d.last_seen < 30:
                        s.log("alert", f"A {d.vendor or ''} tracker has been near you for "
                                       f"{int((now - first) / 60)} min. Usually innocent - but check if you "
                                       f"don't recognise it.", "beacons", once_key=f"trk10:{d.uid}")
                if (d.props.get("beacon") or {}).get("url"):
                    s.log("learn", f"An Eddystone beacon is broadcasting a web link: "
                                   f"{d.props['beacon']['url']}", "beacons", once_key=f"url:{d.uid}")
            elif d.kind == "bt" and d.connected:
                s.log("good", f"'{d.name}' is connected to you over Bluetooth {d.props.get('transport', '')}"
                              f" - hopping across 2.4 GHz.{tag}", "bluetooth", once_key=f"btc:{d.uid}")
            elif d.kind == "lan" and new and warm and not d.props.get("gateway"):
                s.log("info", f"LAN device {d.props.get('ip')} {('(' + d.vendor + ')') if d.vendor else ''}{tag}",
                      "mac")

        self._evil_twins(wifi)
        self._link(wifi, traffic)
        self._traffic(traffic)

        if now > self.next_fact:
            self.next_fact = now + 90
            text, lesson = random.choice(FUN_FACTS)
            s.log("learn", "Did you know? " + text, lesson)

    def _evil_twins(self, wifi: list[Device]) -> None:
        by = defaultdict(list)
        for d in wifi:
            if d.props.get("ssid") and d.props["ssid"] != "(hidden)":
                by[d.props["ssid"]].append(d)
        for ssid, ds in by.items():
            grades = {d.props.get("grade") for d in ds}
            if "F" in grades and len(grades - {"F", "?"}) >= 1:
                self.store.log("alert", f"Possible evil twin: '{ssid}' appears both encrypted AND open/WEP. "
                                        f"Don't join the open copy.", "wifisec", once_key=f"twin:{ssid}")

    def _link(self, wifi: list[Device], traffic: dict) -> None:
        conn = next((d for d in wifi if d.connected), None)
        if conn and conn.uid != self.last_link:
            self.last_link = conn.uid
            p = conn.props
            link = traffic.get("wifi_link") or {}
            rate = f", link rate {link.get('rx_mbps', 0):.0f} Mbit/s" if link.get("rx_mbps") else ""
            self.store.log("good", f"You're connected to '{conn.name}' on channel {p.get('channel')} "
                                   f"({p.get('band')}, {p.get('width', 20)} MHz) using {p.get('security')}{rate}.",
                           "wifi")
            if p.get("grade") == "F":
                self.store.log("alert", "Your own WiFi link is unencrypted! Use a VPN / HTTPS only.", "wifisec")
            elif p.get("pmf") == "no":
                self.store.log("learn", "Your network doesn't use PMF (802.11w), so forged deauth frames "
                                        "could disconnect you. WPA3 fixes this.", "wifisec",
                               once_key=f"pmf:{conn.uid}")
            band = p.get("band")
            ca = channel_analysis(wifi)
            best = ca["best"].get(band)
            if best and best != p.get("channel") and band == "2.4 GHz":
                cur = ca["2.4 GHz"].get(p.get("channel"), 0)
                if ca["2.4 GHz"][best] < cur * 0.6:
                    self.store.log("learn", f"Channel tip: if '{conn.name}' is your router, channel {best} is "
                                            f"less crowded than {p.get('channel')} right now.", "channels")

    def _traffic(self, traffic: dict) -> None:
        for c in traffic.get("connections", []) or []:
            if c.get("rport") == 80 and not c.get("lan"):
                note = (" (Windows Update / certificate checks use HTTP by design: the content is signed, "
                        "not secret.)" if c["proc"].lower() in ("svchost.exe", "system") else "")
                self.store.log("warn", f"{c['proc']} is using plain HTTP (port 80) to {c['rip']} - "
                                       f"unencrypted beyond your WiFi link.{note}", "traffic",
                               once_key=f"http:{c['proc']}:{c['rip']}")
            if c.get("rport") == 23:
                self.store.log("alert", f"{c['proc']} uses Telnet (port 23) - passwords travel in plain text!",
                               "traffic", once_key=f"telnet:{c['rip']}")
