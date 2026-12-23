"""All constants related to the ZHA component."""
from __future__ import annotations
import voluptuous as vol

# imports for all supported platforms
from homeassistant.components.sensor import DOMAIN as SENSOR



# The domain of your component. Should be equal to the name of your component.
DOMAIN = "heating_control_srv"
TITLE = "HeatingControlServerInstance"

# String IDs used by config_flow
# Each ID must be defined in strings.json
CONF_MQTT_RELAY = "mqtt_relay"
CONF_SERVER_ENABLED = "server_enabled"