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
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfDataRate,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.util import dt as dt_util
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from technicolorgateway.datamodels import NetworkDevice

from .const import DOMAIN
from .coordinator import GatewayData, TechnicolorCoordinator, last_seen
from .entity import TechnicolorGatewayEntity


@dataclass(frozen=True, kw_only=True)
class TechnicolorSensorDescription(SensorEntityDescription):
    """Describes a gateway sensor."""

    value_fn: Callable[[GatewayData], Any]


def _percent(value: float | None) -> float | None:
    return round(value * 100, 1) if value is not None else None


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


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
    if coordinator.data.system_info and coordinator.data.system_info.uptime:
        entities.append(TechnicolorLastBootSensor(coordinator))
    async_add_entities(entities)

    registry = er.async_get(hass)
    tracked: set[str] = set()
    last_seen_sensors: dict[str, TechnicolorLastSeenSensor] = {}

    @callback
    def add_hosts() -> None:
        new = []
        for mac, device in coordinator.data.devices.items():
            # "Last seen" only exists while a host is offline and has a time
            sensor = last_seen_sensors.get(mac)
            if device.state == "1":
                # also clears entries left by earlier runs or versions
                stale = registry.async_get_entity_id("sensor", DOMAIN, f"{mac}-last_seen")
                if sensor is None and stale:
                    registry.async_remove(stale)
                if sensor is not None:
                    del last_seen_sensors[mac]
                    hass.async_create_task(sensor.async_remove(force_remove=True))
            elif sensor is None and last_seen(coordinator, mac) is not None:
                sensor = last_seen_sensors[mac] = TechnicolorLastSeenSensor(
                    coordinator, mac
                )
                new.append(sensor)
            if mac in tracked:
                continue
            # Offline hosts without an address are usually ghost entries; only
            # create their detail sensors once they have actually been online
            if device.state != "1":
                continue
            tracked.add(mac)
            new.extend(TechnicolorHostSensor(coordinator, mac, d) for d in HOST_SENSORS)
            new.append(TechnicolorAccessPointSensor(coordinator, mac))
        if new:
            async_add_entities(new)

    entry.async_on_unload(coordinator.async_add_listener(add_hosts))
    add_hosts()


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


class TechnicolorLastBootSensor(TechnicolorGatewayEntity, SensorEntity):
    """When the gateway last booted; Home Assistant ignores small drift."""

    _attr_device_class = SensorDeviceClass.UPTIME
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "last_boot"

    def __init__(self, coordinator: TechnicolorCoordinator) -> None:
        super().__init__(coordinator, "last_boot")

    @property
    def native_value(self) -> datetime | None:
        info = self.coordinator.data.system_info
        if info is None or info.uptime is None:
            return None
        return dt_util.utcnow() - info.uptime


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


@dataclass(frozen=True, kw_only=True)
class TechnicolorHostSensorDescription(SensorEntityDescription):
    """Describes a sensor for one host on the gateway."""

    value_fn: Callable[[NetworkDevice], Any]


def _band(d: NetworkDevice) -> str | None:
    return (
        "2.4 GHz" if d.is_24ghz else "5 GHz" if d.is_5ghz else "6 GHz" if d.is_6ghz else None
    )


def _network(d: NetworkDevice) -> str:
    return "Guest" if d.is_guest else "Main"


HOST_SENSORS = (
    TechnicolorHostSensorDescription(
        key="ip", name="IP address", icon="mdi:ip-network",
        value_fn=lambda d: _str(d.ip_address),
    ),
    TechnicolorHostSensorDescription(
        key="ipv6", name="IPv6 address", icon="mdi:ip-network",
        entity_registry_enabled_default=False,
        value_fn=lambda d: _str(d.ipv6),
    ),
    TechnicolorHostSensorDescription(
        key="network", name="Network", icon="mdi:lan",
        value_fn=_network,
    ),
    TechnicolorHostSensorDescription(
        key="connection", name="Connection", icon="mdi:connection",
        value_fn=lambda d: d.interface_type or d.interface_tag,
    ),
    TechnicolorHostSensorDescription(
        key="band", name="Band", icon="mdi:wifi", value_fn=_band,
    ),
    TechnicolorHostSensorDescription(
        key="ssid", name="SSID", icon="mdi:wifi", value_fn=lambda d: d.ssid,
    ),
    TechnicolorHostSensorDescription(
        key="link_speed", name="Link speed",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: _number(d.speed),
    ),
    TechnicolorHostSensorDescription(
        key="dhcp_lease_remaining", name="DHCP lease remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        value_fn=lambda d: d.lease_time_remaining,
    ),
    TechnicolorHostSensorDescription(
        key="dhcp_vendor_class", name="DHCP vendor class", icon="mdi:tag",
        value_fn=lambda d: d.dhcp_vendor_class,
    ),
    TechnicolorHostSensorDescription(
        key="connected_since", name="Connected since",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _local(d.connected_time),
    ),
    TechnicolorHostSensorDescription(
        key="bytes_sent", name="Bytes sent",
        device_class=SensorDeviceClass.DATA_SIZE, native_unit_of_measurement=UnitOfInformation.BYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.bytes_sent,
    ),
    TechnicolorHostSensorDescription(
        key="bytes_received", name="Bytes received",
        device_class=SensorDeviceClass.DATA_SIZE, native_unit_of_measurement=UnitOfInformation.BYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.bytes_received,
    ),
)


def _online(coordinator: TechnicolorCoordinator, mac: str) -> bool:
    device = coordinator.data.devices.get(mac)
    return device is not None and device.state == "1"


class TechnicolorLastSeenSensor(CoordinatorEntity[TechnicolorCoordinator], SensorEntity):
    """When a host was last online; exists only while the host is offline."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_name = "Last seen"

    def __init__(self, coordinator: TechnicolorCoordinator, mac: str) -> None:
        super().__init__(coordinator)
        self._mac = mac
        self._attr_unique_id = f"{mac}-last_seen"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_NETWORK_MAC, mac)},
            via_device=(DOMAIN, coordinator.config_entry.entry_id),
        )

    @property
    def native_value(self) -> datetime | None:
        return last_seen(self.coordinator, self._mac)


class TechnicolorAccessPointSensor(CoordinatorEntity[TechnicolorCoordinator], SensorEntity):
    """Which access point (gateway or mesh node) a Wi-Fi host is attached to."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Access point"
    _attr_icon = "mdi:access-point-network"

    def __init__(self, coordinator: TechnicolorCoordinator, mac: str) -> None:
        super().__init__(coordinator)
        self._mac = mac
        self._attr_unique_id = f"{mac}-access_point"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_NETWORK_MAC, mac)},
            via_device=(DOMAIN, coordinator.config_entry.entry_id),
        )

    @property
    def available(self) -> bool:
        return super().available and _online(self.coordinator, self._mac)

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data
        device = data.devices.get(self._mac)
        if device is None or device.is_ethernet:
            return None
        node = data.devices.get(data.access_points.get(self._mac, ""))
        if node is not None:
            return node.friendly_name or node.host_name
        return "Gateway"

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        node = self.coordinator.data.access_points.get(self._mac)
        return {"access_point_mac": node} if node else {}


class TechnicolorHostSensor(CoordinatorEntity[TechnicolorCoordinator], SensorEntity):
    """A diagnostic value of one host, shown on that host's device page."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    entity_description: TechnicolorHostSensorDescription

    def __init__(
        self,
        coordinator: TechnicolorCoordinator,
        mac: str,
        description: TechnicolorHostSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._mac = mac
        self._attr_unique_id = f"{mac}-{description.key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_NETWORK_MAC, mac)},
            via_device=(DOMAIN, coordinator.config_entry.entry_id),
        )

    @property
    def available(self) -> bool:
        return super().available and _online(self.coordinator, self._mac)

    @property
    def native_value(self) -> Any:
        device = self.coordinator.data.devices.get(self._mac)
        return self.entity_description.value_fn(device) if device else None
