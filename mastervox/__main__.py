"""Entry point:  python -m mastervox [--demo] [--cli [--seconds N]]"""
from __future__ import annotations

import argparse
import sys
import time


def run_cli(seconds: float, demo: bool) -> int:
    """Headless mode: scan for N seconds and print what was found."""
    from .insights import InsightEngine, channel_analysis
    from .models import DeviceStore
    from .scanners.bluetooth import BleScanner, PairedBtScanner
    from .scanners.demo import DemoScanner
    from .scanners.network import LanScanner, TrafficScanner
    from .scanners.wifi import WifiScanner

    store = DeviceStore()
    scanners = [WifiScanner(store), BleScanner(store), PairedBtScanner(store), LanScanner(store),
                TrafficScanner(store)]
    if demo:
        scanners.append(DemoScanner(store, fake_traffic=False))
    for s in scanners:
        s.start()
    engine = InsightEngine(store)
    engine.WARMUP = 0
    print(f"Scanning for {seconds:.0f} s ...", flush=True)
    time.sleep(seconds)
    devs = store.snapshot()
    engine.update(devs, store.traffic_copy())
    for s in scanners:
        s.stop()

    print("\n== Status ==")
    for k, (state, msg) in store.status_copy().items():
        print(f"  {k:9} {state:9} {msg}")
    wifi = sorted((d for d in devs if d.kind == "wifi"), key=lambda d: -(d.rssi or -200))
    print(f"\n== WiFi ({len(wifi)}) ==")
    for d in wifi:
        p = d.props
        print(f"  {'*' if d.connected else ' '} {d.rssi:>4} dBm  ch{p.get('channel', '?'):>4} {p.get('band', ''):7} "
              f"[{p.get('grade', '?')}] {p.get('security', ''):32.32} {d.uid}  {d.name}")
    ble = sorted((d for d in devs if d.kind in ("ble", "bt")), key=lambda d: -(d.rssi or -200))
    print(f"\n== Bluetooth ({len(ble)}) ==")
    for d in ble:
        rssi = f"{d.rssi:>4}" if d.rssi is not None else "   ?"
        print(f"  {'*' if d.connected else ' '} {rssi} dBm  {d.uid}  {d.label[:24]:24} {d.vendor:18.18} {d.category}")
    lan = [d for d in devs if d.kind == "lan"]
    print(f"\n== LAN ({len(lan)}) ==")
    for d in lan:
        print(f"    {d.props.get('ip', ''):16} {d.uid}  {d.vendor}")
    tr = store.traffic_copy()
    if tr.get("down_bps") is not None:
        from .rf import human_rate
        print(f"\n== Traffic on {tr.get('iface')} ==  down {human_rate(tr['down_bps'])}  up {human_rate(tr.get('up_bps', 0))}"
              f"  ({len(tr.get('connections', []))} connections)")
    ca = channel_analysis(devs)
    if ca["best"]:
        print("\n== Least busy channels ==  " + "  ".join(f"{b}: ch {c}" for b, c in ca["best"].items()))
    _, evs = store.events_since(0)
    if evs:
        print("\n== Insights ==")
        for e in evs:
            print(f"  [{e.level}] {e.text}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mastervox", description="Passive RF learning & recon tool")
    ap.add_argument("--demo", action="store_true", help="add a simulated neighbourhood of devices")
    ap.add_argument("--cli", action="store_true", help="no GUI: scan, print a report, exit")
    ap.add_argument("--seconds", type=float, default=12, help="scan time for --cli (default 12)")
    args = ap.parse_args(argv)
    if args.cli:
        return run_cli(args.seconds, args.demo)
    try:
        from .gui.app import App
    except ImportError as e:
        print(f"GUI unavailable ({e}). On Linux install tkinter: sudo apt install python3-tk\n"
              f"Or run headless:  python -m mastervox --cli", file=sys.stderr)
        return 1
    App(demo=args.demo).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
