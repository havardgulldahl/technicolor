"""Device tracker for hosts known to a Technicolor gateway."""
from __future__ import annotations

from typing import Any

from technicolorgateway.datamodels import NetworkDevice

from homeassistant.components.device_tracker import ScannerEntity, SourceType
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TechnicolorCoordinator

DEFAULT_DEVICE_NAME = "Unknown device"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up device trackers; new hosts are added as they appear."""
    coordinator: TechnicolorCoordinator = hass.data[DOMAIN][entry.entry_id]
    tracked: set[str] = set()

    @callback
    def add_new() -> None:
        new = [
            TechnicolorDeviceScanner(coordinator, mac)
            for mac in coordinator.data.devices
            if mac not in tracked
        ]
        tracked.update(entity.mac_address for entity in new)
        if new:
            async_add_entities(new)

    entry.async_on_unload(coordinator.async_add_listener(add_new))
    add_new()


class TechnicolorDeviceScanner(CoordinatorEntity[TechnicolorCoordinator], ScannerEntity):
    """A host known to the gateway (wired or Wi-Fi)."""

    _attr_source_type = SourceType.ROUTER

    def __init__(self, coordinator: TechnicolorCoordinator, mac: str) -> None:
        super().__init__(coordinator)
        self._mac = mac
        self._attr_unique_id = mac

    @property
    def _device(self) -> NetworkDevice | None:
        return self.coordinator.data.devices.get(self._mac)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def name(self) -> str:
        device = self._device
        if device is None:
            return DEFAULT_DEVICE_NAME
        return device.friendly_name or device.host_name or DEFAULT_DEVICE_NAME

    @property
    def is_connected(self) -> bool:
        device = self._device
        return device is not None and device.state == "1"

    @property
    def hostname(self) -> str | None:
        device = self._device
        return device.host_name if device else None

    @property
    def ip_address(self) -> str | None:
        device = self._device
        return str(device.ip_address) if device and device.ip_address else None

    @property
    def mac_address(self) -> str:
        return self._mac

    @property
    def device_info(self):
        return {"connections": {(CONNECTION_NETWORK_MAC, self._mac)}}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self._device
        if device is None:
            return {}
        attrs = {
            "interface": device.interface_tag,
            "interface_type": device.interface_type,
            "ssid": device.ssid,
            "radio": device.radio,
            "port": device.port,
            "speed": device.speed,
            "signal_strength": device.signal_strength,
            "ipv6": str(device.ipv6) if device.ipv6 else None,
            "device_type": device.device_type,
            "vendor_class": device.dhcp_vendor_class,
            "connected_since": device.connected_time.isoformat(),
            "bytes_sent": device.bytes_sent,
            "bytes_received": device.bytes_received,
            "is_guest": device.is_guest,
            "is_satellite": device.is_satellite,
        }
        return {k: v for k, v in attrs.items() if v is not None}
