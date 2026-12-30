__author__      = "Jérôme Cuq"

from device import *

class DeviceInterfaceCallbacks:
    """ All the following notification functions must be called on received change on any device
        currently in configuration
        device: the device object that has changed
        value: the new value of the changed parameter. The new value must not be set in the device objet before calling this function
    """
    
    def on_device_reachable(self, device:Device, value:bool):
        pass

    def on_device_current_temperature(self, device:Device, value:float):
        pass

    def on_device_min_temperature(self, device:Device, value:float):
        pass

    def on_device_max_temperature(self, device:Device, value:float):
        pass

    def on_device_setpoint(self, device:Device, value:float):
        pass

    def on_device_last_updated(self, device:Device, value:datetime):
        pass

    def on_discovered_device(self, device:Device):
        pass

    def on_removed_device_from_protocol_client(self, device:Device):
        pass

    def get_protocol_type_from_name(self, client_name: str) -> str:
        pass

    def get_protocol_names_from_type(self, protocol_type: str) -> list[str]:
        pass

    def get_start_parameters(self) -> dict:
        pass
    
    # protocol_msg_params content depends on the protocol handler implementation
    def send_message_to_device(self, device:Device, protocol_msg_params:dict):
        pass

    def send_message_to_client(self, protocol_type:str, client_name:str, protocol_msg_params:dict):
        pass