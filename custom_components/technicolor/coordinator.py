"""Data update coordinator for the Technicolor integration."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from technicolorgateway import TechnicolorGateway
from technicolorgateway.datamodels import (
    DiagnosticsConnection,
    DmzSettings,
    FirewallSettings,
    InternetStatus,
    NetworkDevice,
    NetworkPort,
    SystemInfo,
    WanServices,
    WirelessSettings,
)

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, SCAN_INTERVAL, SETTINGS_EVERY_N_UPDATES

_LOGGER = logging.getLogger(__name__)


@dataclass
class GatewayData:
    """Everything read from the gateway in one update."""

    devices: dict[str, NetworkDevice] = field(default_factory=dict)
    # client MAC -> MAC of the mesh node it is attached to (gateway-attached clients are absent)
    access_points: dict[str, str] = field(default_factory=dict)
    system_info: SystemInfo | None = None
    internet: InternetStatus | None = None
    connection: DiagnosticsConnection | None = None
    ports: dict[str, NetworkPort] = field(default_factory=dict)
    wireless: WirelessSettings | None = None
    guest_wireless: WirelessSettings | None = None
    firewall: FirewallSettings | None = None
    wan_services: WanServices | None = None
    dmz: DmzSettings | None = None


class TechnicolorCoordinator(DataUpdateCoordinator[GatewayData]):
    """Poll a Technicolor gateway."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_HOST]}",
            update_interval=SCAN_INTERVAL,
        )
        self.api = TechnicolorGateway(
            entry.data[CONF_HOST],
            str(entry.data.get(CONF_PORT, 80)),
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
        )
        self._authenticated = False
        self._updates = 0
        self.registered_hosts: set[str] = set()
        self.last_seen: dict[str, datetime] = {}
        self._settings = GatewayData()

    async def _async_update_data(self) -> GatewayData:
        try:
            return await self.hass.async_add_executor_job(self._fetch)
        except Exception as err:
            self._authenticated = False
            raise UpdateFailed(f"Error communicating with gateway: {err}") from err

    def _optional(self, func, *args) -> Any:
        """Call a getter whose page may be missing on some firmware."""
        try:
            return func(*args)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("%s failed: %s", func.__name__, err)
            return None

    def _fetch(self) -> GatewayData:
        if not self._authenticated:
            self.api.authenticate()
            self._authenticated = True

        api = self.api
        data = GatewayData(
            devices={
                _mac(device): device for device in api.get_network_device_details()
            }
        )
        data.access_points = _access_points(data.devices)
        now = dt_util.utcnow()
        for mac, device in data.devices.items():
            if device.state == "1":
                self.last_seen[mac] = now
        data.system_info = self._optional(api.get_system_info_modal)
        data.internet = self._optional(api.get_internet_modal)
        data.connection = self._optional(api.get_diagnostics_connection_modal)
        data.ports = {
            port.name: port
            for port in self._optional(api.get_diagnostics_network_modal) or []
        }

        if self._updates % SETTINGS_EVERY_N_UPDATES == 0:
            s = self._settings
            s.wireless = self._optional(api.get_wireless_modal)
            s.guest_wireless = self._optional(api.get_wireless_modal, True)
            s.firewall = self._optional(api.get_firewall_modal)
            s.wan_services = self._optional(api.get_wanservices_modal)
            s.dmz = self._optional(api.get_dmz_modal)
        self._updates += 1

        s = self._settings
        data.wireless = s.wireless
        data.guest_wireless = s.guest_wireless
        data.firewall = s.firewall
        data.wan_services = s.wan_services
        data.dmz = s.dmz
        return data

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self.hass.async_add_executor_job(self._optional, self.api.logout)


def _mac(device: NetworkDevice) -> str:
    return _norm(device.mac_address)


_WDS = re.compile(r"^wds\d+\.\d+\.(\d+)\.\d+$")


def _access_points(devices: dict[str, NetworkDevice]) -> dict[str, str]:
    """Map clients to the mesh node they use.

    The gateway reports no AP MAC. Clients behind a node show up on a WDS
    interface ``wdsX.Y.<node>.<vlan>``, and the node itself (a "satellite")
    appears as a host on the same ``<node>`` index.
    """
    nodes: dict[str, str] = {}
    for mac, device in devices.items():
        match = _WDS.match(device.l2_interface or "")
        if device.is_satellite and match:
            nodes[match.group(1)] = mac
    result = {}
    for mac, device in devices.items():
        match = _WDS.match(device.l2_interface or "")
        if match and match.group(1) in nodes and nodes[match.group(1)] != mac:
            result[mac] = nodes[match.group(1)]
    return result


def last_seen(coordinator: TechnicolorCoordinator, mac: str) -> datetime | None:
    """When an offline host was last online: our own record, else the gateway's."""
    if mac in coordinator.last_seen:
        return coordinator.last_seen[mac]
    device = coordinator.data.devices.get(mac)
    if device is None or device.connected_time.year < 2000:
        return None
    return device.connected_time.replace(tzinfo=dt_util.get_default_time_zone())


def is_infrastructure(coordinator: TechnicolorCoordinator, mac: str) -> bool:
    """True for the gateway itself and mesh nodes, which aren't presence targets."""
    data = coordinator.data
    device = data.devices.get(mac)
    if device is not None and device.is_satellite:
        return True
    if mac in data.access_points.values():
        return True
    info = data.system_info
    return bool(info and info.mac_address and _norm(info.mac_address) == mac)


def _norm(mac: object) -> str:
    return str(mac).replace("-", ":").lower()
