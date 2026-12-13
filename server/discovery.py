import socket

import ifaddr
from zeroconf import IPVersion, ServiceInfo
from zeroconf.asyncio import AsyncZeroconf

SERVICE_TYPE = "_clipbridge._tcp.local."
PORT = 8000  # must match the port in the systemd service


def local_ipv4_addresses():
    """Non-loopback IPv4 addresses of this machine."""
    found = []
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if ip.is_IPv4 and not ip.ip.startswith(("127.", "169.254.")):
                found.append(ip.ip)
    return found


async def start():
    host = socket.gethostname()
    info = ServiceInfo(
        SERVICE_TYPE,
        f"ClipBridge on {host}.{SERVICE_TYPE}",
        addresses=[socket.inet_aton(ip) for ip in local_ipv4_addresses()],
        port=PORT,
        properties={"v": "0.9.0"},
        server=f"{host}.local.",
    )
    azc = AsyncZeroconf(ip_version=IPVersion.V4Only)
    await azc.async_register_service(info)
    return azc


async def stop(azc):
    await azc.async_unregister_all_services()
    await azc.async_close()
