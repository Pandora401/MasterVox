"""Decode Bluetooth LE advertisements into human-readable facts.

A BLE device that wants to be found broadcasts tiny *advertising packets*
(max 31 bytes, or up to 254 with BT5 extended advertising) on channels
37, 38 and 39 (2402, 2426, 2480 MHz). They can contain:

  * a local name                      ("Polar H10 12345")
  * manufacturer-specific data        (2-byte company ID + anything)
  * service UUIDs                     (what the device can do: heart rate...)
  * service data                      (UUID + payload, e.g. Eddystone, Fast Pair)
  * TX power level                    (helps estimate distance)

Company IDs and 16-bit UUIDs are assigned by the Bluetooth SIG.
"""
from __future__ import annotations

COMPANY_IDS = {
    0x0002: "Intel", 0x0006: "Microsoft", 0x000F: "Broadcom", 0x001D: "Qualcomm",
    0x004C: "Apple", 0x0059: "Nordic Semiconductor", 0x0075: "Samsung",
    0x0087: "Garmin", 0x009E: "Bose", 0x00C4: "LG Electronics", 0x00E0: "Google",
    0x012D: "Sony", 0x0131: "Cypress", 0x0157: "Huami (Amazfit/Zepp)", 0x0171: "Amazon",
    0x01DA: "Logitech", 0x027D: "Huawei", 0x02E5: "Espressif (ESP32)",
    0x038F: "Xiaomi", 0x0499: "Ruuvi", 0x006B: "Polar", 0x068E: "Razer",
}

SERVICE_UUIDS = {
    0x1800: "Generic Access", 0x1801: "Generic Attribute", 0x1802: "Immediate Alert",
    0x1803: "Link Loss", 0x1804: "Tx Power", 0x1805: "Current Time",
    0x1809: "Health Thermometer", 0x180A: "Device Information", 0x180D: "Heart Rate",
    0x180F: "Battery", 0x1810: "Blood Pressure", 0x1812: "HID (keyboard/mouse/gamepad)",
    0x1814: "Running Speed", 0x1816: "Cycling Speed & Cadence", 0x1818: "Cycling Power",
    0x1819: "Location & Navigation", 0x181A: "Environmental Sensing", 0x181C: "User Data",
    0x181D: "Weight Scale", 0x1826: "Fitness Machine", 0x184E: "LE Audio: Stream Control",
    0x184F: "LE Audio: Broadcast Scan", 0x1850: "LE Audio: Capabilities",
    0x1851: "LE Audio: Basic Audio", 0x1852: "LE Audio: Broadcast (Auracast)",
    0xFD6F: "Exposure Notification", 0xFE2C: "Google Fast Pair", 0xFEAA: "Eddystone (Google)",
    0xFEED: "Tile tracker", 0xFEEC: "Tile tracker", 0xFD5A: "Samsung SmartTag",
    0xFE9F: "Google", 0xFD44: "Apple (Find My accessory)",
}

APPLE_TYPES = {
    0x02: ("iBeacon", "beacon"), 0x03: ("AirPrint", "printer"),
    0x05: ("AirDrop", "phone"), 0x06: ("HomeKit", "smart home"),
    0x07: ("AirPods / Beats (proximity pairing)", "headphones"),
    0x08: ("Hey Siri", "phone"), 0x09: ("AirPlay target", "TV / speaker"),
    0x0A: ("AirPlay source", "phone"), 0x0B: ("Apple Watch (magic switch)", "watch"),
    0x0C: ("Handoff", "phone/laptop"), 0x0D: ("Instant Hotspot target", "phone"),
    0x0E: ("Instant Hotspot source", "phone"), 0x0F: ("Nearby Action", "phone"),
    0x10: ("Nearby Info", "phone/tablet/mac"), 0x12: ("Find My (offline finding)", "tracker"),
}

TRACKER_SERVICES = {0xFEED: "Tile", 0xFEEC: "Tile", 0xFD5A: "Samsung SmartTag",
                    0xFD44: "Find My accessory"}


def short_uuid(uuid: str) -> int | None:
    u = (uuid or "").lower()
    if u.endswith("-0000-1000-8000-00805f9b34fb") and len(u) == 36:
        try:
            return int(u[4:8], 16)
        except ValueError:
            return None
    if len(u) <= 4:
        try:
            return int(u, 16)
        except ValueError:
            return None
    return None


def decode(name: str | None, mfg: dict[int, bytes], svc_data: dict[str, bytes],
           uuids: list[str], tx_power: int | None) -> dict:
    """Return {vendor, category, facts:[str], tags:set, services:[str], beacon:{...}}."""
    facts: list[str] = []
    tags: set[str] = set()
    vendor = ""
    category = ""
    beacon = {}

    # ----- manufacturer data
    for cid, data in (mfg or {}).items():
        company = COMPANY_IDS.get(cid, f"company 0x{cid:04X}")
        vendor = vendor or company
        if cid == 0x004C and data:
            t = data[0]
            if t == 0x02 and len(data) >= 23 and data[1] == 0x15:
                u = data[2:18].hex()
                major = int.from_bytes(data[18:20], "big")
                minor = int.from_bytes(data[20:22], "big")
                power = int.from_bytes(data[22:23], "big", signed=True)
                beacon = {"type": "iBeacon", "uuid": f"{u[:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:]}",
                          "major": major, "minor": minor, "measured_power": power}
                facts.append(f"iBeacon {beacon['uuid'][:8]}... major {major} minor {minor}")
                category = "beacon"
                tags.add("beacon")
            else:
                desc, cat = APPLE_TYPES.get(t, (f"Continuity type 0x{t:02X}", "apple device"))
                facts.append(f"Apple Continuity: {desc}")
                category = category or cat
                if t == 0x12:
                    tags.add("tracker")
                    facts.append("Find My packets come from AirTags OR from lost/offline Apple devices.")
        elif cid == 0x0006 and data:
            facts.append("Microsoft beacon (Swift Pair / Windows nearby-sharing)")
            category = category or "PC / Windows device"
        elif cid == 0x0075:
            facts.append("Samsung advertisement (phone, watch, buds or TV)")
            category = category or "samsung device"
        elif cid == 0x00E0:
            facts.append("Google advertisement")
        elif cid == 0x0499:
            facts.append("Ruuvi environmental sensor tag")
            category = "sensor"
        elif cid == 0x02E5:
            facts.append("Espressif chip - probably a DIY / IoT gadget (ESP32)")
            category = category or "IoT"
        else:
            facts.append(f"Manufacturer data from {company} ({len(data)} bytes)")

    # ----- services
    services = []
    for u in uuids or []:
        s = short_uuid(u)
        label = SERVICE_UUIDS.get(s, f"0x{s:04X}" if s is not None else u[:8] + "...")
        services.append(label)
        if s in TRACKER_SERVICES:
            tags.add("tracker")
            category = "tracker"
            vendor = vendor or TRACKER_SERVICES[s]
        elif s == 0x180D:
            category = category or "fitness sensor"
        elif s == 0x1812:
            category = category or "keyboard/mouse"
        elif s in (0x184E, 0x1850, 0x1852):
            category = category or "LE Audio"

    for u, data in (svc_data or {}).items():
        s = short_uuid(u)
        label = SERVICE_UUIDS.get(s, f"0x{s:04X}" if s is not None else u[:8])
        if label not in services:
            services.append(label)
        if s == 0xFEAA and data:
            ft = data[0]
            kind = {0x00: "UID", 0x10: "URL", 0x20: "TLM (telemetry)", 0x30: "EID",
                    0x40: "Find My Device (Google)", 0x41: "Find My Device (Google)"}.get(ft, f"0x{ft:02X}")
            beacon = {"type": f"Eddystone-{kind}"}
            if ft == 0x10 and len(data) > 2:
                schemes = ["http://www.", "https://www.", "http://", "https://"]
                expand = [".com/", ".org/", ".edu/", ".net/", ".info/", ".biz/", ".gov/",
                          ".com", ".org", ".edu", ".net", ".info", ".biz", ".gov"]
                url = schemes[data[2]] if data[2] < 4 else ""
                for b in data[3:]:
                    url += expand[b] if b < len(expand) else chr(b)
                beacon["url"] = url
                facts.append(f"Eddystone-URL broadcasting {url}")
            else:
                facts.append(f"Eddystone {kind} frame")
            if ft in (0x40, 0x41):
                tags.add("tracker")
                category = "tracker"
            else:
                category = category or "beacon"
                tags.add("beacon")
        elif s == 0xFE2C:
            facts.append("Google Fast Pair: earbuds/headphones ready to pair with Android")
            category = category or "headphones"
        elif s == 0xFD6F:
            facts.append("Exposure Notification (COVID-era contact tracing) beacon")
        elif s in TRACKER_SERVICES:
            tags.add("tracker")
            category = "tracker"
            vendor = vendor or TRACKER_SERVICES[s]

    # ----- name heuristics
    n = (name or "").lower()
    if not category and n:
        for keys, cat in ((("buds", "airpods", "headphone", "earbud", "wh-", "wf-", "jbl", "beats", "bose", "headset", "blackshark", "stereo", "razer", "audio"), "headphones"),
                          (("watch", "band", "fitbit", "garmin", "amazfit", "whoop"), "watch / fitness"),
                          (("tv", "bravia", "[tv]"), "TV"),
                          (("keyboard", "mouse", "mx ", "k380", "controller", "xbox", "dualsense"), "keyboard/mouse/gamepad"),
                          (("iphone", "galaxy", "pixel", "phone"), "phone"),
                          (("macbook", "laptop", "surface", "desktop-", "-pc"), "computer"),
                          (("tile",), "tracker"), (("speaker", "soundbar", "echo", "homepod"), "speaker"),
                          (("bulb", "light", "hue", "plug", "lock"), "smart home"),
                          (("tag", "beacon"), "beacon")):
            if any(k in n for k in keys):
                category = cat
                break
    if tx_power is not None:
        facts.append(f"Advertised TX power {tx_power} dBm (lets receivers estimate distance)")
    if not (mfg or uuids or svc_data or name):
        facts.append("Anonymous advertisement - no name, no data. Common for privacy-preserving devices.")
    return {"vendor": vendor, "category": category or "unknown", "facts": facts,
            "tags": tags, "services": services, "beacon": beacon}
