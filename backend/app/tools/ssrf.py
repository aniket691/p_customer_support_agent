"""SSRF and egress guard for outbound tool requests.

The guard runs twice:
1. At tool creation, on the URL literal (scheme, hostname, embedded credentials).
2. Immediately before execution, after DNS resolution, so a hostname cannot
   resolve to a private address (DNS rebinding) and reach internal services.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata",
    "metadata.google.internal",
}
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")


class SSRFBlockedError(ValueError):
    """Raised when a tool endpoint would reach a private or reserved address."""


def _is_blocked_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if address.is_private or address.is_loopback or address.is_link_local:
        return True
    if address.is_multicast or address.is_reserved or address.is_unspecified:
        return True
    return any(
        address in network for network in _BLOCKED_NETWORKS if network.version == address.version
    )


def _check_hostname(hostname: str) -> None:
    normalized = hostname.strip().lower().rstrip(".")
    if not normalized:
        raise SSRFBlockedError("Tool endpoint must include a hostname.")
    if normalized in _BLOCKED_HOSTNAMES or normalized.endswith(_BLOCKED_HOST_SUFFIXES):
        raise SSRFBlockedError("Tool endpoint host is blocked by the egress guard.")

    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return
    if _is_blocked_ip(address):
        raise SSRFBlockedError("Tool endpoint resolves to a private or reserved address.")


def validate_endpoint_url(url: str | None) -> None:
    """Validate an endpoint URL without performing DNS resolution."""
    if not url or not url.strip():
        raise SSRFBlockedError("Tool endpoint URL is required.")

    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise SSRFBlockedError("Tool endpoint must use http or https.")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Tool endpoint must not embed credentials.")
    if not parsed.hostname:
        raise SSRFBlockedError("Tool endpoint must include a hostname.")
    if len(url) > 500:
        raise SSRFBlockedError("Tool endpoint URL is too long.")
    _check_hostname(parsed.hostname)


async def assert_public_endpoint(url: str) -> None:
    """Resolve a tool endpoint and reject any private/reserved destination."""
    validate_endpoint_url(url)
    parsed = urlparse(url)
    host = parsed.hostname
    assert host is not None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None

    if address is not None:
        if _is_blocked_ip(address):
            raise SSRFBlockedError("Tool endpoint resolves to a private or reserved address.")
        return

    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo,
            host,
            port,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise SSRFBlockedError("Tool endpoint host could not be resolved.") from exc

    if not infos:
        raise SSRFBlockedError("Tool endpoint host could not be resolved.")

    for info in infos:
        raw_address = info[4][0]
        try:
            resolved = ipaddress.ip_address(raw_address)
        except ValueError:
            raise SSRFBlockedError("Tool endpoint resolved to an invalid address.") from None
        if _is_blocked_ip(resolved):
            raise SSRFBlockedError("Tool endpoint resolves to a private or reserved address.")
