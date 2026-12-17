"""Bluetooth scanners.

BleScanner     - listens to BLE advertisements with `bleak` (Windows WinRT,
                 Linux BlueZ, macOS CoreBluetooth). Passive listening; 'active'
                 mode additionally asks devices for a scan response (their
                 name), which is what your phone's Bluetooth menu does too.
PairedBtScanner- lists Bluetooth devices paired with THIS computer and
                 whether they are connected right now (e.g. your headset).
"""
from __future__ import annotations

import asyncio
import re
import time

from ..models import Device, DeviceStore
from ..rf import mac_is_local, norm_mac
from .base import IS_LINUX, IS_WIN, Scanner, run_cmd
from .ble_decode import decode


def _address_type(adv) -> str | None:
    """Public vs random address - bleak hides it in platform-specific data."""
    pd = getattr(adv, "platform_data", None)
    if not pd or len(pd) < 2:
        return None
    raw = pd[1]
    try:  # Windows: RawAdvData(adv=BluetoothLEAdvertisementReceivedEventArgs, scan=...)
        ev = raw.adv or raw.scan
        t = int(ev.bluetooth_address_type)
        return {0: "public", 1: "random"}.get(t)
    except Exception:
        pass
    try:  # Linux BlueZ: (path, props dict)
        return raw.get("AddressType")
    except Exception:
        return None


def _connectable(adv) -> bool | None:
    pd = getattr(adv, "platform_data", None)
    try:
        ev = pd[1].adv or pd[1].scan
        return bool(ev.is_connectable)
    except Exception:
        return None


class BleScanner(Scanner):
    source = "ble"
    interval = 1.0

    def __init__(self, store: DeviceStore):
        super().__init__(store)
        self.packets = 0

    def run(self) -> None:
        try:
            import bleak  # noqa: F401
        except ImportError:
            self.store.set_status(self.source, "missing", "pip install bleak  (needed for Bluetooth LE)")
            return
        while not self.stopped:
            try:
                asyncio.run(self._main())
            except Exception as e:
                msg = str(e) or type(e).__name__
                if "turned off" in msg.lower() or "radio" in msg.lower() or "not powered" in msg.lower():
                    self.store.set_status(self.source, "blocked", "Bluetooth is turned off.")
                else:
                    self.store.set_status(self.source, "error", f"{type(e).__name__}: {msg}"[:200])
            self._stop_evt.wait(5)   # retry later (e.g. user turns BT on)

    async def _main(self) -> None:
        from bleak import BleakScanner

        def on_adv(device, adv):
            self.packets += 1
            if self.paused:
                return
            addr = norm_mac(device.address)
            info = decode(adv.local_name, dict(adv.manufacturer_data or {}),
                          dict(adv.service_data or {}), list(adv.service_uuids or []), adv.tx_power)
            atype = _address_type(adv)
            tags = set(info["tags"])
            if atype == "random" or (atype is None and mac_is_local(addr)):
                tags.add("randomized")
            props = {
                "address": addr, "address_type": atype or "unknown",
                "tx_power": adv.tx_power, "services": info["services"],
                "facts": info["facts"], "beacon": info["beacon"] or None,
                "mfg_ids": [f"0x{k:04X}" for k in (adv.manufacturer_data or {})],
                "raw_mfg": {f"0x{k:04X}": v.hex() for k, v in (adv.manufacturer_data or {}).items()},
                "connectable": _connectable(adv), "packets": None,
            }
            self.store.upsert(Device(
                kind="ble", uid=addr, name=adv.local_name or "", rssi=adv.rssi,
                vendor=info["vendor"], category=info["category"],
                props={k: v for k, v in props.items() if v not in (None, [], {}, "")},
                tags=tags))

        scanner = BleakScanner(detection_callback=on_adv, scanning_mode="active")
        await scanner.start()
        self.store.set_status(self.source, "ok", "listening on BLE channels 37/38/39")
        last = time.time()
        try:
            while not self.stopped:
                await asyncio.sleep(0.5)
                if time.time() - last > 2:
                    rate = self.packets / (time.time() - last)
                    self.store.set_traffic(ble_pps=rate)
                    self.packets = 0
                    last = time.time()
        finally:
            await scanner.stop()


# ---------------------------------------------------------------------------
_PS_PAIRED = r"""
$ErrorActionPreference = 'SilentlyContinue'
Get-PnpDevice -Class Bluetooth | Where-Object { $_.InstanceId -match '^(BTHENUM|BTHLE)\\DEV_' } | ForEach-Object {
  $c = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName '{83DA6326-97A6-4088-9453-A1923F573B29} 15').Data
  "{0}|{1}|{2}" -f $_.InstanceId, $_.FriendlyName, $c
}
"""


class PairedBtScanner(Scanner):
    source = "bt"
    interval = 15.0

    def scan_once(self) -> None:
        devs = self._windows() if IS_WIN else self._linux() if IS_LINUX else []
        connected = set()
        for mac, name, conn, le in devs:
            low = name.lower()
            cat = ("headphones" if any(k in low for k in ("head", "bud", "pod", "ear", "blackshark", "wh-", "jbl"))
                   else "keyboard/mouse/gamepad" if any(k in low for k in ("mouse", "keyboard", "controller", "xbox"))
                   else "phone" if any(k in low for k in ("phone", "galaxy", "pixel")) else "paired device")
            if conn:
                connected.add(mac)
            self.store.upsert(Device(kind="bt", uid=mac, name=name, category=cat, connected=bool(conn),
                                     props={"address": mac, "paired": True,
                                            "transport": "LE" if le else "Classic (BR/EDR)",
                                            "connected": "yes" if conn else "no"}))
        self.store.set_connected_only("bt", connected)
        self.store.set_status(self.source, "ok", f"{len(devs)} paired, {len(connected)} connected")

    def _windows(self):
        rc, out = run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_PAIRED], timeout=30)
        res = {}
        for line in out.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 3:
                continue
            m = re.search(r"DEV_([0-9A-F]{12})", parts[0], re.I)
            if not m:
                continue
            mac = norm_mac(m.group(1))
            conn = parts[2].strip().lower() == "true"
            le = parts[0].upper().startswith("BTHLE")
            if mac in res:
                conn = conn or res[mac][2]
            res[mac] = (mac, parts[1].strip(), conn, le)
        return list(res.values())

    def _linux(self):
        rc, out = run_cmd(["bluetoothctl", "devices", "Paired"])
        if rc != 0 or "Device" not in out:
            rc, out = run_cmd(["bluetoothctl", "paired-devices"])
        res = []
        for m in re.finditer(r"Device ([0-9A-F:]{17}) (.+)", out, re.I):
            mac, name = norm_mac(m.group(1)), m.group(2).strip()
            rc2, info = run_cmd(["bluetoothctl", "info", mac], timeout=5)
            conn = "Connected: yes" in info
            le = "LE" in info and "BR/EDR" not in info
            res.append((mac, name, conn, le))
        return res
