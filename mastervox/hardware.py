"""Hardware Lab: optional radios beyond WiFi/Bluetooth.

Your laptop's WiFi/BT chip can only hear 2.4/5/6 GHz WiFi and Bluetooth.
To see other parts of the spectrum you need extra (cheap!) hardware. Each
LabModule here either drives such hardware through a well-known open-source
tool, or - for things a PC can't receive at all - explains how you could.

Runnable modules:
  rtl433     RTL-SDR dongle + `rtl_433`   -> 315/433/868/915 MHz sensors
  adsb       RTL-SDR + dump1090/readsb   -> aircraft at 1090 MHz
  meshtastic LoRa board + meshtastic     -> LoRa mesh nodes (868/915 MHz)
  vendordb   download MAC vendor table   -> names manufacturers of MACs
"""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
import urllib.request
from collections import deque

from .models import Device, DeviceStore
from .rf import DATA_DIR, VENDORS
from .scanners.base import _NO_WINDOW


class LabModule:
    key = "base"
    title = "Module"
    band = ""
    hardware = ""
    cost = ""
    lesson = None
    runnable = False
    options: dict[str, list[str]] = {}
    summary = ""

    def __init__(self):
        self.log_lines: deque[str] = deque(maxlen=300)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.running = False

    def log(self, text: str) -> None:
        self.log_lines.append(time.strftime("%H:%M:%S ") + text.rstrip())

    def detect(self) -> tuple[bool, str]:
        return False, "Information only - no PC driver."

    def start(self, store: DeviceStore, options: dict) -> None:
        if self.running:
            return
        self._stop.clear()
        self.running = True
        self._thread = threading.Thread(target=self._safe_run, args=(store, options), daemon=True)
        self._thread.start()

    def _safe_run(self, store, options):
        try:
            self.run(store, options)
        except Exception as e:
            self.log(f"ERROR {type(e).__name__}: {e}")
        finally:
            self.running = False

    def run(self, store: DeviceStore, options: dict) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        self._stop.set()


# --------------------------------------------------------------------------
class Rtl433Module(LabModule):
    key = "rtl433"
    title = "Sub-GHz sensors (RTL-SDR)"
    band = "315 / 433.92 / 868 / 915 MHz ISM"
    hardware = "RTL-SDR Blog V4 (or any RTL2832U dongle) + rtl_433 software"
    cost = "~$30-40"
    lesson = "sdr"
    runnable = True
    options = {"frequency": ["433.92M", "868M", "915M", "315M", "345M"]}
    summary = ("Decodes 200+ kinds of simple radio gadgets: weather stations, pool & "
               "freezer thermometers, tyre-pressure sensors (TPMS), doorbells, energy meters, "
               "soil sensors. They use cheap OOK/FSK modulation in licence-free ISM bands.")

    def __init__(self):
        super().__init__()
        self.proc = None

    def detect(self):
        exe = shutil.which("rtl_433")
        return (True, f"rtl_433 found: {exe}") if exe else \
               (False, "rtl_433 not found. Install it (Windows: github.com/merbanan/rtl_433 releases; "
                       "Linux: sudo apt install rtl-433) and plug in an RTL-SDR (Windows needs the WinUSB driver via Zadig).")

    def run(self, store, options):
        exe = shutil.which("rtl_433")
        if not exe:
            self.log("rtl_433 not installed.")
            return
        freq = options.get("frequency", "433.92M")
        args = [exe, "-f", freq, "-F", "json", "-M", "level", "-M", "time:unix"]
        self.log("$ " + " ".join(args))
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     bufsize=1, creationflags=_NO_WINDOW, errors="replace")
        store.set_status("rtl433", "ok", f"listening on {freq}")
        try:
            for line in self.proc.stdout:
                if self._stop.is_set():
                    break
                line = line.strip()
                if not line.startswith("{"):
                    if line:
                        self.log(line)
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                model = d.get("model", "unknown")
                uid = f"{model}/{d.get('id', '?')}/{d.get('channel', '')}"
                props = {k: v for k, v in d.items() if k not in ("time",)}
                props["frequency"] = d.get("freq", freq)
                store.upsert(Device(kind="sdr", uid=uid, name=model, category="ISM sensor",
                                    props=props, rssi=None))
                bits = ", ".join(f"{k}={v}" for k, v in d.items()
                                 if k in ("temperature_C", "humidity", "pressure_kPa", "battery_ok", "id", "channel"))
                self.log(f"{model}: {bits}  rssi {d.get('rssi', '?')} dB")
        finally:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
            store.set_status("rtl433", "off", "stopped")
            self.log("stopped")

    def stop(self):
        super().stop()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


# --------------------------------------------------------------------------
class AdsbModule(LabModule):
    key = "adsb"
    title = "Aircraft (ADS-B 1090 MHz)"
    band = "1090 MHz"
    hardware = "RTL-SDR + dump1090-fa / readsb (+ a 1090 MHz antenna helps)"
    cost = "~$30-60"
    lesson = "adsb"
    runnable = True
    options = {"url": ["http://127.0.0.1:8080/data/aircraft.json",
                       "http://127.0.0.1/tar1090/data/aircraft.json",
                       "http://127.0.0.1/skyaware/data/aircraft.json",
                       "http://127.0.0.1:8080/dump1090/data/aircraft.json"]}
    summary = ("Airliners broadcast their identity, position, altitude and speed twice a second "
               "on 1090 MHz, unencrypted. Run dump1090 or readsb with your SDR and MasterVox reads "
               "its aircraft.json feed.")

    def detect(self):
        for exe in ("dump1090", "dump1090-fa", "readsb"):
            if shutil.which(exe):
                return True, f"{exe} found - start it, then press Start here."
        return False, "dump1090/readsb not found. If it runs on another machine, set the URL and press Start."

    def run(self, store, options):
        url = options.get("url") or self.options["url"][0]
        self.log(f"polling {url}")
        while not self._stop.is_set():
            try:
                with urllib.request.urlopen(url, timeout=3) as r:
                    data = json.loads(r.read().decode("utf-8", "replace"))
                planes = data.get("aircraft", [])
                for a in planes:
                    hexid = a.get("hex", "?").upper()
                    flight = (a.get("flight") or "").strip()
                    store.upsert(Device(kind="adsb", uid=hexid, name=flight or hexid, category="aircraft",
                                        props={k: a[k] for k in ("alt_baro", "gs", "track", "lat", "lon",
                                                                 "squawk", "category", "rssi", "messages")
                                               if k in a}))
                store.set_status("adsb", "ok", f"{len(planes)} aircraft")
                self.log(f"{len(planes)} aircraft in feed")
            except Exception as e:
                self.log(f"feed error: {e}")
                store.set_status("adsb", "error", str(e)[:120])
            self._stop.wait(2)


# --------------------------------------------------------------------------
class MeshtasticModule(LabModule):
    key = "meshtastic"
    title = "LoRa mesh (Meshtastic)"
    band = "868 MHz (EU) / 915 MHz (US) / 433 MHz"
    hardware = "Meshtastic-flashed LoRa board (Heltec V3, LilyGO T-Beam, RAK WisBlock) via USB"
    cost = "~$20-40"
    lesson = "lora"
    runnable = True
    options = {"port": ["auto"]}
    summary = ("LoRa uses chirp spread spectrum to send tiny messages many km at milliwatts. "
               "Meshtastic turns cheap LoRa boards into an off-grid text mesh; MasterVox shows "
               "every node your board hears, with signal-to-noise ratio and hop count.")

    def detect(self):
        try:
            import meshtastic  # noqa: F401
        except ImportError:
            return False, "pip install meshtastic   then plug in a Meshtastic board via USB."
        try:
            from meshtastic.util import findPorts
            ports = findPorts(True)
            if ports:
                self.options = {"port": ["auto"] + list(ports)}
                return True, f"Meshtastic device on {', '.join(ports)}"
        except Exception:
            pass
        return False, "meshtastic installed, but no board detected on USB."

    def run(self, store, options):
        import meshtastic.serial_interface
        from pubsub import pub
        port = options.get("port")
        port = None if port in (None, "", "auto") else port

        def on_receive(packet, interface):
            frm = packet.get("fromId") or str(packet.get("from"))
            dec = packet.get("decoded", {})
            hops = None
            if "hopStart" in packet and "hopLimit" in packet:
                hops = packet["hopStart"] - packet["hopLimit"]
            store.upsert(Device(kind="lora", uid=frm, name=frm, rssi=packet.get("rxRssi"),
                                category="LoRa node",
                                props={"snr": packet.get("rxSnr"), "last_packet": dec.get("portnum"),
                                       "hops": hops, "channel_hash": packet.get("channel")}))
            self.log(f"{frm}: {dec.get('portnum', 'encrypted')}  RSSI {packet.get('rxRssi')} dBm  "
                     f"SNR {packet.get('rxSnr')} dB  hops {hops}")

        self._listener = on_receive          # pubsub holds weak refs: keep it alive
        pub.subscribe(on_receive, "meshtastic.receive")
        self.log(f"connecting to {port or 'auto-detected port'}...")
        iface = meshtastic.serial_interface.SerialInterface(devPath=port)
        store.set_status("meshtastic", "ok", "connected")
        try:
            while not self._stop.is_set():
                for nid, n in (iface.nodes or {}).items():
                    u = n.get("user", {})
                    store.upsert(Device(kind="lora", uid=nid, name=u.get("longName") or nid,
                                        category=u.get("hwModel", "LoRa node"),
                                        props={"short": u.get("shortName"), "snr": n.get("snr"),
                                               "hops": n.get("hopsAway"),
                                               "last_heard": n.get("lastHeard"),
                                               "has_position": bool(n.get("position"))}))
                self._stop.wait(5)
        finally:
            try:
                pub.unsubscribe(on_receive, "meshtastic.receive")
                iface.close()
            except Exception:
                pass
            store.set_status("meshtastic", "off", "stopped")


# --------------------------------------------------------------------------
class VendorDbModule(LabModule):
    key = "vendordb"
    title = "MAC vendor database"
    band = "(utility)"
    hardware = "none - downloads Wireshark's 'manuf' file (~2 MB) once"
    cost = "free"
    lesson = "mac"
    runnable = True
    summary = ("The first 3 bytes of a MAC address (the OUI) identify the manufacturer. "
               "Download the table once and MasterVox will name router and LAN device makers.")

    def detect(self):
        if VENDORS.table:
            return True, f"{len(VENDORS.table):,} prefixes loaded from {VENDORS.source}"
        return False, "No vendor table yet - press Start to download it."

    def run(self, store, options):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        dest = DATA_DIR / "manuf"
        self.log(f"downloading {VENDORS.MANUF_URL}")
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(VENDORS.MANUF_URL, timeout=30) as r, open(tmp, "wb") as fh:
            shutil.copyfileobj(r, fh)
        tmp.replace(dest)
        VENDORS.reload()
        self.log(f"done: {len(VENDORS.table):,} prefixes. New scans will show vendors.")


# --------------------------------------------------------------------------
class InfoModule(LabModule):
    def __init__(self, key, title, band, hardware, cost, lesson, summary):
        super().__init__()
        self.key, self.title, self.band, self.hardware = key, title, band, hardware
        self.cost, self.lesson, self.summary = cost, lesson, summary


def all_modules() -> list[LabModule]:
    return [
        Rtl433Module(), AdsbModule(), MeshtasticModule(), VendorDbModule(),
        InfoModule("lifi", "LiFi (light communication)", "~400-800 THz visible / IR",
                   "LiFi access point + USB LiFi dongle (pureLiFi, Oledcomm) - or DIY: an LED + photodiode on an Arduino",
                   "DIY ~$10, commercial $$$", "lifi",
                   "LiFi sends data by flickering LEDs millions of times a second - too fast for eyes, "
                   "easy for a photodiode. A PC's WiFi card can't see light, and a webcam is far too slow. "
                   "A commercial LiFi dongle simply appears as a network adapter, so its traffic would show "
                   "in the Data Flow view. DIY: blink an LED from one Arduino and read it with a photodiode on another."),
        InfoModule("zigbee", "Zigbee / Thread / Matter", "2.4 GHz (IEEE 802.15.4)",
                   "nRF52840 dongle with sniffer firmware, or Sonoff ZBDongle-E + Wireshark", "~$10-25", "zigbee",
                   "Smart bulbs, sensors and locks use 802.15.4 - same 2.4 GHz band as WiFi but a different "
                   "radio standard your WiFi chip can't decode. A $10 nRF52840 dongle can sniff it into Wireshark."),
        InfoModule("nfc", "NFC / RFID", "125 kHz, 13.56 MHz, 860-960 MHz (UHF)",
                   "USB NFC reader (ACR122U), Proxmark3, or your phone's NFC", "~$40+", "nfc",
                   "Contactless cards, passports, door badges and tickets. Works by magnetic induction over "
                   "a few cm. Only ever read cards you own."),
        InfoModule("subghz", "Sub-GHz remotes", "300-928 MHz",
                   "RTL-SDR (receive) / HackRF or Flipper Zero (RX+TX)", "$30-$350", "sdr",
                   "Garage doors, car key fobs, wireless doorbells, weather stations. Receiving is fine; "
                   "transmitting/replaying is regulated - only on your own gear, within the law."),
        InfoModule("uwb", "Ultra-Wideband (UWB)", "6-8.5 GHz",
                   "UWB dev board (Qorvo DWM3000) - phones with U1/U2 chips", "~$50", "uwb",
                   "UWB measures time-of-flight with ~10 cm precision: AirTag precision finding, digital "
                   "car keys. It spreads energy so thinly it looks like noise to other radios."),
        InfoModule("gnss", "GPS / GNSS", "1.2 / 1.575 GHz",
                   "USB GPS receiver (u-blox) - shows NMEA sentences over serial", "~$15", "gnss",
                   "Satellites 20,000 km up broadcast precise time. Signals arrive ~20 dB BELOW the noise "
                   "floor; receivers dig them out with spread-spectrum correlation."),
        InfoModule("cellular", "Cellular (2G-5G)", "600 MHz - 40 GHz",
                   "SDR to *observe* public broadcast channels (e.g. LTE cell search tools)", "$30+", "cellular",
                   "Phones talk to towers with licensed spectrum. You can legally observe public cell "
                   "broadcast info; intercepting calls/data is illegal almost everywhere."),
    ]
