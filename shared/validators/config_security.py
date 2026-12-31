"""Configuration safety validators."""

import ipaddress
from urllib.parse import urlparse

SECRET_KEY_PATTERNS = (
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "passwd",
    "credential",
    "private_key",
    "authorization",
)


class ConfigSecurityError(ValueError):
    """Raised when configuration violates safety rules."""


def assert_no_secret_keys(mapping, *, scope="configuration"):
    """Reject secret-like keys; secrets belong in environment variables."""
    if not isinstance(mapping, dict):
        raise ConfigSecurityError(f"{scope} must be a JSON object.")
    for key in mapping:
        lowered = str(key).lower()
        if any(pattern in lowered for pattern in SECRET_KEY_PATTERNS):
            raise ConfigSecurityError(
                f"{scope} key '{key}' looks like a secret; store secrets in environment variables."
            )
    return mapping


def validate_public_https_url(url, *, scope="base_url"):
    """Require public HTTPS endpoints; block loopback/private/metadata targets."""
    parsed = urlparse(url or "")
    if parsed.scheme != "https":
        raise ConfigSecurityError(f"{scope} must use https.")
    hostname = parsed.hostname
    if not hostname:
        raise ConfigSecurityError(f"{scope} must include a hostname.")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address is not None and (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
        or address.is_reserved
    ):
        raise ConfigSecurityError(
            f"{scope} must not target private, loopback, or metadata addresses."
        )
    if hostname.endswith(".internal"):
        raise ConfigSecurityError(f"{scope} must not target internal hostnames.")
    return url
