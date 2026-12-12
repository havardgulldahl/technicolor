"""Constants for the Technicolor integration."""
from datetime import timedelta

DOMAIN = "technicolor"
PLATFORMS = ["device_tracker", "sensor", "binary_sensor"]

DEFAULT_PORT = 80

SCAN_INTERVAL = timedelta(seconds=30)
# Settings pages change rarely, so they are only fetched every Nth update
SETTINGS_EVERY_N_UPDATES = 10
