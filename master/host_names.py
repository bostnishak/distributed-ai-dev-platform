"""Which Host headers are this platform's own.

A web page elsewhere can point its own domain name at 127.0.0.1 and then read the platform through the browser. Such a
request carries that domain in Host. Addresses, this computer's names and single-label network names (a compose service
such as "master") are accepted; a domain must be listed in ALLOWED_HOSTS.
"""

from __future__ import annotations

import ipaddress
import os
from urllib.parse import urlsplit


def allowed(header: str) -> bool:
    if not header:
        return True  # not a browser
    try:
        name = (urlsplit("//" + header).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    listed = {h.strip().lower() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()}
    return bool(name) and ("." not in name or name.endswith((".localhost", ".local")) or name in listed)
