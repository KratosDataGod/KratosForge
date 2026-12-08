"""Which addresses the companion listener may use (MC-003; security design T1, T22).

An address qualifies only when all of these hold:
- Windows classifies its network as Private or Domain, never Public (a cafe's or hotel's Wi-Fi is
  RFC 1918 too, so a private address alone proves nothing);
- it is a private address: RFC 1918, IPv4 link-local, IPv6 unique local (fd00::/8) or link-local;
- or it is in 100.64.0.0/10 (Tailscale-style VPNs) on an adapter the person named in "Allow phones
  over this VPN";
- it is never a loopback, public, multicast or unspecified address. The listener binds each one
  explicitly and never 0.0.0.0 or ::.

Windows is asked through its own NetTCPIP and NetConnection cmdlets, by full path to Windows
PowerShell 5.1. On any other system, or when Windows can't be asked, there are no addresses and
the listener stays off: it fails closed.

``snapshot()`` is compared every few seconds by the listener; any change (a new network, a profile
switched to Public, an address gone) closes the listener and every connection on it.
"""

from __future__ import annotations

import ipaddress
import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

from ..winexe import windows_folder

CGNAT = ipaddress.ip_network("100.64.0.0/10")
ALLOWED_CATEGORIES = ("Private", "DomainAuthenticated")
_CATEGORY_NAMES = {0: "Public", 1: "Private", 2: "DomainAuthenticated"}
SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "$p=@(Get-NetConnectionProfile | Select-Object InterfaceIndex,InterfaceAlias,NetworkCategory);"
    "$a=@(Get-NetIPAddress | Select-Object InterfaceIndex,IPAddress);"
    "ConvertTo-Json -Compress -Depth 3 @{profiles=$p;addresses=$a}"
)


@dataclass(frozen=True, order=True)
class Address:
    ip: str
    interface: str
    category: str


def _category(value: object) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return _CATEGORY_NAMES.get(value, "Public")
    return value if isinstance(value, str) and value in _CATEGORY_NAMES.values() else "Public"


def qualifies(ip: str, category: str, interface: str, vpn_adapters: frozenset[str] = frozenset()) -> bool:
    if category not in ALLOWED_CATEGORIES:
        return False
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if addr.is_loopback or addr.is_multicast or addr.is_unspecified or addr.is_reserved:
        return False
    if isinstance(addr, ipaddress.IPv4Address) and addr in CGNAT:
        return interface in vpn_adapters
    if isinstance(addr, ipaddress.IPv6Address):
        return addr in ipaddress.ip_network("fc00::/7") or addr.is_link_local
    return addr.is_private and not addr.is_global


def parse(raw: str, vpn_adapters: frozenset[str] = frozenset()) -> list[Address]:
    """Addresses that qualify, from the PowerShell answer. Anything unexpected gives none."""
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    profiles = data.get("profiles") or []
    addresses = data.get("addresses") or []
    profiles = [profiles] if isinstance(profiles, dict) else profiles
    addresses = [addresses] if isinstance(addresses, dict) else addresses
    if not isinstance(profiles, list) or not isinstance(addresses, list):
        return []
    by_index: dict[int, tuple[str, str]] = {}
    for p in profiles:
        if isinstance(p, dict) and isinstance(p.get("InterfaceIndex"), int):
            # An interface on two networks takes the less trusted one.
            cat = _category(p.get("NetworkCategory"))
            alias = str(p.get("InterfaceAlias") or "")
            old = by_index.get(p["InterfaceIndex"])
            if old is None or cat == "Public":
                by_index[p["InterfaceIndex"]] = (alias, cat)
    out = set()
    for a in addresses:
        if not isinstance(a, dict) or not isinstance(a.get("IPAddress"), str):
            continue
        alias, cat = by_index.get(a.get("InterfaceIndex"), ("", "Public"))  # type: ignore[arg-type]
        if qualifies(a["IPAddress"], cat, alias, vpn_adapters):
            out.add(Address(a["IPAddress"].split("%", 1)[0], alias, cat))
    return sorted(out)


def _ask_windows() -> str:
    exe = os.path.join(windows_folder(), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    done = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", SCRIPT],
                          capture_output=True, text=True, errors="replace", timeout=15, creationflags=flags, check=False)
    return done.stdout if done.returncode == 0 else ""


def snapshot(vpn_adapters: frozenset[str] = frozenset(), ask: Callable[[], str] | None = None) -> list[Address]:
    """The addresses the listener may bind now. ``ask`` is for tests; without it, only Windows answers."""
    if ask is None:
        if sys.platform != "win32":
            return []
        ask = _ask_windows
    try:
        return parse(ask(), vpn_adapters)
    except (OSError, subprocess.SubprocessError):
        return []
