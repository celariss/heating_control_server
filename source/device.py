__author__      = "Jérôme Cuq"

from datetime import datetime, timedelta, timezone

DEVICE_DEFAULT_UPDATED_DATE = datetime.fromisoformat("1000-01-01T01:00:00.000000+00:00")

class Device:
    lost_device_delay = 5

    def __init__(self, dev_name:str, entity:str, protocol_type:str, protocol_client_name:str, protocol_params: dict):
        self.entity:str = entity
        ### entity is the unique identifier of the device in the protocol,
        ### once set it should not be changed, even if the device name is changed
        
        self.name:str = dev_name
        ### name is the friendly name of the device.
        ### Initial value is the friendly name given by domotic server.
        ### After that, it can only be changed by the user (from GUI).

        self.protocol_type:str = protocol_type
        self.protocol_client_name:str = protocol_client_name
        self.protocol_params:dict = protocol_params
        self.current_temperature:float = 0.0
        self.min_temperature:float = 5.0
        self.max_temperature:float = 35.0
        self.setpoint:float = 0.0
        self.scheduled_setpoint:float = None
        # manual_setpoint_date is set when current setpoint is not the scheduled setpoint
        self.manual_setpoint_date:datetime = None
        self.reachable:bool = False # if device is reachable by the server
        self.last_updated:datetime = DEVICE_DEFAULT_UPDATED_DATE
        self.available:bool = False

    def __str__(self) -> str:
        return f"entity:'{self.entity}', name:'{self.name}'"

    def to_string(self):
        return(f"entity:'{self.entity}', name:'{self.name}', temp:'{self.current_temperature}', setpoint:'{self.setpoint}',"
               f"available:{self.available}, server:'{self.protocol_type}:{self.protocol_client_name}'")

    def update_available(self):
        """ A device is considered available if it is reachable and has been updated recently
        """
        if Device.lost_device_delay > 0:
            limit_time:datetime = datetime.now(timezone.utc)-timedelta(hours=Device.lost_device_delay)
            self.available = self.reachable and (self.last_updated > limit_time)
        else:
            self.available = self.reachable

    def hasScheduledSetpoint(self) -> bool:
        return self.scheduled_setpoint != None

    def enterManualMode(self):
        self.manual_setpoint_date = datetime.now()

    def exitManualMode(self):
        self.manual_setpoint_date = None

    def isInManualMode(self) -> bool:
        return self.manual_setpoint_date