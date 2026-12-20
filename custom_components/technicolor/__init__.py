"""The technicolor integration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, PLATFORMS
from .config_flow import gateway_title
from .coordinator import TechnicolorCoordinator
from .entity import gateway_device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Technicolor from a config entry."""
    coordinator = TechnicolorCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    # Entries created before the model name was known are titled with the bare host
    host = entry.data["host"]
    if entry.title == host and coordinator.data.system_info:
        hass.config_entries.async_update_entry(
            entry, title=gateway_title(coordinator.data.system_info, host)
        )

    # Register the gateway first so tracked hosts can reference it via_device
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **gateway_device_info(coordinator)
    )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        coordinator: TechnicolorCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_shutdown()
    return unloaded
