import asyncio
import socket

import ifaddr
from zeroconf import IPVersion, ServiceInfo
from zeroconf.asyncio import AsyncZeroconf

SERVICE_TYPE = "_clipbridge._tcp.local."
PORT = 8000  # must match the port in the systemd service
CHECK_EVERY = 10  # seconds between checks for changed addresses


def local_ipv4_addresses():
    """Non-loopback IPv4 addresses of this machine (loopback only as a fallback)."""
    found = []
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if ip.is_IPv4 and not ip.ip.startswith(("127.", "169.254.")):
                found.append(ip.ip)
    return sorted(found) or ["127.0.0.1"]


def build_info(host, addresses):
    return ServiceInfo(
        SERVICE_TYPE,
        f"ClipBridge on {host}.{SERVICE_TYPE}",
        addresses=[socket.inet_aton(ip) for ip in addresses],
        port=PORT,
        properties={"v": "0.9.0", "host": f"{host}.local"},
        server=f"{host}.local.",
    )


async def watch(azc, host, current):
    """Re-announce the service whenever the laptop's addresses change."""
    while True:
        await asyncio.sleep(CHECK_EVERY)
        now = local_ipv4_addresses()
        if now != current:
            await azc.async_update_service(build_info(host, now))
            current = now
            print(f"mDNS: addresses are now {now}", flush=True)


async def start():
    host = socket.gethostname()
    addresses = local_ipv4_addresses()
    azc = AsyncZeroconf(ip_version=IPVersion.V4Only)
    await azc.async_register_service(build_info(host, addresses))
    task = asyncio.create_task(watch(azc, host, addresses))
    print(f"mDNS: announcing {host} at {addresses}", flush=True)
    return azc, task


async def stop(handle):
    azc, task = handle
    task.cancel()
    await azc.async_unregister_all_services()
    await azc.async_close()
