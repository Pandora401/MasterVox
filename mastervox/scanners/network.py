"""Your own network: live traffic rates, active connections, LAN neighbours.

TrafficScanner - bytes/sec on your active interface + which programs are
                 talking to which servers (psutil). Reads YOUR computer's
                 counters; it does not sniff anybody's packets.
LanScanner     - reads the ARP / neighbour table: devices on your LAN that
                 your computer has recently exchanged packets with.
ping_sweep()   - OPTIONAL active discovery: pings every address in your /24
                 so they show up in ARP. Only run it on networks you own or
                 are allowed to test.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor

from ..models import Device, DeviceStore
from ..rf import VENDORS, mac_is_local, mac_is_multicast, norm_mac, port_service, ENCRYPTED_PORTS
from .base import IS_WIN, Scanner, run_cmd


def local_ip() -> str | None:
    """The IP your OS would use to reach the internet. Sends no packets
    (connect() on a UDP socket only picks a route)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))   # TEST-NET address, never actually contacted
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def default_gateway() -> str | None:
    if IS_WIN:
        rc, out = run_cmd(["route", "print", "-4", "0.0.0.0"])
        m = re.search(r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)", out, re.M)
        return m.group(1) if m else None
    rc, out = run_cmd(["ip", "route", "show", "default"])
    m = re.search(r"default via (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def read_neighbours() -> list[tuple[str, str]]:
    """[(ip, mac)] from the ARP table."""
    res = []
    if IS_WIN:
        rc, out = run_cmd(["arp", "-a"])
        for m in re.finditer(r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f]{2}(?:-[0-9a-f]{2}){5})\s+\w+", out, re.I):
            res.append((m.group(1), norm_mac(m.group(2))))
    else:
        rc, out = run_cmd(["ip", "neigh"])
        if rc == 0:
            for m in re.finditer(r"(\d+\.\d+\.\d+\.\d+) .*lladdr ([0-9a-f:]{17})", out, re.I):
                res.append((m.group(1), norm_mac(m.group(2))))
        else:
            rc, out = run_cmd(["arp", "-an"])
            for m in re.finditer(r"\((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-f:]{17})", out, re.I):
                res.append((m.group(1), norm_mac(m.group(2))))
    out = []
    for ip, mac in res:
        if mac_is_multicast(mac) or mac == "FF:FF:FF:FF:FF:FF" or ip.endswith(".255"):
            continue
        if ipaddress.ip_address(ip).is_multicast:
            continue
        out.append((ip, mac))
    return out


def ping_sweep(cidr: str, progress=None) -> int:
    """Ping every host in a subnet (max /24) so it appears in the ARP table."""
    net = ipaddress.ip_network(cidr, strict=False)
    if net.num_addresses > 256:
        raise ValueError("Refusing to sweep more than a /24.")
    hosts = [str(h) for h in net.hosts()]
    args = (lambda ip: ["ping", "-n", "1", "-w", "400", ip]) if IS_WIN else \
           (lambda ip: ["ping", "-c", "1", "-W", "1", ip])
    alive = 0
    done = 0

    def one(ip):
        rc, _ = run_cmd(args(ip), timeout=3)
        return rc == 0

    with ThreadPoolExecutor(max_workers=48) as ex:
        for ok in ex.map(one, hosts):
            done += 1
            alive += ok
            if progress:
                progress(done, len(hosts))
    return alive


class TrafficScanner(Scanner):
    source = "traffic"
    interval = 1.0

    def __init__(self, store: DeviceStore):
        super().__init__(store)
        self._prev = None
        self._iface = None
        self._tick = 0
        self._proc_cache: dict[int, str] = {}

    def setup(self) -> None:
        try:
            import psutil  # noqa: F401
        except ImportError:
            self.store.set_status(self.source, "missing", "pip install psutil  (needed for traffic view)")
            self.interval = 3600

    def _pick_iface(self, psutil) -> str | None:
        ip = local_ip()
        if ip:
            for name, addrs in psutil.net_if_addrs().items():
                if any(a.address == ip for a in addrs):
                    return name
        for name in psutil.net_if_stats():
            if re.search(r"wi-?fi|wlan|^wl", name, re.I):
                return name
        return None

    def scan_once(self) -> None:
        try:
            import psutil
        except ImportError:
            return
        self._tick += 1
        if self._iface is None or self._tick % 15 == 0:
            self._iface = self._pick_iface(psutil)
            self.store.set_traffic(iface=self._iface, local_ip=local_ip(), gateway=default_gateway())
        counters = psutil.net_io_counters(pernic=True)
        c = counters.get(self._iface) if self._iface else None
        now = time.time()
        if c:
            if self._prev:
                dt = max(now - self._prev[0], 1e-3)
                up = max(0, c.bytes_sent - self._prev[1]) / dt
                down = max(0, c.bytes_recv - self._prev[2]) / dt
                pup = max(0, c.packets_sent - self._prev[3]) / dt
                pdown = max(0, c.packets_recv - self._prev[4]) / dt
                self.store.set_traffic(up_bps=up, down_bps=down, up_pps=pup, down_pps=pdown,
                                       total_sent=c.bytes_sent, total_recv=c.bytes_recv)
            self._prev = (now, c.bytes_sent, c.bytes_recv, c.packets_sent, c.packets_recv)
        if self._tick % 3 == 1:
            self.store.set_traffic(connections=self._connections(psutil))
        self.store.set_status(self.source, "ok", f"interface {self._iface}")

    def _connections(self, psutil) -> list[dict]:
        out = []
        try:
            conns = psutil.net_connections(kind="inet")
        except (psutil.AccessDenied, OSError):
            return out
        for c in conns:
            if not c.raddr:
                continue
            rip, rport = c.raddr.ip, c.raddr.port
            try:
                ipobj = ipaddress.ip_address(rip)
            except ValueError:
                continue
            if ipobj.is_loopback or ipobj.is_link_local:
                continue
            if c.type == socket.SOCK_STREAM and c.status != "ESTABLISHED":
                continue
            pname = self._proc_cache.get(c.pid or -1)
            if pname is None and c.pid:
                try:
                    pname = psutil.Process(c.pid).name()
                except Exception:
                    pname = f"pid {c.pid}"
                self._proc_cache[c.pid] = pname
            out.append({"proc": pname or "system", "rip": rip, "rport": rport,
                        "service": port_service(rport),
                        "proto": "TCP" if c.type == socket.SOCK_STREAM else "UDP",
                        "encrypted": rport in ENCRYPTED_PORTS,
                        "lan": ipobj.is_private})
        return out


class LanScanner(Scanner):
    source = "lan"
    interval = 10.0

    def scan_once(self) -> None:
        gw = default_gateway()
        me = local_ip()
        net = None
        if me:
            net = ipaddress.ip_network(f"{me}/24", strict=False)
        n = 0
        for ip, mac in read_neighbours():
            if net and ipaddress.ip_address(ip) not in net:
                continue
            n += 1
            is_gw = ip == gw
            tags = {"randomized"} if mac_is_local(mac) else set()
            self.store.upsert(Device(
                kind="lan", uid=mac, name=("Router / gateway" if is_gw else ip),
                vendor=VENDORS.lookup(mac), category="router" if is_gw else "LAN host",
                props={"ip": ip, "mac": mac, "gateway": is_gw}, tags=tags, connected=is_gw))
        self.store.set_status(self.source, "ok", f"{n} neighbours in ARP table")
