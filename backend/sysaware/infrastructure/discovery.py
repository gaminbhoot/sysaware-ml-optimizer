import hmac
import os
import socket
import json
import threading
import time
from dataclasses import dataclass
import requests
from .logging_utils import get_logger

logger = get_logger("sysaware.discovery")

DISCOVERY_PORT = 8001
BEACON_INTERVAL = 2

# Interfaces that are never suitable for LAN broadcast
IGNORED_PREFIXES = (
    "lo",
    "utun",
    "awdl",
    "llw",
    "bridge",
    "gif",
    "stf",
    "p2p",
    "anpi",
    "docker",
    "vboxnet",
    "vmnet",
    "virbr",
    "tailscale",
    "wg",
    "tun",
    "tap",
    "ipsec",
)

@dataclass
class InterfaceInfo:
    name: str
    ip: str | None
    netmask: str | None
    broadcast: str | None
    is_up: bool
    reason: str  # "candidate" or "ignored: ..."

def _collect_interfaces() -> list[InterfaceInfo]:
    infos: list[InterfaceInfo] = []
    try:
        import psutil
        stats = psutil.net_if_stats()
        for iface, addrs in psutil.net_if_addrs().items():
            is_up = stats.get(iface).isup if iface in stats else True
            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                ip = addr.address
                netmask = getattr(addr, "netmask", None)
                broadcast = getattr(addr, "broadcast", None)
                reason = "candidate"
                if iface.startswith(IGNORED_PREFIXES):
                    reason = f"ignored: prefix {iface} matches {[p for p in IGNORED_PREFIXES if iface.startswith(p)][0]}*"
                elif not is_up:
                    reason = "ignored: interface down"
                elif not ip or ip.startswith("127.") or ip == "0.0.0.0":
                    reason = "ignored: loopback/unspecified"
                elif ip.startswith("169.254."):
                    reason = "ignored: link-local"
                elif not broadcast:
                    reason = "ignored: no broadcast (point-to-point or /32)"
                infos.append(InterfaceInfo(name=iface, ip=ip, netmask=netmask, broadcast=broadcast, is_up=is_up, reason=reason))
    except Exception as e:
        logger.debug(f"Interface enumeration failed: {e}")
    return infos

def _pick_lan_ipv4() -> str | None:
    """Return best LAN IPv4, preferring physical en* interfaces."""
    candidates = [i for i in _collect_interfaces() if i.reason == "candidate"]
    if not candidates:
        return None
    # Prefer en0 > en1 > en* > other physical; sort by interface name priority
    def score(info: InterfaceInfo) -> tuple:
        # en0 best, en1 next, other en* next, then others
        if info.name == "en0":
            pri = 0
        elif info.name.startswith("en"):
            try:
                pri = 1 + int(info.name[2:])
            except:
                pri = 10
        else:
            pri = 100
        # Prefer larger subnet (smaller prefix) is not available without netmask calc; just use name length
        return (pri, info.name)
    candidates.sort(key=score)
    return candidates[0].ip

def _log_discovery_diagnostics():
    infos = _collect_interfaces()
    if not infos:
        logger.warning("LAN discovery interfaces: no IPv4 interfaces found")
        return
    lines = ["LAN discovery interfaces:"]
    for info in infos:
        if info.reason == "candidate":
            lines.append(f"  {info.name}: {info.ip}/{_mask_to_prefix(info.netmask) if info.netmask else '?'} -> {info.broadcast} ({info.reason})")
        else:
            # concise ignored
            ip_disp = info.ip or "-"
            lines.append(f"  {info.name}: {ip_disp} -> ignored ({info.reason.split('ignored: ')[-1]})")
    logger.info("\n".join(lines))
    chosen = _pick_lan_ipv4()
    if chosen:
        # find broadcast for chosen
        bcast = next((i.broadcast for i in infos if i.ip == chosen), "<broadcast>")
        logger.info(f"Discovery beacon: {chosen} -> {bcast}:{DISCOVERY_PORT} (api 8000)")
    else:
        logger.warning("Discovery beacon: no LAN IPv4 found; using default route for broadcast :8001")

def _mask_to_prefix(mask: str) -> int:
    try:
        return sum(bin(int(x)).count("1") for x in mask.split("."))
    except:
        return 0

def _beacon_signature(api_key: str, ip: str, api_port: int) -> str:
    return hmac.new(api_key.encode(), f"sysaware:{ip}:{api_port}".encode(), "sha256").hexdigest()

def _beacon_payload(api_port: int, ip: str | None) -> bytes:
    message: dict = {"service": "sysaware", "api_port": api_port}
    api_key = os.getenv("SYSAWARE_API_KEY")
    if api_key and ip:
        message["signature"] = _beacon_signature(api_key, ip, api_port)
    return json.dumps(message).encode()

def start_beacon(api_port: int):
    """Starts a UDP broadcast beacon on the server side."""
    _log_discovery_diagnostics()
    def beacon_loop():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        bind_ip = _pick_lan_ipv4()
        signed_ip = None
        if bind_ip:
            try:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                                socket.inet_aton(bind_ip))
            except Exception as e:
                logger.debug(f"Could not set IP_MULTICAST_IF={bind_ip}: {e}")
            try:
                sock.bind((bind_ip, 0))
                signed_ip = bind_ip
                logger.info(f"Discovery beacon pinned to interface {bind_ip}")
            except Exception as e:
                logger.warning(f"Could not bind UDP socket to {bind_ip}: {e} (Operation not permitted in sandbox is expected in CI)")
        else:
            logger.warning("No LAN IPv4 address found; beacon will use the kernel default route.")

        beacon_data = _beacon_payload(api_port, signed_ip)

        while True:
            # 1. Send generic broadcast
            try:
                sock.sendto(beacon_data, ('<broadcast>', DISCOVERY_PORT))
            except Exception as e:
                logger.debug(f"Generic broadcast error: {e}")

            # 2. Send to specific active interface broadcast addresses
            try:
                import psutil
                for interface, addrs in psutil.net_if_addrs().items():
                    if interface.startswith(IGNORED_PREFIXES):
                        continue
                    for addr in addrs:
                        if addr.family == socket.AF_INET and addr.broadcast:
                            try:
                                sock.sendto(beacon_data, (addr.broadcast, DISCOVERY_PORT))
                            except Exception as e:
                                logger.debug(f"Interface broadcast error on {interface} to {addr.broadcast}: {e}")
            except Exception as e:
                logger.debug(f"Failed to fetch interface broadcasts: {e}")

            time.sleep(BEACON_INTERVAL)

    thread = threading.Thread(target=beacon_loop, daemon=True)
    thread.start()
    logger.info(f"Discovery beacon started on UDP {DISCOVERY_PORT}")

def discover_server(timeout: float = 8.0) -> str | None:
    """Listens for UDP beacon; returns server URL only if verified via HTTP. No localhost fallback — caller must handle standalone mode explicitly."""
    api_key = os.getenv("SYSAWARE_API_KEY")
    logger.info(f"Discovery: Searching for SysAware server on LAN (UDP :{DISCOVERY_PORT}, timeout {timeout}s)...")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        try:
            sock.bind(('', DISCOVERY_PORT))
        except Exception as e:
            logger.warning(f"Discovery: Could not bind to UDP {DISCOVERY_PORT}: {e} — discovery unavailable. Use --server explicitly.")
            logger.info("Discovery: No server detected (bind failed).")
            return None
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                data, addr = sock.recvfrom(1024)
            except OSError as exc:
                logger.debug(f"Discovery listen ended: {exc}")
                break
            try:
                message = json.loads(data)
            except ValueError:
                continue
            if not isinstance(message, dict) or message.get("service") != "sysaware":
                continue
            api_port = message.get("api_port", 8000)
            if type(api_port) is not int or not 1 <= api_port <= 65535:
                continue
            # The caller sends its API key to this host, so the host must prove it already knows it.
            if api_key and not hmac.compare_digest(
                str(message.get("signature", "")).encode(),
                _beacon_signature(api_key, addr[0], api_port).encode(),
            ):
                logger.warning(f"Discovery: Ignoring hub at {addr[0]}: its beacon does not match SYSAWARE_API_KEY. Use --server if you trust it.")
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            discovered = f"http://{addr[0]}:{api_port}"
            try:
                res = requests.get(
                    f"{discovered}/api/health", timeout=min(1.0, remaining), allow_redirects=False,
                )
                health = res.json() if res.status_code == 200 else None
                if isinstance(health, dict) and health.get("status") == "healthy":
                    logger.info(f"Discovery found {discovered} via UDP")
                    return discovered
            except (requests.RequestException, ValueError):
                pass
            logger.debug(f"Discovery beacon from {discovered} did not lead to a healthy hub.")
    logger.info("Discovery: No server detected via UDP. Use --server http://<SERVER-LAN-IP>:8000 if the server is known.")
    return None
