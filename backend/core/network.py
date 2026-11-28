import ipaddress

# Tailscale gives every device an address in these ranges. They look private, but the device can
# be anywhere, for example at home.
TAILSCALE_NETWORKS = [
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
]


def is_local_network(host: str | None) -> bool:
    """True when the request comes from the Pi itself or a device on the factory network."""
    if not host:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if any(address in network for network in TAILSCALE_NETWORKS):
        return False
    return address.is_loopback or address.is_private or address.is_link_local
