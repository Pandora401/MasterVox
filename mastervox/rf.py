"""Radio maths and lookup helpers (pure functions, no I/O except vendor DB)."""
from __future__ import annotations

import math
import os
import re
from pathlib import Path

C = 299_792_458.0  # speed of light, m/s

DATA_DIR = Path(__file__).resolve().parent / "data"


# ---------------------------------------------------------------- frequency
def wifi_channel(freq_mhz: float | None) -> int | None:
    if not freq_mhz:
        return None
    f = int(round(freq_mhz))
    if f == 2484:
        return 14
    if 2412 <= f <= 2472:
        return (f - 2407) // 5
    if 5150 <= f <= 5895:
        return (f - 5000) // 5
    if 5955 <= f <= 7115:
        return (f - 5950) // 5
    return None


def wifi_band(freq_mhz: float | None) -> str:
    if not freq_mhz:
        return "?"
    if freq_mhz < 3000:
        return "2.4 GHz"
    if freq_mhz < 5930:
        return "5 GHz"
    return "6 GHz"


def channel_to_freq(channel: int, band: str | None = None) -> int | None:
    if band == "6 GHz":
        return 5950 + channel * 5
    if channel == 14:
        return 2484
    if 1 <= channel <= 13 and band != "5 GHz":
        return 2407 + channel * 5
    if 32 <= channel <= 177:
        return 5000 + channel * 5
    return None


def is_dfs_channel(channel: int | None) -> bool:
    """5 GHz channels where the AP must listen for radar before using them."""
    return channel is not None and 52 <= channel <= 144


def wavelength_m(freq_hz: float) -> float:
    return C / freq_hz


def human_length(m: float) -> str:
    if m >= 1000:
        return f"{m / 1000:.3g} km"
    if m >= 1:
        return f"{m:.3g} m"
    if m >= 0.01:
        return f"{m * 100:.3g} cm"
    if m >= 1e-3:
        return f"{m * 1000:.3g} mm"
    if m >= 1e-6:
        return f"{m * 1e6:.3g} µm"
    return f"{m * 1e9:.3g} nm"


def human_freq(hz: float) -> str:
    for unit, div in (("PHz", 1e15), ("THz", 1e12), ("GHz", 1e9), ("MHz", 1e6), ("kHz", 1e3)):
        if hz >= div:
            return f"{hz / div:.4g} {unit}"
    return f"{hz:.0f} Hz"


def human_rate(bps: float) -> str:
    """bytes per second -> human string."""
    for unit, div in (("GB/s", 1e9), ("MB/s", 1e6), ("KB/s", 1e3)):
        if bps >= div:
            return f"{bps / div:.1f} {unit}"
    return f"{bps:.0f} B/s"


# ---------------------------------------------------------------- signal
def percent_to_dbm(pct: float) -> int:
    """Windows/NetworkManager 'signal %' is a linear map of roughly -100..-50 dBm."""
    return int(round(pct / 2 - 100))


def dbm_to_mw(dbm: float) -> float:
    return 10 ** (dbm / 10)


def signal_quality(rssi: float | None) -> tuple[str, str]:
    """Return (word, explanation) for an RSSI in dBm."""
    if rssi is None:
        return "unknown", "No signal reading."
    if rssi >= -50:
        return "Excellent", "Very close or line-of-sight. Max speeds possible."
    if rssi >= -60:
        return "Very good", "Strong signal; high data rates are reliable."
    if rssi >= -67:
        return "Good", "-67 dBm is the usual target for reliable video calls."
    if rssi >= -75:
        return "Fair", "Usable for browsing; speeds drop, retries increase."
    if rssi >= -85:
        return "Weak", "Far away or behind walls; connection would be unreliable."
    return "Very weak", "Near the noise floor (~-95 dBm); barely detectable."


def estimate_distance(rssi: float | None, kind: str = "wifi",
                      freq_mhz: float | None = None,
                      tx_power: float | None = None, n: float = 2.7) -> float | None:
    """Log-distance path-loss model:  d = 10 ^ ((P1m - RSSI) / (10 n)).

    P1m is the RSSI you'd expect at 1 metre. n is the path-loss exponent:
    2.0 in free space, ~2.7-3.5 indoors with walls/people. This is a rough
    guess - reflections and obstacles can easily make it 2-3x wrong.
    """
    if rssi is None:
        return None
    if kind in ("ble", "bt"):
        p1m = tx_power if (tx_power is not None and -100 < tx_power < -20) else -59.0
    else:
        p1m = -38.0 if (freq_mhz or 2400) < 3000 else -45.0
    d = 10 ** ((p1m - rssi) / (10 * n))
    return max(0.1, min(d, 300.0))


def free_space_path_loss_db(distance_m: float, freq_mhz: float) -> float:
    """FSPL(dB) = 20log10(d_km) + 20log10(f_MHz) + 32.44"""
    return 20 * math.log10(max(distance_m, 0.01) / 1000) + 20 * math.log10(freq_mhz) + 32.44


# ---------------------------------------------------------------- MAC
def norm_mac(mac: str) -> str:
    h = re.sub(r"[^0-9A-Fa-f]", "", mac or "")
    if len(h) != 12:
        return (mac or "").upper()
    return ":".join(h[i:i + 2] for i in range(0, 12, 2)).upper()


def mac_is_local(mac: str) -> bool:
    """Locally-administered bit (0x02 of first octet) => randomised/virtual MAC."""
    try:
        return bool(int(norm_mac(mac)[:2], 16) & 0x02)
    except ValueError:
        return False


def mac_is_multicast(mac: str) -> bool:
    try:
        return bool(int(norm_mac(mac)[:2], 16) & 0x01)
    except ValueError:
        return False


def ble_random_subtype(mac: str) -> str:
    """For a BLE *random* address the top two bits say what kind it is."""
    try:
        top = int(norm_mac(mac)[:2], 16) >> 6
    except ValueError:
        return ""
    return {0b11: "static random (fixed until power-cycle)",
            0b01: "resolvable private (rotates ~15 min, owner can resolve)",
            0b00: "non-resolvable private (rotates, untrackable)"}.get(top, "reserved")


class VendorDB:
    """MAC prefix -> manufacturer. Loads whatever database is available.

    No database ships with MasterVox (it's ~2 MB and changes weekly). We use a
    Wireshark 'manuf' file or IEEE oui.txt if found on the system, or one you
    download from the Lab tab into mastervox/data/manuf.
    """
    CANDIDATES = [
        DATA_DIR / "manuf",
        Path("/usr/share/wireshark/manuf"),
        Path("/usr/share/ieee-data/oui.txt"),
        Path("/usr/share/misc/oui.txt"),
        Path("/usr/share/nmap/nmap-mac-prefixes"),
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Wireshark" / "manuf",
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Nmap" / "nmap-mac-prefixes",
    ]
    MANUF_URL = "https://www.wireshark.org/download/automated/data/manuf"

    def __init__(self):
        self.table: dict[str, str] = {}
        self.source = ""
        self.reload()

    def reload(self) -> None:
        for p in self.CANDIDATES:
            try:
                if p.is_file():
                    self._load(p)
                    if self.table:
                        self.source = str(p)
                        return
            except OSError:
                continue

    def _load(self, path: Path) -> None:
        tbl: dict[str, str] = {}
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.strip() or line.startswith("#"):
                    continue
                m = re.match(r"^([0-9A-Fa-f]{2})[:\-]?([0-9A-Fa-f]{2})[:\-]?([0-9A-Fa-f]{2})(?:\s|\t)+(?:\(hex\)\s+)?(.+)$", line)
                if not m:
                    continue
                if "/" in line.split()[0]:      # skip sub-allocated ranges
                    continue
                prefix = (m.group(1) + m.group(2) + m.group(3)).upper()
                name = m.group(4).strip().split("\t")[-1].strip()
                tbl.setdefault(prefix, name)
        self.table = tbl

    def lookup(self, mac: str) -> str:
        if not self.table or not mac:
            return ""
        h = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()
        if len(h) < 6 or mac_is_local(mac):
            return ""
        return self.table.get(h[:6], "")


VENDORS = VendorDB()


# ---------------------------------------------------------------- ports
PORT_SERVICES = {
    20: "FTP-data", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS",
    67: "DHCP", 80: "HTTP", 110: "POP3", 123: "NTP", 137: "NetBIOS",
    143: "IMAP", 161: "SNMP", 443: "HTTPS", 445: "SMB", 465: "SMTPS",
    587: "SMTP", 853: "DNS-over-TLS", 993: "IMAPS", 995: "POP3S",
    1194: "OpenVPN", 1883: "MQTT", 1900: "SSDP/UPnP", 3389: "RDP",
    3478: "STUN (calls)", 5222: "XMPP", 5228: "Google Play", 5353: "mDNS",
    5223: "Apple Push", 8080: "HTTP-alt", 8443: "HTTPS-alt", 8883: "MQTT-TLS",
    19302: "Google Meet", 27017: "MongoDB", 51820: "WireGuard",
}

ENCRYPTED_PORTS = {22, 443, 465, 853, 993, 995, 1194, 5223, 8443, 8883, 51820}


def port_service(port: int) -> str:
    return PORT_SERVICES.get(port, f"port {port}")
