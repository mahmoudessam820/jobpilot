"""Adapter registry."""

from apps.job_sources.adapters.base import ProviderAdapter
from apps.job_sources.adapters.errors import ProviderConfigError

_ADAPTERS: dict[str, type[ProviderAdapter]] = {}


def register_adapter(cls: type[ProviderAdapter]) -> type[ProviderAdapter]:
    if cls.provider_key in _ADAPTERS:
        raise ProviderConfigError(
            f"Adapter for provider '{cls.provider_key}' is already registered."
        )
    _ADAPTERS[cls.provider_key] = cls
    return cls


def get_adapter(provider_key: str) -> type[ProviderAdapter]:
    try:
        return _ADAPTERS[provider_key]
    except KeyError:
        raise ProviderConfigError(f"Unknown provider key: {provider_key}") from None


def registered_providers() -> list[str]:
    return sorted(_ADAPTERS)
