__author__ = "Jérôme Cuq"

import logging

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, async_get_hass
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.event import async_track_state_change_filtered, TrackStates
from homeassistant.helpers.start import async_at_started

class HAApiWrapper:
    def __init__(self, logger:logging.Logger, on_climate_change_callback):
        self.logger:logging.Logger = logger
        self.on_climate_change_callback = on_climate_change_callback
        self.config_entry:ConfigEntry = None
        self.hass:HomeAssistant = async_get_hass()
        if self.hass:
            DOMAIN = "heating_control_srv"
            entries = self.hass.config_entries.async_entries(DOMAIN)
            if len(entries)>0:
                self.config_entry = entries[0]
                self.logger.info('Connexion to Home Assistant API : SUCCESS')
                # Wait for HA to be fully started before executing __on_ha_started
                # or execute it immediatly if HA is already started
                async_at_started(self.hass, self.__on_ha_started)
        
        if not self.config_entry:
            self.logger.error('Connexion to Home Assistant API : FAILURE')


    async def __on_ha_started(self, hass:HomeAssistant):
        self.logger.info('Home Assistant fully started')

            # Getting all "initial" states of all climate entities
        all_states = self.hass.states.async_all()
        entites_climate = [state for state in all_states if state.domain == "climate"]
        for state in entites_climate:
            await self.__climate_change_listener(Event("state_changed", {"entity_id": state.entity_id, "old_state": None, "new_state": state}) )

        # Tracks everything in the 'climate' domain
        track_filter = TrackStates(
            all_states=True, 
            entities=set(), 
            domains={"climate"}
        )

        # Listening for state changes on all climate entities
        unsub = async_track_state_change_filtered(self.hass, track_filter, self.__climate_change_listener)

    # Function called when a change is detected on a climate entity in HA
    async def __climate_change_listener(self, event: Event[EventStateChangedData]):
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        entity = event.data.get("entity_id")
        self.on_climate_change_callback(entity, old_state, new_state)

    def send_setpoint(entity:str, value:float):
        pass