# 📡 MasterVox: a passive RF learning & recon tool

![Master Vox](/public/assets/mv.png)

MasterVox (inspired by Warhammer 40K) listens to the radio world around you and explains what it sees, with
animated views and built-in lessons. N additional frameworks needed.

| View | What it shows |
|---|---|
| ◎ **Radar** | Every WiFi AP and Bluetooth device around you. Distance from centre = signal strength. Beacons ripple, the sweep flashes blips, and packets flow along your live connections. |
| ▤ **Channels** | WiFi networks drawn over the frequencies they occupy (2.4 / 5 / 6 GHz), showing overlap, DFS channels and the least-busy channel. |
| ⇄ **Data Flow** | **Your** real traffic animated: PC → radio waves → router → internet → the servers each program talks to, plus an interactive "anatomy of a WiFi packet". |
| 〰 **Spectrum** | The whole EM spectrum from 125 kHz RFID to ultraviolet, with a live wavelength animation and "● N live" on bands your hardware hears. Scroll to zoom. |
| 🔧 **Hardware Lab** | Plug-ins for SDR (433/868/915 MHz sensors), ADS-B aircraft, LoRa/Meshtastic, a MAC vendor database, plus guides for LiFi, Zigbee, NFC, UWB, GNSS and cellular. |
| 📖 **Lessons** | 24 short lessons: dBm, path loss, WiFi security, BLE privacy, trackers, LoRa, LiFi, SDR, ethics & law. |


## Quick start

```powershell
cd D:\RF
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py              # GUI
.\.venv\Scripts\python.exe run.py --demo       # GUI + simulated neighbourhood
.\.venv\Scripts\python.exe run.py --cli        # headless text report
```

Linux:

```bash
sudo apt install python3-tk python3-venv network-manager bluez   # Debian/Ubuntu
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python run.py
```

### Platform notes
- **Windows 11:** WiFi details come from the native WLAN API (true dBm, raw beacon
  data). If the banner says WiFi is blocked, turn on *Settings → Privacy & security →
  Location → Location services* **and** *Let desktop apps access your location*.
  Windows treats nearby WiFi names as location data.
- **Linux:** uses `nmcli` (no root needed). Without NetworkManager it falls back to
  `iw dev <if> scan`, which needs `sudo`. BLE uses BlueZ through `bleak`.
- **No admin rights needed** for normal use on either OS.

## What's real and what's estimated
- **Real:** RSSI, channels, security suites, PMF, WPS data, BSS load, BLE
  advertisement contents, paired/connected Bluetooth devices, your traffic counters
  and connection table, and your ARP neighbours.
- **Estimated:** distance (log-distance path-loss model, often off by a factor of
  2-3) and device type (guessed from names, company IDs and service UUIDs).

## Beyond WiFi & Bluetooth (Hardware Lab)

| Technology | Can my PC hear it? | What to add (≈ cost) |
|---|---|---|
| 433/868/915 MHz sensors | No | RTL-SDR v4 (~$35) + [rtl_433](https://github.com/merbanan/rtl_433), built in |
| Aircraft ADS-B 1090 MHz | No | RTL-SDR + dump1090/readsb, built in (reads `aircraft.json`) |
| **LoRa** | No | Meshtastic board, e.g. Heltec V3 or T-Beam (~$25), plus `pip install meshtastic`, built in |
| **LiFi** | No (light, not radio) | Commercial LiFi dongle (shows up as a normal NIC), or DIY LED + photodiode on Arduino |
| Zigbee / Thread | No (different modulation) | nRF52840 dongle with sniffer firmware → Wireshark |
| NFC / RFID | No | ACR122U / Proxmark3 |
| UWB, GPS, cellular | No | See the Lab cards |

## Ethics
MasterVox is **passive by default**. It hears what devices broadcast publicly, as
your phone's WiFi menu does. The only active feature, *Ping-sweep LAN*, asks first
and is meant for networks you own. Capturing other people's traffic, cracking
passwords, deauth or jamming is illegal in most countries. See the *Ethics & the
law* lesson.

## Project layout
```
mastervox/
  scanners/   wifi.py (WLAN API / netsh / nmcli / iw), wifi_ies.py (beacon decoder),
              bluetooth.py + ble_decode.py, network.py (traffic/ARP), demo.py
  gui/        app.py, radar.py, channels.py, flow.py, spectrum.py, panels.py, theme.py
  hardware.py Lab modules (rtl_433, ADS-B, Meshtastic, vendor DB, info cards)
  insights.py the "teacher" that turns scans into explanations and warnings
  lessons.py  lesson texts and field explanations
```
Set `MASTERVOX_DEBUG=1` to print scanner tracebacks.
