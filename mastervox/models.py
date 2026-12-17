"""Core data model: every thing we detect becomes a Device in a DeviceStore."""
from __future__ import annotations

import copy
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

# Kinds of things we can detect. Each has a colour and a label in the GUI.
KINDS = {
    "wifi": "WiFi AP",
    "ble": "Bluetooth LE",
    "bt": "Bluetooth (paired)",
    "lan": "LAN device",
    "sdr": "SDR sensor",
    "lora": "LoRa node",
    "adsb": "Aircraft (ADS-B)",
}


@dataclass
class Device:
    kind: str                      # one of KINDS
    uid: str                       # unique id inside its kind (BSSID, MAC...)
    name: str = ""
    rssi: float | None = None      # received signal strength, dBm
    vendor: str = ""
    category: str = ""             # router, phone, headphones, tracker ...
    props: dict[str, Any] = field(default_factory=dict)
    tags: set[str] = field(default_factory=set)
    connected: bool = False        # is THIS computer connected to it?
    simulated: bool = False        # demo-mode device
    seen_count: int = 1            # how many times we've heard it (beacons/adverts)
    first_seen: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    history: deque = field(default_factory=lambda: deque(maxlen=180))

    @property
    def key(self) -> tuple[str, str]:
        return (self.kind, self.uid)

    @property
    def label(self) -> str:
        return self.name or self.uid

    def age(self, now: float | None = None) -> float:
        return (now or time.time()) - self.last_seen


@dataclass
class Event:
    t: float
    level: str        # info | good | warn | alert | learn
    text: str
    lesson: str | None = None


class DeviceStore:
    """Thread-safe store shared by scanner threads and the GUI thread.

    Scanner threads call upsert()/log()/set_status(); the GUI only ever reads
    via snapshot() so Tk widgets are never touched from another thread.
    """

    STALE_AFTER = {"wifi": 60, "ble": 45, "bt": 120, "lan": 600,
                   "sdr": 600, "lora": 3600, "adsb": 120}

    def __init__(self):
        self._lock = threading.RLock()
        self._devices: dict[tuple[str, str], Device] = {}
        self._events: deque[Event] = deque(maxlen=400)
        self._event_seq = 0
        self.status: dict[str, tuple[str, str]] = {}   # source -> (state, msg)
        self.traffic: dict[str, Any] = {}
        self._seen_once: set[tuple[str, str]] = set()
        self._warned: set[str] = set()

    # ---- writes (any thread) -------------------------------------------
    def upsert(self, dev: Device) -> bool:
        """Insert or merge a device. Returns True if it is brand new."""
        now = time.time()
        with self._lock:
            old = self._devices.get(dev.key)
            if old is None:
                dev.first_seen = dev.first_seen or now
                dev.last_seen = now
                if dev.rssi is not None:
                    dev.history.append((now, dev.rssi))
                self._devices[dev.key] = dev
                is_new = dev.key not in self._seen_once
                self._seen_once.add(dev.key)
                return is_new
            # merge into existing so history / first_seen survive
            old.last_seen = now
            old.seen_count += 1
            if dev.name:
                old.name = dev.name
            if dev.rssi is not None:
                old.rssi = dev.rssi
                if not old.history or now - old.history[-1][0] >= 0.5:
                    old.history.append((now, dev.rssi))
            if dev.vendor:
                old.vendor = dev.vendor
            if dev.category:
                old.category = dev.category
            old.props.update(dev.props)
            old.tags = set(dev.tags)
            old.connected = dev.connected
            old.simulated = dev.simulated
            return False

    def set_connected_only(self, kind: str, uids: set[str]) -> None:
        with self._lock:
            for d in self._devices.values():
                if d.kind == kind:
                    d.connected = d.uid in uids

    def remove_simulated(self) -> None:
        with self._lock:
            for k in [k for k, d in self._devices.items() if d.simulated]:
                del self._devices[k]

    def prune(self) -> None:
        now = time.time()
        with self._lock:
            for k in [k for k, d in self._devices.items()
                      if now - d.last_seen > self.STALE_AFTER.get(d.kind, 120)
                      and not d.connected]:
                del self._devices[k]

    def log(self, level: str, text: str, lesson: str | None = None,
            once_key: str | None = None) -> None:
        with self._lock:
            if once_key:
                if once_key in self._warned:
                    return
                self._warned.add(once_key)
            self._events.append(Event(time.time(), level, text, lesson))
            self._event_seq += 1

    def set_status(self, source: str, state: str, msg: str = "") -> None:
        """state: ok | scanning | blocked | missing | error | off"""
        with self._lock:
            self.status[source] = (state, msg)

    def set_traffic(self, **kw) -> None:
        with self._lock:
            self.traffic.update(kw)

    # ---- reads (GUI thread) --------------------------------------------
    def snapshot(self) -> list[Device]:
        with self._lock:
            out = []
            for d in self._devices.values():
                c = copy.copy(d)
                c.props = dict(d.props)
                c.tags = set(d.tags)
                c.history = deque(d.history, maxlen=d.history.maxlen)
                out.append(c)
            return out

    def get(self, key) -> Device | None:
        with self._lock:
            d = self._devices.get(key)
            if d is None:
                return None
            c = copy.copy(d)
            c.props = dict(d.props)
            c.history = deque(d.history, maxlen=d.history.maxlen)
            return c

    def events_since(self, seq: int) -> tuple[int, list[Event]]:
        with self._lock:
            n_new = self._event_seq - seq
            if n_new <= 0:
                return self._event_seq, []
            evs = list(self._events)[-min(n_new, len(self._events)):]
            return self._event_seq, evs

    def status_copy(self) -> dict[str, tuple[str, str]]:
        with self._lock:
            return dict(self.status)

    def traffic_copy(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self.traffic)
