[![hacs_badge](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/integration)

[![license_badge](https://img.shields.io/github/license/shaiu/technicolor)](https://img.shields.io/github/license/shaiu/technicolor)

# technicolor

Home Assistant integration for routers running Technicolor/Vantiva firmware. It uses the local `technicolorgateway` library (`pytechnicolor`, https://github.com/havardgulldahl/techicolorgateway) and its data model.

Provided entities:

- **Device tracker** - every host known to the gateway (wired, Wi-Fi, guest, satellite), with interface, SSID, signal strength, IPv6, traffic counters and more as attributes.
- **Sensors** - CPU and memory usage, uptime, reboot cause, WAN IPv4/IPv6/gateway, DHCP lease expiry, number of connected devices and per-port Ethernet statistics.
- **Binary sensors** - internet connectivity, next-hop/DNS ping checks, Wi-Fi and guest Wi-Fi enabled, UPnP and DMZ (the last two are disabled by default).

All settings are read-only.

# configuration

Install as usual and then follow the UI configuration to enter the router IP address, port (default 80) and credentials. YAML configuration is no longer supported.
