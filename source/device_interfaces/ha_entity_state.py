
from datetime import datetime, timezone
from typing import Any


class HAEntityState:
    """ this class reproduce the content of entity state as it is received from HA PI  """
    def __init__(self):
        self.entity_id:str         # str : identifiant complet (ex: "sensor.temperature_salon")
        self.domain:str            # str : domaine de l'entité (ex: "sensor")
        self.object_id:str         # str : identifiant sans domaine (ex: "temperature_salon")
        #self.self:str              # str : valeur actuelle de l'état (toujours une chaîne, ex: "21.5", "on", "unavailable")
        self.attributes:dict[str, Any]   # ReadOnlyDict[str, Any] : dictionnaire des attributs
        self.name:str              # str : friendly_name s'il existe, sinon entity_id
        self.last_changed:datetime # datetime (UTC) : dernier changement de .self
        self.last_updated:datetime # datetime (UTC) : dernier changement de .self ou .attributes
        self.state:str             # heating, cooling, idle, off, unavailable, unknown
        self.context:any           # Context : contexte de l'événement ayant produit cet état

    def ctor(hcs_entity_id:str, name:str, setpoint:float = 0, current_temp:float = 0) -> HAEntityState:
        res:HAEntityState = HAEntityState()
        res.entity_id = HAEntityState.hcs_entity_name_2_ha(hcs_entity_id)
        res.domain    = 'climate'
        res.object_id = hcs_entity_id.split('.')[1] if '.' in hcs_entity_id else hcs_entity_id
        #res.self = f"{setpoint:.1f}"
        res.attributes = {}
        res.name = name
        res.last_changed = datetime.now(timezone.utc)
        res.last_updated = datetime.now(timezone.utc)
        res.state = 'idle'
        res.attributes['friendly_name'] = res.name
        res.attributes['unit_of_measurement'] = '°C'
        res.attributes['current_temperature'] = current_temp
        res.attributes['temperature'] = setpoint
        res.attributes['min_temp'] = 5
        res.attributes['max_temp'] = 35
        res.attributes['hvac_action'] = 'idle'
        return res

    def fromHAPIState(state) -> HAEntityState:
        if not state:
            return None
        res = HAEntityState()
        res.entity_id    = state.entity_id
        res.domain       = state.domain
        res.object_id    = state.object_id
        res.attributes   = {k:v for k, v in state.attributes.items()}
        res.name         = state.name
        res.last_changed = state.last_changed
        res.last_updated = state.last_updated
        res.state        = state.state
        return res

    def hcs_entity_name_2_ha(hcs_entity:str) -> str:
        return f"climate.{hcs_entity.split('.')[1] if '.' in hcs_entity else hcs_entity}"