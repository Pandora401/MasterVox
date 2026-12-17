"""WiFi access-point scanner.

Backends (first that works wins):
  Windows : Native WLAN API via ctypes (wlanapi.dll) -> raw beacon IEs, dBm
            netsh wlan show networks mode=bssid      -> fallback (English only)
  Linux   : nmcli (NetworkManager, no root needed)
            iw dev <if> scan (needs root / CAP_NET_ADMIN)

All of them are PASSIVE from your point of view: the OS listens for beacons
(and sends normal probe requests, exactly as it does to show the WiFi menu).
"""
from __future__ import annotations

import re
import sys

from ..models import Device, DeviceStore
from ..rf import (VENDORS, mac_is_local, norm_mac, percent_to_dbm, wifi_band,
                  wifi_channel, channel_to_freq, is_dfs_channel)
from .base import IS_LINUX, IS_WIN, Scanner, run_cmd
from .wifi_ies import generation_from_phy, grade_from_text, parse_ies

LOCATION_MSG = ("Windows blocks WiFi scanning until Location is allowed: "
                "Settings > Privacy & security > Location > turn on 'Location services' "
                "AND 'Let desktop apps access your location'.")


# ======================================================================
# Windows native WLAN API (ctypes)
# ======================================================================
if IS_WIN:
    import ctypes
    from ctypes import wintypes as wt

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    class WLAN_INTERFACE_INFO(ctypes.Structure):
        _fields_ = [("InterfaceGuid", GUID), ("strInterfaceDescription", ctypes.c_wchar * 256),
                    ("isState", wt.DWORD)]

    class WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
        _fields_ = [("dwNumberOfItems", wt.DWORD), ("dwIndex", wt.DWORD),
                    ("InterfaceInfo", WLAN_INTERFACE_INFO * 1)]

    class DOT11_SSID(ctypes.Structure):
        _fields_ = [("uSSIDLength", wt.ULONG), ("ucSSID", ctypes.c_ubyte * 32)]

    class WLAN_RATE_SET(ctypes.Structure):
        _fields_ = [("uRateSetLength", wt.ULONG), ("usRateSet", wt.USHORT * 126)]

    class WLAN_BSS_ENTRY(ctypes.Structure):
        _fields_ = [("dot11Ssid", DOT11_SSID), ("uPhyId", wt.ULONG),
                    ("dot11Bssid", ctypes.c_ubyte * 6), ("dot11BssType", wt.DWORD),
                    ("dot11BssPhyType", wt.DWORD), ("lRssi", wt.LONG),
                    ("uLinkQuality", wt.ULONG), ("bInRegDomain", wt.BOOLEAN),
                    ("usBeaconPeriod", wt.USHORT), ("ullTimestamp", ctypes.c_ulonglong),
                    ("ullHostTimestamp", ctypes.c_ulonglong),
                    ("usCapabilityInformation", wt.USHORT),
                    ("ulChCenterFrequency", wt.ULONG), ("wlanRateSet", WLAN_RATE_SET),
                    ("ulIeOffset", wt.ULONG), ("ulIeSize", wt.ULONG)]

    class WLAN_BSS_LIST(ctypes.Structure):
        _fields_ = [("dwTotalSize", wt.DWORD), ("dwNumberOfItems", wt.DWORD),
                    ("wlanBssEntries", WLAN_BSS_ENTRY * 1)]

    class WLAN_ASSOCIATION_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("dot11Ssid", DOT11_SSID), ("dot11BssType", wt.DWORD),
                    ("dot11Bssid", ctypes.c_ubyte * 6), ("dot11PhyType", wt.DWORD),
                    ("uDot11PhyIndex", wt.ULONG), ("wlanSignalQuality", wt.ULONG),
                    ("ulRxRate", wt.ULONG), ("ulTxRate", wt.ULONG)]

    class WLAN_SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("bSecurityEnabled", wt.BOOL), ("bOneXEnabled", wt.BOOL),
                    ("dot11AuthAlgorithm", wt.DWORD), ("dot11CipherAlgorithm", wt.DWORD)]

    class WLAN_CONNECTION_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("isState", wt.DWORD), ("wlanConnectionMode", wt.DWORD),
                    ("strProfileName", ctypes.c_wchar * 256),
                    ("wlanAssociationAttributes", WLAN_ASSOCIATION_ATTRIBUTES),
                    ("wlanSecurityAttributes", WLAN_SECURITY_ATTRIBUTES)]

    PHY_TYPES = {1: "FHSS", 2: "DSSS", 3: "IR", 4: "802.11a", 5: "802.11b", 6: "802.11g",
                 7: "802.11n", 8: "802.11ac", 9: "802.11ad", 10: "802.11ax", 11: "802.11be"}
    AUTH_ALGOS = {1: "Open", 2: "Shared key (WEP)", 3: "WPA-Enterprise", 4: "WPA-Personal",
                  5: "WPA-None", 6: "WPA2-Enterprise", 7: "WPA2-Personal",
                  8: "WPA3-Enterprise 192", 9: "WPA3-Personal (SAE)", 10: "OWE",
                  11: "WPA3-Enterprise"}
    CIPHER_ALGOS = {0: "None", 1: "WEP-40", 2: "TKIP", 4: "CCMP (AES)", 5: "WEP-104",
                    8: "GCMP", 9: "GCMP-256", 10: "CCMP-256", 0x100: "WPA group", 0x101: "WEP"}

    class WlanApi:
        ERROR_ACCESS_DENIED = 5

        def __init__(self):
            self.dll = ctypes.WinDLL("wlanapi.dll")
            d = self.dll
            d.WlanOpenHandle.argtypes = [wt.DWORD, ctypes.c_void_p, ctypes.POINTER(wt.DWORD),
                                         ctypes.POINTER(wt.HANDLE)]
            d.WlanEnumInterfaces.argtypes = [wt.HANDLE, ctypes.c_void_p,
                                             ctypes.POINTER(ctypes.POINTER(WLAN_INTERFACE_INFO_LIST))]
            d.WlanScan.argtypes = [wt.HANDLE, ctypes.POINTER(GUID), ctypes.c_void_p,
                                   ctypes.c_void_p, ctypes.c_void_p]
            d.WlanGetNetworkBssList.argtypes = [wt.HANDLE, ctypes.POINTER(GUID), ctypes.c_void_p,
                                                wt.DWORD, wt.BOOL, ctypes.c_void_p,
                                                ctypes.POINTER(ctypes.POINTER(WLAN_BSS_LIST))]
            d.WlanQueryInterface.argtypes = [wt.HANDLE, ctypes.POINTER(GUID), wt.DWORD,
                                             ctypes.c_void_p, ctypes.POINTER(wt.DWORD),
                                             ctypes.POINTER(ctypes.c_void_p),
                                             ctypes.POINTER(wt.DWORD)]
            d.WlanFreeMemory.argtypes = [ctypes.c_void_p]
            d.WlanCloseHandle.argtypes = [wt.HANDLE, ctypes.c_void_p]
            ver = wt.DWORD()
            self.h = wt.HANDLE()
            rc = d.WlanOpenHandle(2, None, ctypes.byref(ver), ctypes.byref(self.h))
            if rc != 0:
                raise OSError(f"WlanOpenHandle failed ({rc}) - is the WLAN AutoConfig service running?")

        def interfaces(self) -> list[tuple[GUID, str, int]]:
            plist = ctypes.POINTER(WLAN_INTERFACE_INFO_LIST)()
            rc = self.dll.WlanEnumInterfaces(self.h, None, ctypes.byref(plist))
            if rc != 0:
                raise OSError(f"WlanEnumInterfaces failed ({rc})")
            try:
                n = plist.contents.dwNumberOfItems
                arr = ctypes.cast(ctypes.byref(plist.contents.InterfaceInfo),
                                  ctypes.POINTER(WLAN_INTERFACE_INFO * n)).contents
                out = []
                for info in arr:
                    g = GUID()
                    ctypes.memmove(ctypes.byref(g), ctypes.byref(info.InterfaceGuid), ctypes.sizeof(GUID))
                    out.append((g, info.strInterfaceDescription, info.isState))
                return out
            finally:
                self.dll.WlanFreeMemory(plist)

        def trigger_scan(self, guid: GUID) -> None:
            self.dll.WlanScan(self.h, ctypes.byref(guid), None, None, None)

        def bss_list(self, guid: GUID) -> list[dict]:
            plist = ctypes.POINTER(WLAN_BSS_LIST)()
            rc = self.dll.WlanGetNetworkBssList(self.h, ctypes.byref(guid), None, 3, False,
                                                None, ctypes.byref(plist))
            if rc == self.ERROR_ACCESS_DENIED:
                raise PermissionError(LOCATION_MSG)
            if rc != 0:
                raise OSError(f"WlanGetNetworkBssList failed ({rc})")
            try:
                n = plist.contents.dwNumberOfItems
                base = ctypes.addressof(plist.contents.wlanBssEntries)
                out = []
                for i in range(n):
                    addr = base + i * ctypes.sizeof(WLAN_BSS_ENTRY)
                    e = WLAN_BSS_ENTRY.from_address(addr)
                    ies = ctypes.string_at(addr + e.ulIeOffset, e.ulIeSize) if e.ulIeSize else b""
                    out.append({
                        "ssid": bytes(e.dot11Ssid.ucSSID[:e.dot11Ssid.uSSIDLength]),
                        "bssid": ":".join(f"{b:02X}" for b in e.dot11Bssid),
                        "rssi": int(e.lRssi),
                        "quality": int(e.uLinkQuality),
                        "freq_mhz": e.ulChCenterFrequency / 1000.0,
                        "beacon_ms": round(e.usBeaconPeriod * 1.024),
                        "capability": int(e.usCapabilityInformation),
                        "phy": PHY_TYPES.get(e.dot11BssPhyType, ""),
                        "ies": ies,
                    })
                return out
            finally:
                self.dll.WlanFreeMemory(plist)

        def current_connection(self, guid: GUID) -> dict | None:
            size = wt.DWORD()
            data = ctypes.c_void_p()
            vtype = wt.DWORD()
            rc = self.dll.WlanQueryInterface(self.h, ctypes.byref(guid), 7, None,
                                             ctypes.byref(size), ctypes.byref(data), ctypes.byref(vtype))
            if rc == self.ERROR_ACCESS_DENIED:
                raise PermissionError(LOCATION_MSG)
            if rc != 0 or not data.value:
                return None   # 5023 = not connected
            try:
                ca = WLAN_CONNECTION_ATTRIBUTES.from_address(data.value)
                aa, sa = ca.wlanAssociationAttributes, ca.wlanSecurityAttributes
                return {
                    "profile": ca.strProfileName,
                    "ssid": bytes(aa.dot11Ssid.ucSSID[:aa.dot11Ssid.uSSIDLength]).decode("utf-8", "replace"),
                    "bssid": ":".join(f"{b:02X}" for b in aa.dot11Bssid),
                    "phy": PHY_TYPES.get(aa.dot11PhyType, ""),
                    "signal_pct": aa.wlanSignalQuality,
                    "rx_mbps": aa.ulRxRate / 1000.0,
                    "tx_mbps": aa.ulTxRate / 1000.0,
                    "auth": AUTH_ALGOS.get(sa.dot11AuthAlgorithm, str(sa.dot11AuthAlgorithm)),
                    "cipher": CIPHER_ALGOS.get(sa.dot11CipherAlgorithm, str(sa.dot11CipherAlgorithm)),
                }
            finally:
                self.dll.WlanFreeMemory(data)

        def close(self) -> None:
            try:
                self.dll.WlanCloseHandle(self.h, None)
            except OSError:
                pass


# ======================================================================
# Text-parsing fallbacks
# ======================================================================
def parse_netsh_networks(text: str) -> list[dict]:
    """Parse `netsh wlan show networks mode=bssid` (English locale)."""
    nets, ssid, auth, enc = [], "", "", ""
    cur = None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"^SSID \d+\s*:\s?(.*)$", line)
        if m:
            ssid = m.group(1)
            continue
        kv = re.match(r"^([A-Za-z0-9 .()]+?)\s*:\s*(.*)$", line)
        if not kv:
            continue
        k, v = kv.group(1).strip().lower(), kv.group(2).strip()
        if k == "authentication":
            auth = v
        elif k == "encryption":
            enc = v
        elif k.startswith("bssid"):
            cur = {"ssid": ssid, "bssid": norm_mac(v), "auth": auth, "cipher": enc}
            nets.append(cur)
        elif cur is None:
            continue
        elif k == "signal":
            cur["rssi"] = percent_to_dbm(float(v.rstrip("%") or 0))
        elif k == "radio type":
            cur["phy"] = v
        elif k == "band":
            cur["band"] = v
        elif k == "channel":
            try:
                cur["channel"] = int(v)
            except ValueError:
                pass
        elif k == "connected stations":
            cur["stations"] = int(v) if v.isdigit() else None
        elif k == "channel utilization":
            m2 = re.search(r"\((\d+)\s*%\)", v)
            if m2:
                cur["utilization"] = int(m2.group(1))
    return nets


def parse_netsh_interface(text: str) -> dict | None:
    info = {}
    for line in text.splitlines():
        kv = re.match(r"^\s*([A-Za-z ()]+?)\s*:\s*(.*)$", line)
        if kv:
            info[kv.group(1).strip().lower()] = kv.group(2).strip()
    if info.get("state", "").lower() != "connected":
        return None
    return {"ssid": info.get("ssid", ""), "bssid": norm_mac(info.get("bssid") or info.get("ap bssid", "")),
            "phy": info.get("radio type", ""), "auth": info.get("authentication", ""),
            "cipher": info.get("cipher", ""),
            "rx_mbps": float(info.get("receive rate (mbps)", 0) or 0),
            "tx_mbps": float(info.get("transmit rate (mbps)", 0) or 0)}


def split_nmcli(line: str) -> list[str]:
    parts = re.split(r"(?<!\\):", line)
    return [p.replace("\\:", ":").replace("\\\\", "\\") for p in parts]


def parse_nmcli(text: str) -> list[dict]:
    """nmcli -t --escape yes -f IN-USE,BSSID,SSID,CHAN,FREQ,RATE,SIGNAL,SECURITY,MODE dev wifi list"""
    out = []
    for line in text.splitlines():
        f = split_nmcli(line)
        if len(f) < 9:
            continue
        inuse, bssid, ssid, chan, freq, rate, sig, sec, mode = f[:9]
        try:
            fmhz = float(re.sub(r"[^\d.]", "", freq) or 0)
            out.append({"connected": inuse.strip() == "*", "bssid": norm_mac(bssid), "ssid": ssid,
                        "channel": int(chan) if chan.isdigit() else None, "freq_mhz": fmhz,
                        "rate": rate, "rssi": percent_to_dbm(float(sig or 0)),
                        "security_text": "" if sec in ("", "--") else sec, "mode": mode})
        except ValueError:
            continue
    return out


def parse_iw_scan(text: str) -> list[dict]:
    """Parse `iw dev <if> scan` output (needs root)."""
    nets, cur = [], None
    section = ""
    for raw in text.splitlines():
        m = re.match(r"^BSS ([0-9a-fA-F:]{17})", raw)
        if m:
            cur = {"bssid": norm_mac(m.group(1)), "ssid": "", "connected": "associated" in raw,
                   "rsn": "", "wpa": False, "wps": False, "privacy": False, "width": 20}
            nets.append(cur)
            section = ""
            continue
        if cur is None:
            continue
        line = raw.strip()
        if raw.startswith("\t") and not raw.startswith("\t\t"):
            section = line.split(":")[0]
        if line.startswith("freq:"):
            cur["freq_mhz"] = float(line.split(":")[1].strip().split()[0])
        elif line.startswith("signal:"):
            cur["rssi"] = round(float(line.split(":")[1].split()[0]))
        elif line.startswith("SSID:"):
            cur["ssid"] = line[5:].strip()
        elif line.startswith("capability:"):
            cur["privacy"] = "Privacy" in line
        elif line.startswith("beacon interval:"):
            cur["beacon_ms"] = round(int(re.sub(r"\D", "", line.split(":")[1]) or 100) * 1.024)
        elif section == "RSN" and "Authentication suites" in line:
            cur["rsn"] = line.split(":", 1)[1].strip()
        elif section == "RSN" and "Pairwise ciphers" in line:
            cur["cipher"] = line.split(":", 1)[1].strip()
        elif section == "RSN" and "Capabilities" in line and "MFP-required" in line:
            cur["pmf"] = "required"
        elif line.startswith("WPA:"):
            cur["wpa"] = True
        elif line.startswith("WPS:"):
            cur["wps"] = True
        elif "station count:" in line:
            cur["stations"] = int(re.sub(r"\D", "", line.split(":")[1]) or 0)
        elif "channel utilisation:" in line:
            m2 = re.search(r"(\d+)/255", line)
            if m2:
                cur["utilization"] = round(int(m2.group(1)) * 100 / 255)
        elif "HE capabilities" in line:
            cur["he"] = True
        elif "VHT capabilities" in line:
            cur["vht"] = True
        elif "HT capabilities" in line:
            cur["ht"] = True
        elif "EHT capabilities" in line:
            cur["eht"] = True
        elif "channel width:" in line:
            m2 = re.search(r"\((\d+) MHz", line)
            if m2:
                cur["width"] = max(cur["width"], int(m2.group(1)))
        elif "secondary channel offset:" in line and ("above" in line or "below" in line):
            cur["width"] = max(cur["width"], 40)
    for c in nets:
        akm = c.get("rsn", "")
        if akm:
            sec = ("WPA3-Personal" if "SAE" in akm and "PSK" not in akm else
                   "WPA2/WPA3-Personal (transition)" if "SAE" in akm else
                   "OWE (Enhanced Open)" if "OWE" in akm else
                   "WPA2-Enterprise" if "IEEE 802.1X" in akm else "WPA2-Personal")
        elif c["wpa"]:
            sec = "WPA (legacy, TKIP)"
        elif c["privacy"]:
            sec = "WEP (broken)"
        else:
            sec = "Open (no encryption)"
        c["security"] = sec
        c["standard"] = ("Wi-Fi 7 (802.11be)" if c.get("eht") else "Wi-Fi 6 (802.11ax)" if c.get("he") else
                         "Wi-Fi 5 (802.11ac)" if c.get("vht") else "Wi-Fi 4 (802.11n)" if c.get("ht") else
                         "legacy (802.11a/b/g)")
    return nets


# ======================================================================
# The scanner thread
# ======================================================================
def classify_ap(ssid: str, bssid: str, extra: dict) -> str:
    s = ssid.lower()
    if extra.get("p2p") or s.startswith("direct-"):
        return "Wi-Fi Direct (printer/TV/phone)"
    if any(k in s for k in ("iphone", "android", "galaxy", "pixel", "hotspot", "redmi", "oneplus")):
        return "phone hotspot"
    if any(k in s for k in ("printer", "hp-print", "epson", "canon", "brother")):
        return "printer"
    if any(k in s for k in ("chromecast", "roku", "firetv", "[tv]", "samsung tv")):
        return "TV / streaming"
    if extra.get("hotspot2"):
        return "Passpoint hotspot"
    if mac_is_local(bssid):
        return "virtual AP / hotspot"
    return "access point"


class WifiScanner(Scanner):
    source = "wifi"
    interval = 5.0

    def __init__(self, store: DeviceStore):
        super().__init__(store)
        self.backend = ""
        self._api = None
        self._iface = None
        self._linux_iface = None

    # ---------------------------------------------------------------- setup
    def setup(self) -> None:
        if IS_WIN:
            try:
                self._api = WlanApi()
                ifs = self._api.interfaces()
                if not ifs:
                    self.store.set_status(self.source, "missing", "No WiFi adapter found.")
                    return
                self._iface = ifs[0][0]
                self.backend = f"Native WLAN API ({ifs[0][1]})"
            except OSError as e:
                self.backend = "netsh"
                self.store.log("warn", f"WLAN API unavailable ({e}); using netsh.")
        elif IS_LINUX:
            rc, out = run_cmd(["nmcli", "-t", "-f", "DEVICE,TYPE", "dev"])
            if rc == 0 and ":wifi" in out:
                self.backend = "nmcli"
            else:
                rc, out = run_cmd(["iw", "dev"])
                m = re.search(r"Interface (\S+)", out)
                if rc == 0 and m:
                    self.backend = "iw"
                    self._linux_iface = m.group(1)
                else:
                    self.store.set_status(self.source, "missing",
                                          "No WiFi tool found (install network-manager or iw).")
        else:
            self.store.set_status(self.source, "missing", f"Unsupported OS {sys.platform}")

    def teardown(self) -> None:
        if self._api:
            self._api.close()

    # ---------------------------------------------------------------- scan
    def scan_once(self) -> None:
        if not self.backend:
            return
        self.store.set_status(self.source, "scanning", self.backend)
        if self.backend.startswith("Native"):
            raw, link = self._scan_wlanapi()
        elif self.backend == "netsh":
            raw, link = self._scan_netsh()
        elif self.backend == "nmcli":
            raw, link = self._scan_nmcli()
        else:
            raw, link = self._scan_iw()

        connected = set()
        if link and link.get("bssid"):
            connected.add(link["bssid"])
        for r in raw:
            if r.get("connected"):
                connected.add(r["bssid"])
        for r in raw:
            self.store.upsert(self._to_device(r, r["bssid"] in connected))
        self.store.set_connected_only("wifi", connected)
        self.store.set_traffic(wifi_link=link or {})
        self.store.set_status(self.source, "ok", f"{len(raw)} BSSIDs via {self.backend}")

    def _scan_wlanapi(self):
        api, g = self._api, self._iface
        entries = api.bss_list(g)      # results of the previous scan
        api.trigger_scan(g)            # ask for fresh results next round
        link = api.current_connection(g)
        raw = []
        for e in entries:
            info = parse_ies(e["ies"], e["capability"])
            ssid_b = e["ssid"]
            hidden = not ssid_b or all(b == 0 for b in ssid_b)
            ch = wifi_channel(e["freq_mhz"]) or info.get("ds_channel")
            wps = info.get("wps")
            raw.append({
                "bssid": e["bssid"], "ssid": "" if hidden else ssid_b.decode("utf-8", "replace"),
                "hidden": hidden, "rssi": e["rssi"], "freq_mhz": e["freq_mhz"], "channel": ch,
                "width": info.get("width", 20), "security": info["security"], "grade": info["grade"],
                "cipher": info.get("cipher", ""), "akm": info.get("akm", ""), "pmf": info.get("pmf", ""),
                "wps": wps, "standard": info.get("standard") or generation_from_phy(e["phy"]),
                "stations": info.get("stations"), "utilization": info.get("utilization"),
                "beacon_ms": e["beacon_ms"], "country": info.get("country"),
                "chipset": info.get("chipset"), "p2p": info.get("p2p"), "hotspot2": info.get("hotspot2"),
                "ht_offset": info.get("ht_offset"),
                "ie_count": len(info.get("ies", [])), "ie_bytes": len(e["ies"]),
            })
        return raw, link

    def _scan_netsh(self):
        rc, out = run_cmd(["netsh", "wlan", "show", "networks", "mode=bssid"])
        if "location permission" in out.lower() or "requires elevation" in out.lower():
            raise PermissionError(LOCATION_MSG)
        raw = []
        for n in parse_netsh_networks(out):
            sec = f"{n.get('auth', '')}".strip()
            band = n.get("band", "")
            fb = "6 GHz" if "6" in band and "5" not in band else ("5 GHz" if "5" in band else None)
            freq = channel_to_freq(n["channel"], fb) if n.get("channel") else None
            raw.append({**n, "freq_mhz": freq, "security": sec, "grade": grade_from_text(sec),
                        "standard": generation_from_phy(n.get("phy", "")), "hidden": not n["ssid"]})
        rc2, out2 = run_cmd(["netsh", "wlan", "show", "interfaces"])
        return raw, parse_netsh_interface(out2)

    def _scan_nmcli(self):
        rc, out = run_cmd(["nmcli", "-t", "--escape", "yes", "-f",
                           "IN-USE,BSSID,SSID,CHAN,FREQ,RATE,SIGNAL,SECURITY,MODE",
                           "dev", "wifi", "list", "--rescan", "auto"], timeout=30)
        if rc != 0:
            raise OSError(out.strip()[:200])
        raw = []
        link = None
        for n in parse_nmcli(out):
            sec = n["security_text"] or "Open"
            if "WPA3" in sec and "WPA2" in sec:
                label = "WPA2/WPA3-Personal (transition)"
            elif "WPA3" in sec:
                label = "WPA3-Personal"
            elif "802.1X" in sec:
                label = "WPA2-Enterprise"
            elif "WPA2" in sec:
                label = "WPA2-Personal"
            elif "WPA1" in sec or sec.startswith("WPA"):
                label = "WPA (legacy, TKIP)"
            elif "WEP" in sec:
                label = "WEP (broken)"
            elif "OWE" in sec:
                label = "OWE (Enhanced Open)"
            else:
                label = "Open (no encryption)"
            raw.append({**n, "security": label, "grade": grade_from_text(label), "hidden": not n["ssid"]})
            if n["connected"]:
                link = {"ssid": n["ssid"], "bssid": n["bssid"], "auth": label, "rate": n["rate"]}
        return raw, link

    def _scan_iw(self):
        iface = self._linux_iface
        rc, out = run_cmd(["iw", "dev", iface, "scan"], timeout=30)
        if rc != 0:
            rc, out = run_cmd(["iw", "dev", iface, "scan", "dump"], timeout=15)
            if rc != 0:
                raise PermissionError("iw scan needs root: run with sudo, or install NetworkManager (nmcli).")
        raw = []
        link = None
        for n in parse_iw_scan(out):
            n["channel"] = wifi_channel(n.get("freq_mhz"))
            n["grade"] = grade_from_text(n["security"])
            n["hidden"] = not n["ssid"]
            raw.append(n)
            if n["connected"]:
                link = {"ssid": n["ssid"], "bssid": n["bssid"], "auth": n["security"]}
        return raw, link

    # ---------------------------------------------------------------- device
    def _to_device(self, r: dict, connected: bool) -> Device:
        bssid = r["bssid"]
        freq = r.get("freq_mhz")
        ch = r.get("channel") or wifi_channel(freq)
        band = wifi_band(freq) if freq else ("2.4 GHz" if ch and ch <= 14 else "5 GHz")
        if not freq and ch:
            freq = channel_to_freq(ch, band)
        ssid = r.get("ssid", "")
        wps = r.get("wps")
        tags = set()
        sec = r.get("security", "")
        if r.get("grade") == "F":
            tags.add("open" if "Open" in sec else "wep")
        if wps:
            tags.add("wps")
        if r.get("hidden"):
            tags.add("hidden")
        if mac_is_local(bssid):
            tags.add("randomized")
        if is_dfs_channel(ch) and band == "5 GHz":
            tags.add("dfs")
        if "TKIP" in sec or "legacy" in sec:
            tags.add("weak")
        props = {
            "ssid": ssid or "(hidden)", "bssid": bssid, "channel": ch, "freq_mhz": freq, "band": band,
            "width": r.get("width") or 20, "security": sec, "grade": r.get("grade", "?"),
            "cipher": r.get("cipher", ""), "akm": r.get("akm", ""), "pmf": r.get("pmf", ""),
            "standard": r.get("standard", ""), "stations": r.get("stations"),
            "utilization": r.get("utilization"), "beacon_ms": r.get("beacon_ms"),
            "country": r.get("country"), "chipset": r.get("chipset"), "backend": self.backend,
            "ie_count": r.get("ie_count"), "ie_bytes": r.get("ie_bytes"), "ht_offset": r.get("ht_offset"),
        }
        if isinstance(wps, dict):
            props["wps"] = wps
            maker = " ".join(x for x in (wps.get("manufacturer"), wps.get("model"),
                                         wps.get("model_number")) if x)
            if maker:
                props["wps_device"] = maker
        elif wps:
            props["wps"] = True
        wps_maker = wps.get("manufacturer", "") if isinstance(wps, dict) else ""
        oui_vendor = VENDORS.lookup(bssid)
        vendor = oui_vendor or wps_maker
        props["vendor_source"] = "MAC prefix" if oui_vendor else ("WPS" if wps_maker else "")
        return Device(kind="wifi", uid=bssid, name=ssid or "(hidden network)", rssi=r.get("rssi"),
                      vendor=vendor or "", category=classify_ap(ssid, bssid, r),
                      props={k: v for k, v in props.items() if v is not None},
                      tags=tags, connected=connected)
