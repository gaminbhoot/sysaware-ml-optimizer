import socket
import json
import threading
import time
from .logging_utils import get_logger

logger = get_logger("sysaware.discovery")

DISCOVERY_PORT = 8001
BEACON_INTERVAL = 2

def _pick_lan_ipv4() -> str | None:
    """Return the first non-loopback IPv4 address found on any active interface."""
    try:
        import psutil

        stats = psutil.net_if_stats()
        ignored_prefixes = (
            "lo",
            "utun",
            "awdl",
            "llw",
            "bridge",
            "gif",
            "stf",
            "p2p",
            "anpi",
        )

        for interface, addrs in psutil.net_if_addrs().items():
            if interface.startswith(ignored_prefixes):
                continue
            if interface in stats and not stats[interface].isup:
                continue

            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                ip = addr.address
                if not ip or ip.startswith("127.") or ip == "0.0.0.0":
                    continue
                # Skip link-local addresses and interfaces without IPv4 broadcast.
                if ip.startswith("169.254."):
                    continue
                if not addr.broadcast:
                    continue
                return ip
    except Exception as e:
        logger.debug(f"Interface enumeration failed: {e}")
    return None

def start_beacon(api_port: int):
    """Starts a UDP broadcast beacon on the server side."""
    def beacon_loop():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

        # Pin outgoing UDP to a real LAN interface so the kernel doesn't
        # route broadcasts through a VPN tunnel (utun*) or Apple-link-local
        # NICs (awdl0, llw0, bridge0). Without this, en0 clients never see
        # the beacon even when the machines share an SSID.
        bind_ip = _pick_lan_ipv4()
        if bind_ip:
            try:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                                socket.inet_aton(bind_ip))
            except Exception as e:
                logger.debug(f"Could not set IP_MULTICAST_IF={bind_ip}: {e}")
            try:
                sock.bind((bind_ip, 0))
                logger.info(f"Discovery beacon pinned to interface {bind_ip}")
            except Exception as e:
                logger.warning(f"Could not bind UDP socket to {bind_ip}: {e}")
        else:
            logger.warning("No LAN IPv4 address found; beacon will use the kernel default route.")

        beacon_data = json.dumps({
            "service": "sysaware",
            "api_port": api_port
        }).encode()

        while True:
            # 1. Send generic broadcast
            try:
                sock.sendto(beacon_data, ('<broadcast>', DISCOVERY_PORT))
            except Exception as e:
                logger.debug(f"Generic broadcast error: {e}")

            # 2. Send to specific active interface broadcast addresses (fixes macOS interface routing issues)
            try:
                import psutil
                for interface, addrs in psutil.net_if_addrs().items():
                    for addr in addrs:
                        # AF_INET is IPv4. Send to the interface's broadcast address if present.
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

def discover_server(timeout: float = 5.0) -> str | None:
    """Listens for a server beacon on the client side, with a local fallback."""
    logger.info("Discovery: Searching for SysAware server on local network...")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        try:
            sock.bind(('', DISCOVERY_PORT))
        except Exception as e:
            logger.debug(f"Could not bind to discovery port: {e}")
            # Fallback will handle it
        else:
            sock.settimeout(timeout)
            start_time = time.time()
            while time.time() - start_time < timeout:
                try:
                    data, addr = sock.recvfrom(1024)
                    message = json.loads(data.decode())
                    if message.get("service") == "sysaware":
                        server_ip = addr[0]
                        api_port = message.get("api_port", 8000)
                        discovered = f"http://{server_ip}:{api_port}"
                        logger.info(f"Discovery: Found server at {discovered}. Verifying reachability...")

                        import os
                        import requests
                        headers = {}
                        api_key = os.getenv("SYSAWARE_API_KEY")
                        if api_key:
                            headers["X-API-Key"] = api_key

                        # 1. Verify if directly reachable
                        try:
                            res = requests.get(f"{discovered}/api/health", headers=headers, timeout=0.5)
                            if res.status_code == 200:
                                logger.info(f"Discovery: Server is active and reachable at {discovered}")
                                return discovered
                        except Exception:
                            logger.debug(f"Discovered server at {discovered} is not directly reachable.")

                        # 2. Check if local IP and fallback to localhost
                        is_local = False
                        if server_ip in ["127.0.0.1", "localhost", "::1"]:
                            is_local = True
                        else:
                            try:
                                import psutil
                                for interface, addrs in psutil.net_if_addrs().items():
                                    for interface_addr in addrs:
                                        if interface_addr.family == socket.AF_INET and interface_addr.address == server_ip:
                                            is_local = True
                                            break
                                    if is_local:
                                        break
                            except Exception:
                                pass

                        if is_local:
                            fallback_url = f"http://127.0.0.1:{api_port}"
                            logger.info(f"Discovered IP {server_ip} is local but unreachable. Testing fallback to {fallback_url}...")
                            try:
                                res = requests.get(f"{fallback_url}/api/health", headers=headers, timeout=0.5)
                                if res.status_code == 200:
                                    logger.info(f"Discovery: Successfully fell back to local server at {fallback_url}")
                                    return fallback_url
                            except Exception:
                                logger.debug(f"Fallback to {fallback_url} failed.")
                except (socket.timeout, json.JSONDecodeError):
                    continue
                except Exception as e:
                    logger.debug(f"Discovery listen error: {e}")
                    break
    
    # Local Fallback: If we're on the same machine, try localhost
    logger.info("Discovery: No server found via UDP. Checking for local instance...")
    try:
        import os
        import requests
        
        # Build headers if key is available locally
        headers = {}
        api_key = os.getenv("SYSAWARE_API_KEY")
        if api_key:
            headers["X-API-Key"] = api_key
 
        # Try common local addresses
        for host in ["127.0.0.1", "localhost"]:
            try:
                # First try public /api/health
                res = requests.get(f"http://{host}:8000/api/health", headers=headers, timeout=0.5)
                if res.status_code == 200:
                    fallback = f"http://{host}:8000"
                    logger.info(f"Discovery: Local server detected at {fallback}")
                    return fallback
            except:
                pass
 
            try:
                # Fallback to /api/system with headers
                res = requests.get(f"http://{host}:8000/api/system", headers=headers, timeout=0.5)
                if res.status_code == 200:
                    fallback = f"http://{host}:8000"
                    logger.info(f"Discovery: Local server detected at {fallback}")
                    return fallback
            except:
                continue
    except:
        pass
                
    logger.info("Discovery: No server detected.")
    return None
