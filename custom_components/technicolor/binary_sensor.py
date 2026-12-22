"""Binary sensors for a Technicolor gateway."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import GatewayData, TechnicolorCoordinator
from .entity import TechnicolorGatewayEntity


@dataclass(frozen=True, kw_only=True)
class TechnicolorBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a gateway binary sensor."""

    section: str
    value_fn: Callable[[GatewayData], bool | None]


def _attr(section: str, attr: str) -> Callable[[GatewayData], bool | None]:
    def getter(data: GatewayData):
        obj = getattr(data, section)
        return getattr(obj, attr) if obj is not None else None

    return getter


BINARY_SENSORS = (
    TechnicolorBinarySensorDescription(
        key="internet",
        section="internet",
        translation_key="internet",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda d: (
            d.internet.status.lower() == "connected"
            if d.internet and d.internet.status
            else None
        ),
    ),
    TechnicolorBinarySensorDescription(
        key="next_hop_ping",
        section="connection",
        translation_key="next_hop_ping",
        # The gateway runs these tests asynchronously, so the page mostly shows
        # "Ongoing" or a misleading failure; off until the library can run them
        entity_registry_enabled_default=False,
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_attr("connection", "next_hop_ping"),
    ),
    TechnicolorBinarySensorDescription(
        key="dns_ping",
        section="connection",
        translation_key="dns_ping",
        # The gateway runs these tests asynchronously, so the page mostly shows
        # "Ongoing" or a misleading failure; off until the library can run them
        entity_registry_enabled_default=False,
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_attr("connection", "first_dns_server_ping"),
    ),
    TechnicolorBinarySensorDescription(
        key="wifi",
        section="wireless",
        translation_key="wifi",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_attr("wireless", "enabled"),
    ),
    TechnicolorBinarySensorDescription(
        key="guest_wifi",
        section="guest_wireless",
        translation_key="guest_wifi",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_attr("guest_wireless", "enabled"),
    ),
    TechnicolorBinarySensorDescription(
        key="upnp",
        section="wan_services",
        translation_key="upnp",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_attr("wan_services", "upnp_enabled"),
    ),
    TechnicolorBinarySensorDescription(
        key="dmz",
        section="dmz",
        translation_key="dmz",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_attr("dmz", "enabled"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TechnicolorCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TechnicolorBinarySensor(coordinator, description)
        for description in BINARY_SENSORS
        if getattr(coordinator.data, description.section) is not None
    )


class TechnicolorBinarySensor(TechnicolorGatewayEntity, BinarySensorEntity):
    entity_description: TechnicolorBinarySensorDescription

    def __init__(
        self,
        coordinator: TechnicolorCoordinator,
        description: TechnicolorBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data)
