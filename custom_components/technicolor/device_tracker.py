"""Device tracker for hosts known to a Technicolor gateway."""
from __future__ import annotations

from typing import Any

from technicolorgateway.datamodels import NetworkDevice

from homeassistant.components.device_tracker import ScannerEntity, SourceType
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TechnicolorCoordinator, is_infrastructure, last_seen
from .icons import (
    FALLBACK_ICON,
    icon_for_vendor_class,
    registry_device_info,
    vendor_for_mac,
    warm_oui_data,
)

DEFAULT_DEVICE_NAME = "Unknown device"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up device trackers; new hosts are added as they appear."""
    coordinator: TechnicolorCoordinator = hass.data[DOMAIN][entry.entry_id]
    tracked: set[str] = set()
    await hass.async_add_executor_job(warm_oui_data)

    @callback
    def add_new() -> None:
        nodes = set(coordinator.data.access_points.values())
        new = [
            TechnicolorDeviceScanner(coordinator, mac)
            for mac in sorted(
                coordinator.data.devices, key=lambda m: (m not in nodes, m)
            )
            if mac not in tracked
        ]
        tracked.update(entity.mac_address for entity in new)
        if new:
            async_add_entities(new)

    # Re-enable trackers that an earlier version created disabled
    registry = er.async_get(hass)
    infrastructure = {
        mac for mac in coordinator.data.devices if is_infrastructure(coordinator, mac)
    }
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            reg.domain == "device_tracker"
            and reg.disabled_by is er.RegistryEntryDisabler.INTEGRATION
            and reg.unique_id not in infrastructure
        ):
            registry.async_update_entity(reg.entity_id, disabled_by=None)

    entry.async_on_unload(coordinator.async_add_listener(add_new))
    add_new()


def tracked_macs(coordinator: TechnicolorCoordinator) -> set[str]:
    """MACs of hosts whose device entry has been created already."""
    return coordinator.registered_hosts


class TechnicolorDeviceScanner(CoordinatorEntity[TechnicolorCoordinator], ScannerEntity):
    """A host known to the gateway (wired or Wi-Fi)."""

    _attr_source_type = SourceType.ROUTER
    # ScannerEntity defaults to disabled (most scanned clients aren't worth
    # tracking) and BaseTrackerEntity to diagnostic; here presence is the point
    _attr_entity_registry_enabled_default = True
    _attr_entity_category = None

    def __init__(self, coordinator: TechnicolorCoordinator, mac: str) -> None:
        super().__init__(coordinator)
        self._mac = mac
        self._attr_unique_id = mac
        coordinator.registered_hosts.add(mac)
        # Mesh nodes and the gateway still get a device, but no tracker by default
        self._attr_entity_registry_enabled_default = not is_infrastructure(
            coordinator, mac
        )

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
    def icon(self) -> str:
        device = self._device
        if device is None:
            return FALLBACK_ICON
        registry_icon = registry_device_info(
            self.hass, self._mac, self.coordinator.config_entry.entry_id
        )[2]
        return (
            registry_icon
            or icon_for_vendor_class(
                device.dhcp_vendor_class, device.product_class, vendor_for_mac(self._mac)
            )
        )

    @property
    def device_info(self) -> DeviceInfo:
        device = self._device
        data = self.coordinator.data
        node = data.access_points.get(self._mac)
        info = DeviceInfo(
            connections={(CONNECTION_NETWORK_MAC, self._mac)},
            identifiers={(DOMAIN, self._mac)},
            via_device=(
                (DOMAIN, node)
                if node in tracked_macs(self.coordinator)
                else (DOMAIN, self.coordinator.config_entry.entry_id)
            ),
        )
        if device is not None:
            info["name"] = self.name
            info["model"] = (
                device.product_class or device.dhcp_vendor_class or device.device_type
            )
        return info

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self._device
        if device is None:
            return {}
        attrs = {
            "gateway_name": device.friendly_name,
            "interface": device.interface_tag,
            "interface_type": device.interface_type,
            "connection": (
                "ethernet" if device.is_ethernet else "wifi" if device.ssid else None
            ),
            "band": (
                "2.4 GHz"
                if device.is_24ghz
                else "5 GHz"
                if device.is_5ghz
                else "6 GHz"
                if device.is_6ghz
                else None
            ),
            "ssid": device.ssid,
            "radio": device.radio,
            "port": device.port,
            "speed": device.speed,
            "signal_strength": device.signal_strength,
            "backhaul_type": device.backhaul_type,
            "ipv4": str(device.ipv4) if device.ipv4 else None,
            "ipv6": str(device.ipv6) if device.ipv6 else None,
            "device_type": device.device_type,
            "host_type": device.host_type,
            "vendor": vendor_for_mac(self._mac),
            "vendor_class": device.dhcp_vendor_class,
            "product_class": device.product_class,
            "lease_type": device.lease_type,
            "lease_time_remaining": device.lease_time_remaining,
            "firewall_zone": device.firewall_zone,
            "priority": device.priority,
            "connected_since": device.connected_time.isoformat(),
            "bytes_sent": device.bytes_sent,
            "bytes_received": device.bytes_received,
            "packets_sent": device.pkts_sent,
            "packets_received": device.pkts_received,
            "last_seen": (
                seen.isoformat()
                if device.state != "1" and (seen := last_seen(self.coordinator, self._mac))
                else None
            ),
            "is_guest": device.is_guest,
            "is_satellite": device.is_satellite,
        }
        return {k: v for k, v in attrs.items() if v is not None}
