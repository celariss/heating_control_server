__author__ = "Jérôme Cuq"

import asyncio

from device_interfaces.ha_entity_state import HAEntityState


class FakeHAApiWrapper:

    #entities:list[HAEntity] = []
    instance:FakeHAApiWrapper = None

    def __init__(self, hass_instance, config_entry, logger, on_climate_change_async:function, on_ha_started_async:function = None, start_delai_sec:float = 0):
        self.on_climate_change_async = on_climate_change_async
        self.on_ha_started_async = on_ha_started_async
        #self.start_delai_sec:float = start_delai_sec
        self.received_messages:dict = {}
        FakeHAApiWrapper.instance = self

    def start(self):
        self.received_messages.clear()
        asyncio.run(self.__on_ha_started())

    def stop(self):
        pass
        
    def send_setpoint(self, ha_entity:str, value:float):
        self.received_messages[ha_entity] = {'cmd':'setpoint', 'value':value}
        if self.on_climate_change_async:
            new_state:HAEntityState = HAEntityState.ctor(ha_entity, '-', value)
            asyncio.run(self.on_climate_change_async(ha_entity, None, new_state))

    def publish_entity(self, entity_state:HAEntityState):
        asyncio.run(self.on_climate_change_async(entity_state.entity_id[len('climate.'):], None, entity_state))

    async def __on_ha_started(self):
        if self.on_ha_started_async is not None:
            await self.on_ha_started_async()

        #if self.start_delai_sec>0:
        #    await asyncio.sleep(self.start_delai_sec)

        #for state in entites_climate:
        #    await self.on_climate_change_async(entity, old_state, new_state)
