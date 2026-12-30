__author__ = "Jérôme Cuq"

import asyncio
import logging
import threading
from collections.abc import Callable, Coroutine
from functools import partial
from typing import Any

class HAApiImport:
    HAFilesAvailable:bool = True

try:
    from homeassistant.core import Event, EventStateChangedData, HomeAssistant, async_get_hass, callback
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers.event import async_track_state_change_filtered, TrackStates
    from homeassistant.helpers.start import async_at_started
except ModuleNotFoundError:
    HAApiImport.HAFilesAvailable = False


class HAHelpers:
    async def call_sync_func_outside_ha(
        hass:HomeAssistant,
        wait:bool,
        job_end_func:Callable[[asyncio.Future], None],
        sync_func: Callable[..., Coroutine[Any, Any, Any]],
        *args: Any,
        **kwargs: Any,
    ) -> any:
        """ Call a sync function outside the HA thread, using the job executor
            if 'wait' is True : wait for the sync_func to end and return its return value
            if 'wait' is False:
                - if 'job_end_func' is not None, it will be called (with a future as parameter) at the end of sync_func execution
                  you can catch exception in job_end_func when calling future.result()
                - if 'job_end_func' is None, a asyncio future object is returned
            Note : must be called from the HA thread"""
        if wait:
            return await hass.async_add_executor_job(partial(sync_func, *args, **kwargs))
        else:
            future:asyncio.Future = hass.async_add_executor_job(partial(sync_func, *args, **kwargs))
            if job_end_func is None:
                return future
            else:
                future.add_done_callback(job_end_func)
                return None

    def call_async_func_in_ha(
        hass:HomeAssistant,
        async_func: Callable[..., Coroutine[Any, Any, Any]],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Call a async function in HA thread from any thread"""
        future = async_func(*args, **kwargs)
        if threading.get_ident() == hass.loop_thread_id:
            # Already in HA thread : we create the task directly
            hass.async_create_task(future)
        else:
            # Not in HA thread : we send the call in a coroutine
            asyncio.run_coroutine_threadsafe(
                future, hass.loop
            )

    def call_sync_func_in_ha(
        hass:HomeAssistant,
        sync_func: Callable[..., Coroutine[Any, Any, Any]],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Call a sync function in HA thread from any thread.
           Note : given sync_func MUST be decorated with @callback"""
        if threading.get_ident() == hass.loop_thread_id:
            sync_func(*args, **kwargs)
        else:
            # call_soon_threadsafe only accepts *args, so we use partial for **kwargs
            hass.loop.call_soon_threadsafe(partial(sync_func, *args, **kwargs))

    def register_unload_callback(config_entry, callback:Callable[[], Any], logger, name):
        """ This is a helper that send explicit logs in case of any error during async_unload_entry() execution
            To use it, replace any call to config_entry.async_on_unload() by HAHelpers.register_unload_callback()
        """
        def traced_callback():
            logger.info(f"[UNLOAD] start unloading of {name}")

            try:
                result = callback()
            except Exception:
                import traceback
                traceback.print_exc()
                raise

            logger.info(f"[UNLOAD] unloading of {name} ended, result={result!r}",)
            return result

        config_entry.async_on_unload(traced_callback)


class HAApiWrapper:
    """ This class makes a bridge between Home Assistant API and HADeviceInterface """

    def __init__(self, hass_instance:HomeAssistant, config_entry:ConfigEntry, logger:logging.Logger, on_climate_change_async:Callable[[str,any,any], any], on_ha_started_async:Callable[[], any] = None, start_delai_sec:float = 0):
        self.logger:logging.Logger = logger
        self.on_climate_change_async = on_climate_change_async
        self.on_ha_started_async = on_ha_started_async
        self.start_delai_sec:float = start_delai_sec
        self.config_entry:ConfigEntry = config_entry
        self.hass:HomeAssistant = hass_instance
        self.running:bool = False

    def start(self):
        if not self.running:
            if self.hass and self.config_entry:
                self.logger.info("Connecting to HA...")
                HAHelpers.call_sync_func_in_ha(self.hass, self.__start)
            else:
                self.logger.error("could not get HomeAssistant objects. Please define 'hass_instance' and 'config_entry' in parameters when calling controller.start()")

    def stop(self):
        self.running = False

    def send_setpoint(self, ha_entity:str, value:float):
        if self.hass:
            HAHelpers.call_async_func_in_ha(self.hass, self.__send_setpoint, ha_entity, value)

    #@callback
    def __start(self):
        if self.config_entry:
            self.logger.info('Connexion to Home Assistant API : SUCCESS')
            self.running = True
            # Wait for HA to be fully started before executing __on_ha_started
            # or execute it immediatly if HA is already started
            self.config_entry.async_on_unload(
                async_at_started(self.hass, self.__on_ha_started)
            )
    
        if not self.config_entry:
            self.logger.error('Connexion to Home Assistant API : FAILURE')
    
    async def __send_setpoint(self, ha_entity:str, value:float):
        if self.running:
            # Call the climate.set_temperature service directly in Python
            target_entity_id = f"climate.{ha_entity}"
            try:
                await self.hass.services.async_call(
                    domain="climate",
                    service="set_temperature",
                    service_data={
                        "entity_id": target_entity_id,
                        "temperature": value,
                        "hvac_mode": "heat",
                    },
                    blocking=True
                )
            except Exception as exc:
                if self.running:
                    self.logger.error(f"exception occured in HAApiWrapper.__send_setpoint(): {exc}")

    async def __on_ha_started(self, hass:HomeAssistant):
        if self.running:
            self.logger.info('Home Assistant fully started, getting all current states')

            if self.on_ha_started_async is not None:
                await self.on_ha_started_async()

            if self.start_delai_sec>0:
                await asyncio.sleep(self.start_delai_sec)

            # Getting all "initial" states of all climate entities
            all_states = self.hass.states.async_all()
            entites_climate = [state for state in all_states if state.domain == "climate"]
            for state in entites_climate:
                await self.__climate_change_listener(Event("state_changed", {"entity_id": state.entity_id, "old_state": None, "new_state": state}) )

            self.logger.info('Tracking all state changes in HA climate devices')
            # Tracks everything in the 'climate' domain
            track_filter = TrackStates(
                all_states=False, 
                entities=set(), 
                domains={"climate"}
            )

            # Listening for state changes on all climate entities
            tracker = async_track_state_change_filtered(self.hass, track_filter, self.__climate_change_listener)
            self.config_entry.async_on_unload(tracker.async_remove)

    # Function called when a change is detected on a climate entity in HA
    async def __climate_change_listener(self, event: Event[EventStateChangedData]):
        if self.running:
            old_state = event.data.get("old_state")
            new_state = event.data.get("new_state")
            entity:str = event.data.get("entity_id")
            if entity.startswith('climate.'):
                # Filter entities of the 'climate' domain
                await self.on_climate_change_async(entity[len('climate.'):], old_state, new_state)
