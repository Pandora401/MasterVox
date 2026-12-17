"""Decode 802.11 Information Elements (IEs) from WiFi beacons.

Every WiFi access point shouts a *beacon* frame ~10 times a second. After a
fixed header the beacon is a list of Information Elements:

    [ID: 1 byte][Length: 1 byte][Data: Length bytes] [ID][Len][Data] ...

These tell your device the network name, supported speeds, security
settings, WiFi generation and much more. This module turns those raw bytes
into human-readable facts (and the GUI explains them).
"""
from __future__ import annotations

import struct

CIPHERS = {0: "group", 1: "WEP-40", 2: "TKIP", 4: "CCMP (AES)", 5: "WEP-104",
           6: "BIP", 8: "GCMP-128", 9: "GCMP-256", 10: "CCMP-256"}

AKMS = {1: "802.1X (Enterprise)", 2: "PSK", 3: "FT-802.1X", 4: "FT-PSK",
        5: "802.1X-SHA256", 6: "PSK-SHA256", 8: "SAE (WPA3)", 9: "FT-SAE",
        11: "802.1X Suite-B", 12: "802.1X Suite-B-192", 18: "OWE",
        24: "SAE-EXT-KEY (WPA3)", 25: "FT-SAE-EXT-KEY"}

# OUIs seen in vendor-specific IEs - a hint at the AP's chipset maker.
VENDOR_IE_OUI = {
    "0050F2": "Microsoft (WPA/WMM/WPS)", "506F9A": "Wi-Fi Alliance",
    "001018": "Broadcom", "00037F": "Qualcomm Atheros", "000C43": "MediaTek (Ralink)",
    "000CE7": "MediaTek", "00E04C": "Realtek", "0017F2": "Apple",
}
CHIPSET_HINT = {"001018": "Broadcom", "00037F": "Qualcomm Atheros",
                "000C43": "MediaTek/Ralink", "000CE7": "MediaTek",
                "00E04C": "Realtek", "0017F2": "Apple"}


def iter_ies(blob: bytes):
    i = 0
    n = len(blob)
    while i + 2 <= n:
        eid, ln = blob[i], blob[i + 1]
        data = blob[i + 2:i + 2 + ln]
        if len(data) < ln:
            break
        yield eid, data
        i += 2 + ln


def _suite(b: bytes) -> tuple[str, int]:
    return b[:3].hex().upper(), b[3]


def parse_rsn(data: bytes) -> dict:
    """RSN IE (ID 48) = WPA2/WPA3 security parameters."""
    out = {"group": None, "pairwise": [], "akm": [], "pmf": "no"}
    try:
        p = 2  # skip version
        if len(data) >= p + 4:
            _, t = _suite(data[p:p + 4]); out["group"] = CIPHERS.get(t, f"#{t}"); p += 4
        if len(data) >= p + 2:
            cnt = struct.unpack_from("<H", data, p)[0]; p += 2
            for _ in range(cnt):
                _, t = _suite(data[p:p + 4]); out["pairwise"].append(CIPHERS.get(t, f"#{t}")); p += 4
        if len(data) >= p + 2:
            cnt = struct.unpack_from("<H", data, p)[0]; p += 2
            for _ in range(cnt):
                oui, t = _suite(data[p:p + 4]); p += 4
                out["akm"].append(AKMS.get(t, f"AKM#{t}") if oui == "000FAC" else f"vendor AKM {oui}:{t}")
        if len(data) >= p + 2:
            caps = struct.unpack_from("<H", data, p)[0]
            if caps & 0x40:
                out["pmf"] = "required"
            elif caps & 0x80:
                out["pmf"] = "capable"
    except (struct.error, IndexError):
        pass
    return out


def parse_wpa1(data: bytes) -> dict:
    """Legacy WPA (vendor IE 00:50:F2 type 1). Same layout as RSN after the OUI."""
    r = parse_rsn(data[4:])  # skip OUI+type, then version is first 2 bytes
    r["pmf"] = "no"
    return r


WPS_ATTR = {0x1021: "manufacturer", 0x1023: "model", 0x1024: "model_number",
            0x1011: "device_name", 0x1044: "state", 0x1057: "locked"}


def parse_wps(data: bytes) -> dict:
    """WPS IE (vendor 00:50:F2 type 4): TLVs that often leak router make/model."""
    out = {}
    p = 4
    while p + 4 <= len(data):
        t, ln = struct.unpack_from(">HH", data, p)
        v = data[p + 4:p + 4 + ln]
        p += 4 + ln
        if t in WPS_ATTR:
            key = WPS_ATTR[t]
            if key in ("state", "locked"):
                out[key] = v[0] if v else None
            else:
                out[key] = v.decode("utf-8", "replace").strip("\x00 ").strip()
    return out


def security_label(rsn: dict | None, wpa: dict | None, privacy: bool) -> tuple[str, str]:
    """Return (label, grade) where grade is A (best) .. F (broken/none)."""
    if rsn:
        akm = " ".join(rsn["akm"])
        sae = "SAE" in akm
        psk = "PSK" in akm
        ent = "802.1X" in akm
        owe = "OWE" in akm
        tkip_only = rsn["pairwise"] and all(c == "TKIP" for c in rsn["pairwise"])
        if owe:
            return "OWE (Enhanced Open)", "B"
        if ent:
            return ("WPA3-Enterprise" if "Suite-B" in akm or rsn["pmf"] == "required"
                    else "WPA2-Enterprise"), "A"
        if sae and psk:
            return "WPA2/WPA3-Personal (transition)", "B"
        if sae:
            return "WPA3-Personal", "A"
        if psk:
            if tkip_only:
                return "WPA2-Personal (TKIP!)", "D"
            if wpa:
                return "WPA/WPA2-Personal (mixed)", "C"
            return "WPA2-Personal", "B"
        return "WPA2", "B"
    if wpa:
        return "WPA (legacy, TKIP)", "D"
    if privacy:
        return "WEP (broken)", "F"
    return "Open (no encryption)", "F"


def parse_ies(blob: bytes, capability: int = 0) -> dict:
    """Decode the interesting parts of a beacon. Returns a flat dict."""
    info: dict = {"ies": []}
    rsn = wpa = None
    ht = vht = he = eht = False
    width = 20
    for eid, d in iter_ies(blob):
        info["ies"].append(eid)
        if eid == 0:
            info["ssid_raw"] = d
        elif eid == 3 and d:
            info["ds_channel"] = d[0]
        elif eid == 7 and len(d) >= 2:
            info["country"] = d[:2].decode("ascii", "replace")
        elif eid == 11 and len(d) >= 3:
            info["stations"] = struct.unpack_from("<H", d, 0)[0]
            info["utilization"] = round(d[2] * 100 / 255)
        elif eid == 45:
            ht = True
        elif eid == 61 and len(d) >= 2:
            if (d[1] & 0x03) in (1, 3) and (d[1] & 0x04):
                width = max(width, 40)
                info["ht_offset"] = 1 if (d[1] & 0x03) == 1 else -1   # secondary above / below
        elif eid == 191:
            vht = True
        elif eid == 192 and d:
            cw = d[0]
            if cw == 1:
                width = max(width, 80)
                if len(d) >= 3 and d[2] and abs(d[2] - d[1]) == 8:
                    width = 160
            elif cw in (2, 3):
                width = max(width, 160)
        elif eid == 48:
            rsn = parse_rsn(d)
        elif eid == 255 and d:
            ext = d[0]
            if ext == 35:
                he = True
            elif ext == 108:
                eht = True
            elif ext == 36:
                pass  # HE operation (6 GHz width lives here; keep simple)
        elif eid == 221 and len(d) >= 4:
            oui = d[:3].hex().upper()
            typ = d[3]
            info.setdefault("vendor_ouis", set()).add(oui)
            if oui == "0050F2" and typ == 1:
                wpa = parse_wpa1(d)
            elif oui == "0050F2" and typ == 4:
                info["wps"] = parse_wps(d)
            elif oui == "506F9A" and typ == 9:
                info["p2p"] = True
            elif oui == "506F9A" and typ == 0x10:
                info["hotspot2"] = True
            if oui in CHIPSET_HINT:
                info["chipset"] = CHIPSET_HINT[oui]
    privacy = bool(capability & 0x0010)
    info["security"], info["grade"] = security_label(rsn, wpa, privacy)
    if rsn:
        info["akm"] = ", ".join(rsn["akm"])
        info["cipher"] = ", ".join(rsn["pairwise"])
        info["pmf"] = rsn["pmf"]
    elif wpa:
        info["akm"] = ", ".join(wpa["akm"])
        info["cipher"] = ", ".join(wpa["pairwise"])
        info["pmf"] = "no"
    else:
        info["cipher"] = "WEP" if privacy else "none"
        info["pmf"] = "no"
    info["standard"] = ("Wi-Fi 7 (802.11be)" if eht else "Wi-Fi 6 (802.11ax)" if he else
                        "Wi-Fi 5 (802.11ac)" if vht else "Wi-Fi 4 (802.11n)" if ht else
                        "legacy (802.11a/b/g)")
    info["width"] = width
    if "vendor_ouis" in info:
        info["vendor_ouis"] = sorted(info["vendor_ouis"])
    return info


def generation_from_phy(phy: str) -> str:
    phy = (phy or "").lower()
    for k, v in (("be", "Wi-Fi 7 (802.11be)"), ("ax", "Wi-Fi 6 (802.11ax)"),
                 ("ac", "Wi-Fi 5 (802.11ac)"), ("11n", "Wi-Fi 4 (802.11n)"),
                 ("802.11n", "Wi-Fi 4 (802.11n)"), ("11g", "802.11g"),
                 ("11a", "802.11a"), ("11b", "802.11b")):
        if k in phy:
            return v
    return phy or "?"


def grade_from_text(sec: str) -> str:
    s = (sec or "").upper()
    if not s or s in ("--", "OPEN", "NONE") or "OPEN" in s and "OWE" not in s and "ENHANCED" not in s:
        return "F"
    if "WEP" in s:
        return "F"
    if "OWE" in s or "ENHANCED OPEN" in s:
        return "B"
    if "WPA3" in s and ("WPA2" in s or "TRANSITION" in s):
        return "B"
    if "WPA3" in s or "SAE" in s:
        return "A"
    if "ENTERPRISE" in s or "802.1X" in s:
        return "A"
    if "WPA2" in s or "RSN" in s:
        return "B"
    if "WPA" in s:
        return "D"
    return "?"
