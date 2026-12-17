"""Demo mode: a simulated neighbourhood so you can learn without hardware
(or while Windows Location permission is still off). Every simulated device
is clearly tagged DEMO in the GUI."""
from __future__ import annotations

import math
import random
import time

from ..models import Device, DeviceStore
from ..rf import channel_to_freq
from .base import Scanner

RNG = random.Random(42)

# ssid, bssid, channel, band, width, security, grade, standard, rssi, extras
DEMO_APS = [
    ("HomeNet", "3C:84:6A:11:22:33", 6, "2.4 GHz", 20, "WPA2-Personal", "B", "Wi-Fi 4 (802.11n)", -48,
     {"connected": True, "stations": 7, "utilization": 31, "wps": {"manufacturer": "TP-Link", "model": "Archer C6"}}),
    ("HomeNet", "3C:84:6A:11:22:34", 36, "5 GHz", 80, "WPA2/WPA3-Personal (transition)", "B", "Wi-Fi 6 (802.11ax)", -55,
     {"stations": 4, "utilization": 12, "pmf": "capable"}),
    ("Neighbour_5G", "A0:63:91:AA:BB:01", 44, "5 GHz", 80, "WPA3-Personal", "A", "Wi-Fi 6 (802.11ax)", -71, {"pmf": "required"}),
    ("SKY-8821", "7C:4C:A5:10:20:30", 1, "2.4 GHz", 20, "WPA2-Personal", "B", "Wi-Fi 4 (802.11n)", -74, {}),
    ("VirginMedia123", "C0:05:C2:44:55:66", 11, "2.4 GHz", 40, "WPA2-Personal", "B", "Wi-Fi 4 (802.11n)", -79, {}),
    ("Cafe_Free_WiFi", "00:1D:7E:77:88:99", 6, "2.4 GHz", 20, "Open (no encryption)", "F", "Wi-Fi 4 (802.11n)", -82, {}),
    ("HomeNet", "02:1A:2B:3C:4D:5E", 6, "2.4 GHz", 20, "Open (no encryption)", "F", "Wi-Fi 4 (802.11n)", -77,
     {"note": "Same name as your network but OPEN - classic evil-twin pattern"}),
    ("OldRouter", "00:14:BF:01:02:03", 3, "2.4 GHz", 20, "WEP (broken)", "F", "legacy (802.11a/b/g)", -86, {}),
    ("", "D8:07:B6:00:00:01", 149, "5 GHz", 80, "WPA2-Personal", "B", "Wi-Fi 5 (802.11ac)", -80, {"hidden": True}),
    ("DIRECT-4F-HP OfficeJet", "FA:34:41:9A:8B:7C", 6, "2.4 GHz", 20, "WPA2-Personal", "B", "Wi-Fi 4 (802.11n)", -69,
     {"p2p": True}),
    ("Pixel_7421", "9E:12:CD:EF:01:23", 157, "5 GHz", 80, "WPA3-Personal", "A", "Wi-Fi 6 (802.11ax)", -66, {}),
    ("Office-6E", "B4:FB:E4:20:30:40", 37, "6 GHz", 160, "WPA3-Personal", "A", "Wi-Fi 6 (802.11ax)", -73, {"pmf": "required"}),
    ("BT-Hub-X", "00:26:44:F0:F1:F2", 1, "2.4 GHz", 20, "WPA (legacy, TKIP)", "D", "802.11g", -88, {}),
]

# name, address, rssi, vendor, category, tags, facts, services
DEMO_BLE = [
    ("", "4E:21:5A:9C:11:02", -58, "Apple", "phone/tablet/mac", {"randomized"}, ["Apple Continuity: Nearby Info"], []),
    ("", "6A:01:3F:CC:2A:90", -63, "Apple", "headphones", {"randomized"}, ["Apple Continuity: AirPods / Beats (proximity pairing)"], []),
    ("", "D1:44:A2:7E:B3:55", -71, "Apple", "tracker", {"randomized", "tracker"},
     ["Apple Continuity: Find My (offline finding)", "Find My packets come from AirTags OR from lost/offline Apple devices."], []),
    ("Galaxy Watch6 (A1B2)", "C8:77:65:12:34:56", -67, "Samsung", "watch / fitness", set(), ["Samsung advertisement (phone, watch, buds or TV)"], []),
    ("Tile", "E5:3C:44:01:99:AB", -80, "Tile", "tracker", {"tracker"}, [], ["Tile tracker"]),
    ("Polar H10 7A1B", "A0:9E:1A:7A:1B:2C", -74, "Polar", "fitness sensor", set(), [], ["Heart Rate", "Battery"]),
    ("", "1C:5F:2B:00:4D:6E", -83, "Apple", "beacon", {"beacon"},
     ["iBeacon f7826da6... major 1 minor 42"], []),
    ("", "DC:A6:32:88:77:66", -77, "", "beacon", {"beacon"}, ["Eddystone-URL broadcasting https://example.com"], ["Eddystone (Google)"]),
    ("MX Keys", "F1:2B:3C:4D:5E:6F", -52, "Logitech", "keyboard/mouse/gamepad", set(), [], ["HID (keyboard/mouse/gamepad)"]),
    ("LE-Bose QC45", "4C:87:5D:10:20:30", -61, "Bose", "headphones", set(), [], ["Google Fast Pair"]),
    ("[TV] Samsung Q80", "70:2A:D5:66:55:44", -79, "Samsung", "TV", set(), [], []),
    ("", "7B:3E:91:0A:CD:EF", -88, "Microsoft", "PC / Windows device", {"randomized"},
     ["Microsoft beacon (Swift Pair / Windows nearby-sharing)"], []),
    ("ESP32-Sensor", "24:0A:C4:12:AB:CD", -70, "Espressif (ESP32)", "IoT", set(),
     ["Espressif chip - probably a DIY / IoT gadget (ESP32)"], ["Environmental Sensing"]),
    ("Ruuvi 4F2A", "F4:2A:11:22:33:44", -84, "Ruuvi", "sensor", set(), ["Ruuvi environmental sensor tag"], []),
]

DEMO_LAN = [
    ("192.168.1.1", "3C:84:6A:11:22:30", "TP-Link", "router", True),
    ("192.168.1.20", "B8:27:EB:01:02:03", "Raspberry Pi Foundation", "LAN host", False),
    ("192.168.1.31", "FA:11:22:33:44:55", "", "LAN host", False),
    ("192.168.1.42", "44:65:0D:98:76:54", "Amazon", "LAN host", False),
    ("192.168.1.77", "00:11:32:AA:BB:CC", "Synology", "LAN host", False),
]

DEMO_CONNS = [
    ("chrome.exe", "142.250.180.14", 443, "HTTPS"), ("chrome.exe", "151.101.1.140", 443, "HTTPS"),
    ("Spotify.exe", "35.186.224.25", 443, "HTTPS"), ("Discord.exe", "162.159.135.232", 443, "HTTPS"),
    ("svchost.exe", "192.168.1.1", 53, "DNS"), ("Teams.exe", "52.113.194.132", 3478, "STUN (calls)"),
    ("OneDrive.exe", "13.107.42.12", 443, "HTTPS"), ("python.exe", "93.184.215.14", 80, "HTTP"),
]


class DemoScanner(Scanner):
    source = "demo"
    interval = 1.0

    def __init__(self, store: DeviceStore, fake_traffic: bool = False):
        super().__init__(store)
        self.fake_traffic = fake_traffic
        self._state: dict[str, float] = {}
        self._t0 = time.time()

    def _walk(self, key: str, base: float, spread: float = 4.0) -> float:
        v = self._state.get(key, base)
        v += RNG.gauss(0, 1.2) + (base - v) * 0.15     # mean-reverting random walk
        if RNG.random() < 0.03:
            v -= RNG.uniform(5, 12)                      # occasional fade (person walks past)
        v = max(base - spread * 3, min(base + spread, v))
        self._state[key] = v
        return round(v)

    def scan_once(self) -> None:
        if self.stopped:
            return
        for ssid, bssid, ch, band, width, sec, grade, std, rssi, ex in DEMO_APS:
            tags = {"demo"}
            if grade == "F":
                tags.add("open" if "Open" in sec else "wep")
            if ex.get("wps"):
                tags.add("wps")
            if ex.get("hidden"):
                tags.add("hidden")
            if int(bssid[:2], 16) & 2:
                tags.add("randomized")
            if "TKIP" in sec or "legacy" in sec:
                tags.add("weak")
            props = {"ssid": ssid or "(hidden)", "bssid": bssid, "channel": ch, "band": band,
                     "freq_mhz": channel_to_freq(ch, band), "width": width, "security": sec, "grade": grade,
                     "standard": std, "beacon_ms": 102, "pmf": ex.get("pmf", "no"),
                     "cipher": "CCMP (AES)" if "WPA2" in sec or "WPA3" in sec else ("TKIP" if "TKIP" in sec else "none"),
                     "backend": "demo"}
            for k in ("stations", "utilization", "wps", "note"):
                if k in ex:
                    props[k] = ex[k]
            if isinstance(ex.get("wps"), dict):
                props["wps_device"] = f"{ex['wps']['manufacturer']} {ex['wps']['model']}"
            cat = "Wi-Fi Direct (printer/TV/phone)" if ex.get("p2p") else \
                  "phone hotspot" if ssid.startswith("Pixel") else "access point"
            self.store.upsert(Device(kind="wifi", uid=bssid, name=ssid or "(hidden network)",
                                     rssi=self._walk(bssid, rssi), category=cat, props=props,
                                     tags=tags, connected=bool(ex.get("connected")), simulated=True,
                                     vendor=(ex.get("wps") or {}).get("manufacturer", "")))
        for name, addr, rssi, vendor, cat, tags, facts, svcs in DEMO_BLE:
            if RNG.random() < 0.15:
                continue   # BLE adverts are bursty: we don't hear every device every second
            self.store.upsert(Device(kind="ble", uid=addr, name=name, rssi=self._walk(addr, rssi, 6),
                                     vendor=vendor, category=cat, tags=set(tags) | {"demo"},
                                     props={"address": addr, "facts": facts, "services": svcs,
                                            "address_type": "random" if "randomized" in tags else "public"},
                                     simulated=True))
        self.store.upsert(Device(kind="bt", uid="44:5E:CD:00:00:01", name="Demo Headset", category="headphones",
                                 connected=True, simulated=True, tags={"demo"},
                                 props={"transport": "Classic (BR/EDR)", "paired": True, "connected": "yes"}))
        for ip, mac, vendor, cat, gw in DEMO_LAN:
            self.store.upsert(Device(kind="lan", uid=mac, name="Router / gateway" if gw else ip, vendor=vendor,
                                     category=cat, connected=gw, simulated=True, tags={"demo"},
                                     props={"ip": ip, "mac": mac, "gateway": gw}))
        if self.fake_traffic:
            t = time.time() - self._t0
            burst = 1 + 4 * max(0, math.sin(t / 6)) ** 8
            down = abs(RNG.gauss(180_000, 60_000)) * burst
            up = abs(RNG.gauss(25_000, 10_000)) * (1 + burst / 3)
            self.store.set_traffic(
                iface="Wi-Fi (demo)", local_ip="192.168.1.50", gateway="192.168.1.1",
                up_bps=up, down_bps=down, up_pps=up / 600, down_pps=down / 1200,
                wifi_link={"ssid": "HomeNet", "bssid": "3C:84:6A:11:22:33", "auth": "WPA2-Personal",
                           "cipher": "CCMP (AES)", "phy": "802.11n", "rx_mbps": 144.4, "tx_mbps": 130.0},
                connections=[{"proc": p, "rip": ip, "rport": port, "service": svc, "proto": "TCP",
                              "encrypted": port in (443, 3478), "lan": ip.startswith("192.168.")}
                             for p, ip, port, svc in DEMO_CONNS])
        self.store.set_status(self.source, "ok", "simulated neighbourhood")

    def teardown(self) -> None:
        self.store.remove_simulated()
