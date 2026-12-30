from __future__ import annotations

import asyncio
import logging
import os

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP

from .const import *
from .mqtt_handler import MQTTHandler

# __package__ == custom_components.heating_control_srv
from pathlib import Path
import sys
DIR = os.path.join(Path(__file__).resolve().parent, 'heating_control_server')
sys.path.insert(0, str(DIR))

from controller import Controller
from errors import CfgError
from protocols.ha_api_wrapper import *

#######################################################################################
#      storage              #               Usage	                  #    Persistence
#######################################################################################
#                           #  initial config params (config_flow)          #
# config_entry.data         #  use hass.config_entries.async_update_entry() #  Yes
#                           #  to store any change in it                    #
# config_entry.options      #  options that can be changed                  #  Yes
# config_entry.runtime_data #  runtime data for current config entry        #  No
# hass.data[DOMAIN]	        #  shared data between entries                  #  No
#######################################################################################

class HeatingControlRuntimeData:
    def __init__(self):
        self.controller:Controller = None
        self.mqtt_handler:MQTTHandler = None
        self.ha_api_wrapper:HAApiWrapper = None

   
async def async_setup_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Set up integration from a config entry (TBD i.e. registered device ?).
    Will automatically load components to support devices (TBD previously ?) found on the network.
    """
    _LOGGER = logging.getLogger(__name__)
    _LOGGER.debug("%s.async_setup_entry()",DOMAIN)

    def __start_controller(heating_control_server:Controller):
        _LOGGER.info('starting Controller')
        try:
            # global_hass is needed by HA protocol handler in heating control server
            heating_control_server.start(parameters={'hass_instance':hass, 'config_entry':config_entry})
        except CfgError as exc:
            _LOGGER.error("Could not start heating server : "+exc.generic_desc)
            heating_control_server.stop()
            heating_control_server = None
            raise exc
        except Exception as exc:
            _LOGGER.error("unexpected exception : "+str(exc))
            raise exc
        if heating_control_server:
            _LOGGER.info("Heating control server started successfully")

    def __on_start_controller_ended(future:asyncio.Future):
        try:
            result = future.result()
        except Exception as err:
            _LOGGER.error("Exception while running Controller.start() : %s", err)

    async def __async_on_ha_stop(event):
        _LOGGER.info("HA is shutting down -> calling async_cleanup_entry()")
        await async_cleanup_entry(hass, config_entry)


    _LOGGER.info("Loading %s custom component entry",DOMAIN)

    # Getting options (default values must match those in config_flow.py since HA 
    # does not set them after entry creation until the user goes to parameters screen...)
    mqtt_relay = config_entry.options.get(CONF_MQTT_RELAY, False)
    server_enabled = config_entry.options.get(CONF_SERVER_ENABLED, True)

    runtime_data:HeatingControlRuntimeData = HeatingControlRuntimeData()
    config_entry.runtime_data = runtime_data

    # Register to the stop event of HA : we want to clean up with async_unload_entry()
    config_entry.async_on_unload(
        hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP,
            __async_on_ha_stop
        )
    )

    if mqtt_relay:
        runtime_data.mqtt_handler = MQTTHandler(hass, config_entry, _LOGGER, DOMAIN)
        # clean all previously published climate entities on MQTT (to avoid stale data)
        await runtime_data.mqtt_handler.clean_climate_topics()

    # Registers update listener to update config entry when options are updated.
    config_entry.async_on_unload(
        config_entry.add_update_listener(options_update_listener)
    )

    if server_enabled:
        runtime_data.controller = Controller('/config/', 'heating_ctrl_')
        # Starting controller in a thread outside HA
        await HAHelpers.call_sync_func_outside_ha(hass, False, __on_start_controller_ended, __start_controller, runtime_data.controller)

    if mqtt_relay:
        # HAApiWrapper will :
        # 1- call MQTTHandler.publish_climate_device_state for each state change in HA climate device
        # 2- call MQTTHandler.subscribe_new_setpoint_command as soon as HA is fully started.
        runtime_data.ha_api_wrapper = HAApiWrapper(
            hass,
            config_entry,
            _LOGGER,
            runtime_data.mqtt_handler.publish_climate_device_state,
            runtime_data.mqtt_handler.subscribe_new_setpoint_command
        )
        runtime_data.ha_api_wrapper.start()
        _LOGGER.info("MQTT relay gateway for heating control server started")
    
    return True


async def async_unload_entry(hass: HomeAssistant, config_entry: ConfigEntry):
    """Unload config entry."""
    
    _LOGGER = logging.getLogger(__name__)
    _LOGGER.debug("%s.async_unload_entry()",DOMAIN)
    await async_cleanup_entry(hass, config_entry)
    return True


async def async_cleanup_entry(hass: HomeAssistant, config_entry: ConfigEntry):
    """ This function stops the controller and cleanup everything. Not called automatically by HA. """

    _LOGGER = logging.getLogger(__name__)


    def __stop_controller(heating_control_server:Controller):
        _LOGGER.info('Stopping Controller ...')
        try:
            # global_hass is needed by HA protocol handler in heating control server
            heating_control_server.stop()
            _LOGGER.info('Controller stopped')
        except CfgError as exc:
            _LOGGER.error("async_unload_entry(): Could not stop heating server : "+str(exc.generic_desc))
        except Exception as exc:
            _LOGGER.error("async_unload_entry(): unexpected exception : "+str(exc))

    _LOGGER.info("Cleaning-up %s custom component entry resources ...", DOMAIN)
    runtime_data:HeatingControlRuntimeData = config_entry.runtime_data

    if runtime_data.ha_api_wrapper:
        runtime_data.ha_api_wrapper.stop()
        runtime_data.ha_api_wrapper = None

    if runtime_data.mqtt_handler:
        await runtime_data.mqtt_handler.clean_climate_topics()
        runtime_data.mqtt_handler = None
        _LOGGER.debug("Cleaned all climate topics")
    
    # called when an integration instance is removed from HA
    if runtime_data.controller:
        await HAHelpers.call_sync_func_outside_ha(hass, True, None, __stop_controller, runtime_data.controller)
        runtime_data.controller = None


async def async_migrate_entry(
    hass: HomeAssistant, config_entry: ConfigEntry
):
    """Migrate old entry to current entry format."""
    _LOGGER = logging.getLogger(__name__)
    _LOGGER.debug("Migrating entry from configuration version %s", config_entry.version)
    # TBD when configuration params list changes


async def options_update_listener(
    hass: HomeAssistant, config_entry: ConfigEntry
):
    _LOGGER = logging.getLogger(__name__)
    _LOGGER.info("%s.options_update_listener() : options have changed, reloading integration ...",DOMAIN)
    """Handle options update."""
    await hass.config_entries.async_reload(config_entry.entry_id)