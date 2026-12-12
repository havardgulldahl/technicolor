"""Sensors for a Technicolor gateway."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import GatewayData, TechnicolorCoordinator
from .entity import TechnicolorGatewayEntity


@dataclass(frozen=True, kw_only=True)
class TechnicolorSensorDescription(SensorEntityDescription):
    """Describes a gateway sensor."""

    value_fn: Callable[[GatewayData], Any]


def _percent(value: float | None) -> float | None:
    return round(value * 100, 1) if value is not None else None


def _uptime(data: GatewayData) -> int | None:
    info = data.system_info
    return int(info.uptime.total_seconds()) if info and info.uptime else None


def _str(value: Any) -> str | None:
    return str(value) if value is not None else None


SENSORS = (
    TechnicolorSensorDescription(
        key="cpu_usage",
        translation_key="cpu_usage",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _percent(d.system_info.cpu_usage) if d.system_info else None,
    ),
    TechnicolorSensorDescription(
        key="memory_usage",
        translation_key="memory_usage",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _percent(d.system_info.memory_usage) if d.system_info else None,
    ),
    TechnicolorSensorDescription(
        key="uptime",
        translation_key="uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_uptime,
    ),
    TechnicolorSensorDescription(
        key="reboot_cause",
        translation_key="reboot_cause",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.system_info.reboot_cause if d.system_info else None,
    ),
    TechnicolorSensorDescription(
        key="wan_ipv4",
        translation_key="wan_ipv4",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _str(d.internet.ipv4_address) if d.internet else None,
    ),
    TechnicolorSensorDescription(
        key="wan_ipv6",
        translation_key="wan_ipv6",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: _str(d.internet.ipv6_address) if d.internet else None,
    ),
    TechnicolorSensorDescription(
        key="wan_gateway",
        translation_key="wan_gateway",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: _str(d.internet.gateway) if d.internet else None,
    ),
    TechnicolorSensorDescription(
        key="lease_expires",
        translation_key="lease_expires",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: _local(d.internet.lease_expires) if d.internet else None,
    ),
    TechnicolorSensorDescription(
        key="connected_devices",
        translation_key="connected_devices",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: sum(1 for x in d.devices.values() if x.state == "1"),
    ),
)


def _local(value: datetime | None) -> datetime | None:
    from homeassistant.util import dt as dt_util

    return value.replace(tzinfo=dt_util.get_default_time_zone()) if value else None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: TechnicolorCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        TechnicolorSensor(coordinator, description)
        for description in SENSORS
        if description.value_fn(coordinator.data) is not None
    ]
    for name in coordinator.data.ports:
        entities.append(TechnicolorPortSensor(coordinator, name, "rx_bytes"))
        entities.append(TechnicolorPortSensor(coordinator, name, "tx_bytes"))
        entities.append(TechnicolorPortSensor(coordinator, name, "speed"))
    async_add_entities(entities)


class TechnicolorSensor(TechnicolorGatewayEntity, SensorEntity):
    entity_description: TechnicolorSensorDescription

    def __init__(
        self,
        coordinator: TechnicolorCoordinator,
        description: TechnicolorSensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)


class TechnicolorPortSensor(TechnicolorGatewayEntity, SensorEntity):
    """Per-port statistic; the router reports bytes as a formatted string."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(
        self, coordinator: TechnicolorCoordinator, port: str, attr: str
    ) -> None:
        super().__init__(coordinator, f"port-{port}-{attr}")
        self._port = port
        self._attr = attr
        self._attr_name = f"{port} {attr.replace('_', ' ')}"

    @property
    def native_value(self) -> str | None:
        port = self.coordinator.data.ports.get(self._port)
        return getattr(port, self._attr) if port else None
