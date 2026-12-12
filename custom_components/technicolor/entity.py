"""Base entity for the Technicolor gateway."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TechnicolorCoordinator


def gateway_device_info(coordinator: TechnicolorCoordinator) -> DeviceInfo:
    """Device registry info for the gateway itself."""
    entry = coordinator.config_entry
    info = coordinator.data.system_info
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=(info.product_name if info and info.product_name else "Technicolor gateway"),
        manufacturer=info.product_vendor if info else None,
        model=info.product_name if info else None,
        serial_number=info.serial_number if info else None,
        sw_version=info.firmware_version if info else None,
        hw_version=info.hardware_version if info else None,
        configuration_url=f"http://{entry.data['host']}:{entry.data.get('port', 80)}",
    )


class TechnicolorGatewayEntity(CoordinatorEntity[TechnicolorCoordinator]):
    """An entity belonging to the gateway device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TechnicolorCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}-{key}"
        self._attr_device_info = gateway_device_info(coordinator)
