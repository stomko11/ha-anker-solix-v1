"""Constants for the Anker SOLIX V1 Smart EV Charger integration."""

DOMAIN = "anker_solix_v1"
MANUFACTURER = "Anker"

CONF_UNIT_ID = "unit_id"
CONF_READ_ONLY = "read_only"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_KEEPALIVE = "keepalive"
CONF_REGISTER_FC = "register_fc"  # "holding" | "input", detected at setup

DEFAULT_SCAN_INTERVAL = 5
MIN_SCAN_INTERVAL = 2

# mDNS service type the official Anker integration uses for its Modbus devices; the V1 may
# or may not announce it - discovery then falls back to the network scan in the config flow.
ZEROCONF_TYPE = "_anker_power._udp.local."
