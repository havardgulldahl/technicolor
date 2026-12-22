"""Icon lookup based on DHCP vendor class."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC

# Order matters: the first matching prefix wins, so specific entries precede generic ones.
_VENDOR_ICONS: dict[str, str] = json.loads(
    (Path(__file__).parent / "vendor_icons.json").read_text(encoding="utf-8")
)

FALLBACK_ICON = "mdi:help-network"

# Entity domains of other integrations' devices with the same MAC, in priority order
_KIND_ICONS: dict[str, str] = {
    "camera": "mdi:cctv",
    "media_player": "mdi:television-play",
    "climate": "mdi:thermostat",
    "vacuum": "mdi:robot-vacuum",
    "lock": "mdi:lock",
    "alarm_control_panel": "mdi:shield-home",
    "cover": "mdi:window-shutter",
    "fan": "mdi:fan",
    "light": "mdi:lightbulb",
    "switch": "mdi:toggle-switch",
    "sensor": "mdi:eye",
}


def icon_for_vendor_class(*values: str | None) -> str:
    """Return an icon for the first value matching a known vendor class, else the fallback."""
    for value in values:
        if not value:
            continue
        lowered = value.lower()
        for prefix, icon in _VENDOR_ICONS.items():
            if lowered.startswith(prefix.lower()):
                return icon
    return FALLBACK_ICON


@lru_cache(maxsize=1)
def _oui() -> object:
    from ouilookup import OuiLookup  # imported lazily: loading reads the data file

    lookup = OuiLookup()
    lookup.query("000000")  # loads and caches the OUI data file
    return lookup


@lru_cache(maxsize=4096)
def _vendor(oui_prefix: str) -> str | None:
    (result,) = _oui().query(oui_prefix)
    return next(iter(result.values()))


def vendor_for_mac(mac: str | None) -> str | None:
    """Manufacturer registered with the IEEE for a MAC address."""
    digits = "".join(c for c in (mac or "") if c.isalnum())
    # Locally administered (randomized) addresses have no registered vendor
    if len(digits) < 12 or int(digits[1], 16) & 0x2:
        return None
    return _vendor(digits.upper())


def warm_oui_data() -> None:
    """Load the OUI database; blocking, so call from an executor."""
    _oui()


def registry_device_info(
    hass: HomeAssistant, mac: str, own_entry_id: str
) -> tuple[str | None, str | None, str | None]:
    """Manufacturer, model and icon from another integration's device with this MAC."""
    others = [
        device
        for device in dr.async_get(hass).async_get_devices(
            connections={(CONNECTION_NETWORK_MAC, mac)}
        )
        if device.config_entry_id != own_entry_id
    ]
    if not others:
        return None, None, None
    device = others[0]
    domains = {
        entry.domain
        for entry in er.async_entries_for_device(er.async_get(hass), device.id)
    }
    icon = next((i for d, i in _KIND_ICONS.items() if d in domains), None)
    return device.manufacturer, device.model, icon
