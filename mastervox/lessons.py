"""Built-in lessons. Markup:  '# ' heading, '- ' bullet, '> ' tip, '! ' warning."""

LESSONS: dict[str, tuple[str, str]] = {}


def _add(key, title, body):
    LESSONS[key] = (title, body.strip("\n"))


_add("start", "Start here: what you're looking at", """
# Welcome to MasterVox
You are surrounded by invisible conversations. Routers shout their names ten times a second, phones whisper "I'm here" to nearby gadgets, your headset streams audio, and planes overhead broadcast their position. MasterVox listens to the ones your computer's radios can hear and explains them.

# The views
- Radar: everything around you. Closer to the centre = stronger signal (usually = closer). The sweep line and blips are for fun - real direction is unknown (see "Why no direction?").
- Channels: how WiFi networks share (and fight over) the airwaves.
- Data Flow: YOUR traffic moving from your PC, over the radio link, through the router to the internet.
- Spectrum: the whole electromagnetic spectrum, from AM radio to light, and where each technology lives.
- Lab: extra hardware (SDR, LoRa, ...) to hear more of the spectrum.

# Passive vs active
> Everything MasterVox does by default is passive: it hears what devices broadcast publicly, exactly like your phone's WiFi menu. It never attacks, jams or decrypts anything. Read "Ethics & the law" before experimenting further.
""")

_add("rf", "What is a radio signal?", """
# Waves of electric and magnetic field
A radio wave is light you can't see: an electromagnetic wave travelling at the speed of light (c ≈ 300,000 km/s). It is described by its frequency f (oscillations per second, Hz) and wavelength λ:

  λ = c / f

- 2.4 GHz WiFi/Bluetooth: λ = 12.5 cm (about a pen's length)
- 5 GHz WiFi: 6 cm
- 868 MHz LoRa: 34.5 cm
- 100 MHz FM radio: 3 m
- Green light (LiFi): 0.00055 mm

# Why frequency matters
- Lower frequency = longer wavelength = passes through walls and bends around obstacles better, travels further.
- Higher frequency = more bandwidth available = faster data, but shorter range and blocked by walls/water/people.
> That's why 2.4 GHz WiFi reaches the garden but 5/6 GHz is faster in the same room.

# Modulation: putting data on a wave
A plain wave carries no information. Transmitters change (modulate) its amplitude (AM/ASK), frequency (FM/FSK), or phase (PSK). WiFi uses QAM - amplitude AND phase together - with up to 4096 combinations per symbol in Wi-Fi 7. LoRa sweeps frequency up and down ("chirps").
""")

_add("dbm", "dBm and RSSI: measuring signal strength", """
# Decibels are logarithmic
RSSI (Received Signal Strength Indicator) is shown in dBm: decibels relative to 1 milliwatt.
- 0 dBm = 1 mW. -30 dBm = 0.001 mW. -90 dBm = 0.000000001 mW.
- Every +3 dB = double the power. Every +10 dB = ten times the power.
- Numbers are negative because received power is tiny.

# Rules of thumb (WiFi)
- -30 to -50: excellent (same room)
- -50 to -67: good. -67 dBm is the classic target for VoIP/video calls
- -67 to -75: fair, speeds drop
- -75 to -85: weak, unreliable
- below -90: noise floor - barely there

# Why does it jump around?
Signals bounce off walls, furniture and people (multipath). Reflections arrive slightly out of step and add or cancel, so moving your laptop 6 cm (half a wavelength at 2.4 GHz) can change RSSI by 10 dB. Watch the graph in the details panel while you walk around!
> Windows reports a "signal %" for some APIs; MasterVox converts it (dBm ≈ % / 2 - 100), or uses the true dBm from the native WLAN API.
""")

_add("distance", "Estimating distance (and why it's rough)", """
# The log-distance path-loss model
Signal power falls off with distance. In free space it drops 6 dB every time distance doubles. Indoors it falls faster. MasterVox uses:

  distance = 10 ^ ((P1m - RSSI) / (10 × n))

- P1m = expected RSSI at 1 m (≈ -38 dBm for 2.4 GHz WiFi, ≈ -59 dBm for BLE, or the TX power the device advertises)
- n = path-loss exponent: 2 in open space, 2.7-4 indoors

# Why it's only a guess
- Walls: drywall ~3 dB, brick ~10 dB, concrete 15+ dB, metal blocks almost everything.
- Your body absorbs 2.4 GHz (you're mostly water) - holding a phone changes things a lot.
- Devices transmit with different power.
> A strong signal almost always means close; a weak one could be far away OR close behind a wall.

# Why no direction?
A single antenna measures strength, not direction. Real direction-finding uses multiple antennas (Bluetooth 5.1 Angle-of-Arrival, UWB) or a directional antenna you rotate. On the radar, angle is just a stable position per device so blips don't overlap.
""")

_add("wifi", "How WiFi works", """
# Access points, SSIDs and BSSIDs
- SSID: the network name ("HomeNet"). Many access points can share one SSID (mesh systems, offices).
- BSSID: the MAC address of one radio on one access point. One router often has several BSSIDs: one per band (2.4/5/6 GHz) and per SSID (guest network).

# Beacons
Every AP transmits a beacon frame about every 102.4 ms (100 "time units"), announcing its SSID, speeds, security and capabilities in Information Elements (IEs). Your computer collects these to build the WiFi menu - that's exactly what MasterVox reads. The details panel shows how many IEs/bytes each beacon contained.

# Probe requests
Your devices also ask "is network X here?" (probe requests). Modern phones randomise their MAC address while probing so they can't be tracked.

# Generations
- 802.11b/g (Wi-Fi 1-3): 2.4 GHz, up to 54 Mbit/s
- 802.11n (Wi-Fi 4): MIMO, 40 MHz channels, 2.4 + 5 GHz
- 802.11ac (Wi-Fi 5): 5 GHz, 80/160 MHz, 256-QAM
- 802.11ax (Wi-Fi 6/6E): OFDMA (shares one transmission among many users), 1024-QAM, 6 GHz in 6E
- 802.11be (Wi-Fi 7): 320 MHz channels, 4096-QAM, multi-link operation

# Bss Load
Many APs advertise how many stations are connected and how busy the channel is (channel utilisation). That's shown in the details when available.
""")

_add("channels", "WiFi channels and interference", """
# 2.4 GHz: only three clean channels
2.4 GHz has channels 1-13 spaced only 5 MHz apart, but each transmission is ~20 MHz wide. So channel 3 overlaps 1, 2, 4, 5... The only non-overlapping set is 1, 6, 11 (in most of the world).
- Two APs on the SAME channel politely take turns (CSMA/CA) - slower but civil.
- Two APs on OVERLAPPING channels (e.g. 1 and 3) corrupt each other's packets - worse!
> If you own a router: pick 1, 6 or 11, whichever the Channels view shows is least crowded.

# 5 GHz and 6 GHz: lots of room
- 5 GHz has ~25 non-overlapping 20 MHz channels. APs bond them into 40/80/160 MHz channels for speed.
- DFS channels (52-144) are shared with weather and military radar: APs must listen first and jump away if radar appears.
- 6 GHz (Wi-Fi 6E/7) adds up to 1200 MHz of fresh spectrum, WPA3 mandatory.

# Wider isn't always better
An 80 MHz channel is 4× faster in theory, but uses 4× the airspace and picks up 4× the noise. In crowded apartments, 20/40 MHz can be faster in practice.
""")

_add("wifisec", "WiFi security: Open, WEP, WPA2, WPA3", """
# What's protected
WiFi encryption protects the radio link between your device and the AP. After the router, your traffic is protected only by app encryption (HTTPS/TLS).

# The grades MasterVox shows
- F - Open: anyone nearby can read unencrypted traffic. Captive-portal café WiFi is usually open.
- F - WEP (1999): broken since 2001, crackable in minutes. Should not exist any more.
- D - WPA/TKIP (2003): a stop-gap, deprecated.
- B - WPA2-Personal (CCMP/AES): solid encryption BUT the 4-way handshake can be recorded and the password guessed offline. A long random passphrase defeats this.
- B - WPA2/WPA3 transition: supports both; old devices still use WPA2.
- A - WPA3-Personal (SAE): "Dragonfly" handshake; each guess needs a live exchange, so offline password cracking doesn't work. Forward secrecy too.
- A - Enterprise (802.1X): each user logs in individually via a RADIUS server.
- B - OWE (Enhanced Open): no password, but still encrypted per-user. The modern way to do café WiFi.

# PMF (Protected Management Frames, 802.11w)
Without PMF anyone can forge "deauthentication" frames that kick devices off WiFi. WPA3 requires PMF; MasterVox shows if an AP requires, supports, or lacks it.

# WPS
Wi-Fi Protected Setup lets you connect by pressing a button or typing an 8-digit PIN. The PIN method has a design flaw (the PIN is checked in two halves) - older routers can be brute-forced. Turn WPS off on your own router. WPS beacons also leak the router's manufacturer and model.

! Evil twins: an attacker can broadcast a network with the same name as a trusted one. MasterVox warns when the same SSID appears with different security - check before you connect.
""")

_add("bluetooth", "How Bluetooth works (Classic vs LE)", """
# Two radios in one
- Bluetooth Classic (BR/EDR): 79 × 1 MHz channels, hopping 1600 times a second. Used for audio streaming, older keyboards, car kits. Your paired headset is listed as "Bluetooth (paired)".
- Bluetooth Low Energy (BLE, since 2010): 40 × 2 MHz channels. Built for coin-cell devices that sleep 99% of the time: fitness trackers, tags, sensors, and phones announcing themselves.

# Advertising
BLE devices broadcast advertising packets on three channels: 37 (2402 MHz), 38 (2426 MHz) and 39 (2480 MHz) - chosen to sit between the busy WiFi channels 1, 6 and 11! Anyone can listen; that's how MasterVox sees them.
- An advert holds up to 31 bytes: name, manufacturer data, services offered, TX power.
- After connecting, devices hop over the other 37 data channels and talk privately (encrypted if paired).

# GATT: what a device can do
Connected BLE devices expose services (Heart Rate 0x180D, Battery 0x180F, HID 0x1812...) made of characteristics you can read/write/subscribe to. Advertised service UUIDs are hints shown in the details panel.

# Range
Typically 10-30 m indoors; BT5 "coded PHY" trades speed for up to ~4× range.
""")

_add("bleprivacy", "Bluetooth privacy: random addresses", """
# MAC address types
- Public: a fixed, manufacturer-assigned address. Trackable forever.
- Random static: fixed until reboot/reset.
- Resolvable Private Address (RPA): changes every ~15 minutes. Only devices that were paired (and got the Identity Resolving Key) can recognise it.
- Non-resolvable: random, used for pure broadcasts.

# How to spot them
For random addresses the two top bits of the first byte say which type: 11 = static, 01 = resolvable, 00 = non-resolvable. MasterVox tags randomised addresses.
> That's why phones in MasterVox "appear" and "disappear" every 15 minutes - the same iPhone gets a new address. Privacy by design!
""")

_add("beacons", "Beacons and trackers", """
# Beacons
- iBeacon (Apple, 2013): UUID + major + minor + calibrated power. Shops/museums use them so apps know which room you're in.
- Eddystone (Google): UID, URL (broadcasts a web link), TLM (telemetry), EID (rotating encrypted ID).

# Item trackers
- Apple AirTag / Find My: AirTags (and lost iPhones/Macs) broadcast a rotating public key. Any passing Apple device encrypts its own GPS location with that key and uploads it. Only the owner can decrypt. Shows as "Find My".
- Tile: service UUID 0xFEED. Samsung SmartTag: 0xFD5A. Google Find My Device: Eddystone-style frames.

# Anti-stalking
Trackers rotate addresses, but if the same TYPE of tracker keeps appearing near you while you move between places, it could be travelling with you. Phones now warn about unknown trackers; MasterVox highlights tracker-type devices and how long one has been nearby.
! A tracker nearby is usually innocent (someone's keys or bag). Context matters.
""")

_add("continuity", "Why your phone never stops talking", """
# Apple Continuity
iPhones, Macs and Watches constantly advertise small Apple (company 0x004C) messages: Nearby Info (screen on/off, activity), Handoff, AirDrop, Instant Hotspot, AirPods proximity pairing (the pop-up when you open the case). That's why a room full of Apple devices lights up the radar.

# Microsoft Swift Pair & CDP
Windows PCs and accessories (company 0x0006) advertise for quick pairing and nearby sharing.

# Google Fast Pair (0xFE2C)
Android's one-tap pairing for earbuds.

# Exposure notifications (0xFD6F)
The COVID-era protocol that broadcast rotating anonymous IDs - you may still see it.
> Everything here is broadcast in the clear by design; the contents are deliberately short-lived and mostly anonymous.
""")

_add("mac", "MAC addresses and vendors", """
# 48-bit hardware address
Written as six bytes: 3C:84:6A:11:22:33
- First 3 bytes = OUI (Organisationally Unique Identifier), bought from the IEEE by the manufacturer. 3C:84:6A might be TP-Link.
- Last 3 bytes = serial number chosen by the manufacturer.

# Special bits in the first byte
- Bit 0 (multicast): 1 = group address (e.g. broadcast FF:FF:FF:FF:FF:FF).
- Bit 1 (locally administered): 1 = NOT from the IEEE; set by software. Random/private MACs (phones joining WiFi, hotspots, virtual APs) have this bit set - so their vendor can't be looked up. If the second hex digit is 2, 6, A or E, it's locally administered.
> Download the vendor table in the Lab tab to see manufacturer names.
""")

_add("traffic", "Your traffic: packets, ports and encryption", """
# Packets and layers
Everything you send is chopped into packets (~1500 bytes max). Each packet is wrapped in layers like Russian dolls:
- Application: HTTPS, DNS, video call...
- TLS: encryption between your app and the server (the padlock)
- TCP or UDP: port numbers, reliability (TCP re-sends lost packets; UDP doesn't bother)
- IP: source and destination addresses
- 802.11 frame: WiFi MAC addresses, encrypted with WPA2/3 over the air
- Radio: OFDM symbols at 2.4/5/6 GHz

# Ports tell you the service
443 = HTTPS, 53 = DNS, 80 = plain HTTP (unencrypted!), 22 = SSH, 3478 = STUN (video calls). The Data Flow view shows which program talks to which server and port.

# Who can see what?
- Over the air: WiFi encryption hides everything from neighbours (unless the network is open).
- Your router and ISP see destination IPs and (often) DNS names, but not HTTPS contents.
- The website sees the contents.
> MasterVox reads your OS counters and connection table; it does not capture packet contents. For that, try Wireshark on your own network.
""")

_add("lora", "LoRa and LoRaWAN", """
# Long Range, tiny data
LoRa (from Semtech) uses Chirp Spread Spectrum: each symbol is a tone sweeping across the channel. Because receivers correlate against the known chirp shape, they can decode signals up to ~20 dB BELOW the noise floor. Result: 2-15 km (record: 1,300+ km from a balloon) on 25 mW, at a few hundred bits per second.

# Spreading factor
SF7 (fast, shorter range) to SF12 (slow, longest range). Each step up doubles airtime and adds ~2.5 dB of sensitivity.

# Bands
Licence-free ISM bands: 868 MHz (EU), 915 MHz (US/AU), 433 MHz (Asia/EU). EU rules limit duty cycle to ~1% airtime.

# Networks
- LoRaWAN: sensors -> gateways -> network server (The Things Network, Helium). Farms, parking sensors, water meters.
- Meshtastic: open-source off-grid text-messaging mesh for hikers and emergencies.
! The Meshtastic default channel uses a publicly-known key - treat it as public. Use your own channel key for privacy.

# How to see LoRa
- A Meshtastic board ($20-40) + the Lab module.
- An RTL-SDR shows LoRa chirps as diagonal lines on a waterfall (SDR++ / SDR#); gr-lora can decode them.
""")

_add("lifi", "LiFi: data over light", """
# Light is just very high frequency radio
Visible light is ~430-750 THz - about 100,000× higher than WiFi. LiFi modulates LED brightness millions of times per second; a photodiode receives it. IEEE 802.11bb (2023) standardised LiFi as part of the WiFi family.

# Pros
- Huge unlicensed bandwidth, no RF interference (hospitals, aircraft, factories).
- Light doesn't go through walls = can't be eavesdropped from next door.
# Cons
- Needs line of sight (or reflections); blocked by your hand.
- Uplink is often done with infrared.

# Can I detect it?
Not with a WiFi/BT chip. A commercial LiFi dongle shows up as a normal network adapter (MasterVox would show its traffic). DIY experiment: blink an LED with Arduino #1 (e.g. Manchester-encoded bytes), read a photodiode/solar cell with Arduino #2 - you've built LiFi at ~1 kbit/s!
""")

_add("sdr", "Software Defined Radio (SDR)", """
# A radio made of software
An SDR digitises a chunk of spectrum (e.g. 2.4 MHz wide) and hands raw I/Q samples (in-phase and quadrature - amplitude and phase) to your PC. Software does the demodulation. One $30 RTL-SDR dongle can receive ~24 MHz - 1.7 GHz.

# What you can hear with an RTL-SDR
- FM radio and air traffic control (AM, 118-137 MHz)
- 433/868/915 MHz sensors - weather stations, tyre pressure, doorbells (rtl_433)
- ADS-B aircraft at 1090 MHz, AIS ships at 162 MHz
- NOAA / Meteor weather satellite images at 137 MHz
- LoRa chirps, pagers, amateur radio
# Transmit-capable SDRs
HackRF One (1 MHz - 6 GHz), LimeSDR, ADALM-Pluto.
! Receiving is legal almost everywhere (some countries restrict decoding certain services). Transmitting needs a licence or must follow ISM-band rules. Never jam, never replay others' signals.

# Software
SDR++ or SDR# (waterfall views), GQRX (Linux), rtl_433, dump1090, GNU Radio for building your own.
""")

_add("adsb", "ADS-B: planes announcing themselves", """
# Automatic Dependent Surveillance-Broadcast
Aircraft broadcast their ICAO address (24-bit hex ID), call sign, GPS position, altitude, speed and heading roughly twice per second on 1090 MHz. It's unencrypted by design so other planes and ground stations can see them.
- With an RTL-SDR and dump1090 you can track planes 100-300 km away.
- Sites like ADS-B Exchange and FlightAware are built from hobbyist receivers.
# Squawk codes
7500 hijack, 7600 radio failure, 7700 emergency.
""")

_add("zigbee", "Zigbee, Thread and Matter", """
# IEEE 802.15.4
Low-power mesh radio in 2.4 GHz (16 channels, 5 MHz apart, 250 kbit/s). Smart bulbs, door sensors, thermostats.
- Zigbee: Philips Hue, IKEA, Aqara. Needs a hub/coordinator.
- Thread: IPv6 mesh used by Matter devices, Apple HomePod/Google Nest act as border routers.
- Matter: the application standard that runs over Thread, WiFi or Ethernet.
# Why WiFi can't see it
Same frequency, different modulation (O-QPSK DSSS) and frame format. An nRF52840 dongle with sniffer firmware feeds Wireshark.
> Zigbee channel 25/26 avoid WiFi 1/6/11 overlap; check the Channels view before picking.
""")

_add("nfc", "NFC and RFID", """
- 125 kHz LF RFID: old door badges, pet microchips - often no security at all.
- 13.56 MHz HF / NFC: bank cards, transit cards, passports, phone payments. Range ~4 cm, powered by the reader's magnetic field.
- 860-960 MHz UHF RFID: shop inventory tags, race timing, toll tags - metres of range.
! Contactless payments use one-time cryptograms; reading a card doesn't let you clone a payment. Only experiment with cards you own.
""")

_add("uwb", "Ultra-Wideband (UWB)", """
UWB sends extremely short pulses spread over 500+ MHz (channels at 6.5 and 8 GHz). Measuring pulse time-of-flight gives ~10 cm accuracy and direction (with multiple antennas). Used for AirTag precision finding, digital car keys (CCC) and indoor positioning. Its power density is so low it sits below the noise floor of other radios.
""")

_add("gnss", "GPS and GNSS", """
GPS, Galileo, GLONASS and BeiDou satellites broadcast precise time stamps around 1.2 and 1.575 GHz. Your receiver measures the time delay from 4+ satellites to compute position. The signal arrives at about -130 dBm - below the noise floor - and is recovered with spread-spectrum correlation (the same trick LoRa uses differently). A $15 USB GPS outputs NMEA text sentences you can read over serial.
""")

_add("cellular", "Cellular networks", """
2G (GSM) to 5G NR use licensed spectrum from ~600 MHz to mmWave (24-40 GHz). Towers broadcast public system information (cell ID, operator) that SDR tools can display. Call and data contents are encrypted, and intercepting them is illegal. 5G mmWave can be blocked by a hand or a leaf - same physics as the WiFi wall lesson, only more so.
""")

_add("ethics", "Ethics & the law", """
# Listening vs acting
- Receiving public broadcasts (beacons, BLE adverts, ADS-B) is legal almost everywhere - your phone does it constantly.
- Capturing other people's traffic, cracking WiFi passwords, deauth/jamming, replaying signals or connecting to networks you're not authorised to use is illegal in most countries (e.g. UK Computer Misuse Act, US CFAA, and radio laws everywhere).
- Jamming any radio is illegal - it can block emergency calls.

# The professional way
Security testers work only with written permission and a defined scope. Practise on your own lab: an old router you own, your own BLE gadgets, CTF challenges, or an isolated test network.

# Privacy
MAC addresses and device names can be personal data. Don't publish lists of what your neighbours own. MasterVox's exports stay on your computer.
""")

_add("spectrum", "The electromagnetic spectrum", """
Radio, microwaves, infrared, visible light, ultraviolet, X-rays and gamma rays are all the same phenomenon - electromagnetic waves - at different frequencies. The Spectrum tab lays them out on a logarithmic scale: each grid step is 10× higher frequency.
- Click a band to learn about it; the wave animation shows its wavelength.
- Highlighted bands are ones MasterVox can hear with the hardware you have now.
> Allocations are decided by the ITU internationally and by national regulators (Ofcom, FCC). The ISM bands (433, 868/915 MHz, 2.4, 5.8 GHz) are licence-free, which is why so many gadgets crowd into them.
""")


# Contextual one-line explanations used in the details panel --------------
FIELD_HELP = {
    "ssid": "Network name - chosen by whoever set up the router.",
    "bssid": "MAC address of this specific radio. One router can have several.",
    "channel": "Which slice of the band it transmits on.",
    "band": "2.4 GHz = range, 5/6 GHz = speed.",
    "width": "Channel width. Wider = faster but more interference.",
    "security": "How the WiFi link is protected. See 'WiFi security' lesson.",
    "grade": "MasterVox's simple rating: A best ... F unsafe.",
    "cipher": "Encryption algorithm for data frames. CCMP/GCMP = AES (good), TKIP/WEP = weak.",
    "akm": "Authentication & Key Management - how the password/login is checked.",
    "pmf": "Protected Management Frames: stops forged disconnect (deauth) attacks.",
    "standard": "WiFi generation the AP supports.",
    "stations": "Devices currently connected to this AP (from its BSS Load IE).",
    "utilization": "How busy the channel is, as seen by the AP.",
    "beacon_ms": "How often the AP announces itself.",
    "wps": "Wi-Fi Protected Setup is enabled - PIN mode can be a weakness.",
    "wps_device": "Make/model leaked by the WPS information element.",
    "country": "Regulatory domain - decides legal channels and power.",
    "chipset": "Hint from vendor-specific IEs about the WiFi chip maker.",
    "address_type": "Public (fixed) or random (privacy) Bluetooth address.",
    "tx_power": "Transmit power the device claims - used to estimate distance.",
    "services": "What the device says it can do (Bluetooth SIG service UUIDs).",
    "connectable": "Whether it accepts connections or only broadcasts.",
    "ip": "Its address on your local network.",
    "snr": "Signal-to-noise ratio. LoRa works even below 0 dB!",
    "hops": "How many mesh nodes relayed this packet.",
    "ie_count": "Number of Information Elements in the beacon.",
    "ie_bytes": "Size of the beacon's IE payload in bytes.",
    "transport": "Classic = BR/EDR (audio etc.), LE = Bluetooth Low Energy.",
}
