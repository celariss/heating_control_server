__author__ = "Jérôme Cuq"

import asyncio
import logging
import threading
from collections.abc import Callable, Coroutine
from functools import partial
from typing import Any
from datetime import datetime, timezone

class HAEntityState:
    def __init__(self, hcs_entity_id:str, name:str, setpoint:float = 0, current_temp:float = 0):
        self.entity_id:str = HAEntityState.hcs_entity_name_2_ha(hcs_entity_id)    # str : identifiant complet (ex: "sensor.temperature_salon")
        self.domain:str    = 'climate'    # str : domaine de l'entité (ex: "sensor")
        self.object_id:str = hcs_entity_id.split('.')[1] if '.' in hcs_entity_id else hcs_entity_id    # str : identifiant sans domaine (ex: "temperature_salon")
        self.self:str = f"{setpoint:.1f}"        # str : valeur actuelle de l'état (toujours une chaîne, ex: "21.5", "on", "unavailable")
        self.attributes:dict[str, Any] = {}   # ReadOnlyDict[str, Any] : dictionnaire des attributs
        self.name:str = name         # str : friendly_name s'il existe, sinon entity_id
        self.last_changed:datetime = datetime.now(timezone.utc) # datetime (UTC) : dernier changement de .self
        self.last_updated:datetime = datetime.now(timezone.utc) # datetime (UTC) : dernier changement de .self ou .attributes
        self.state = 'idle' # heating, cooling, idle, off, unavailable, unknown
        #self.context       # Context : contexte de l'événement ayant produit cet état
        self.attributes['friendly_name'] = self.name
        self.attributes['unit_of_measurement'] = '°C'
        self.attributes['current_temperature'] = current_temp
        self.attributes['temperature'] = setpoint
        self.attributes['min_temp'] = 5
        self.attributes['max_temp'] = 35
        self.attributes['hvac_action'] = 'idle' # heating, cooling, idle, off

    def hcs_entity_name_2_ha(hcs_entity:str) -> str:
        return f"climate.{hcs_entity.split('.')[1] if '.' in hcs_entity else hcs_entity}"


class FakeHAApiWrapper:

    #entities:list[HAEntity] = []
    instance:FakeHAApiWrapper = None

    def __init__(self, hass_instance, config_entry, logger, on_climate_change_async:function, on_ha_started_async:function = None, start_delai_sec:float = 0):
        self.on_climate_change_async = on_climate_change_async
        self.on_ha_started_async = on_ha_started_async
        #self.start_delai_sec:float = start_delai_sec
        FakeHAApiWrapper.instance = self

    def start(self):
        asyncio.run(self.__on_ha_started())

    def stop(self):
        pass
        
    def send_setpoint(self, ha_entity:str, value:float):
        pass

    def publish_entity(self, entity_state:HAEntityState):
        asyncio.run(self.on_climate_change_async(entity_state.entity_id[len('climate.'):], None, entity_state))

    async def __on_ha_started(self):
        if self.on_ha_started_async is not None:
            await self.on_ha_started_async()

        #if self.start_delai_sec>0:
        #    await asyncio.sleep(self.start_delai_sec)

        #for state in entites_climate:
        #    await self.on_climate_change_async(entity, old_state, new_state)
