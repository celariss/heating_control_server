__author__ = "Jérôme Cuq"

import common
import logging
from device import *
from errors import *
from protocols.ha_protocol_handler import HAProtocolHandler
from .device_interface_callbacks import DeviceInterfaceCallbacks
from .device_interface_base import DeviceInterfaceBase
from device import Device
import re

HAAvailable:bool = True
try:
    from device_interfaces.ha_api_wrapper import HAApiWrapper
except Exception:
    HAAvailable = False

class EDevHAAttr(Enum):
    """ Enumeration of device (and auto-discovery) attribute keys
        in home assistant states
    """
    name         = "friendly_name"
    current_temp = "current_temperature"
    max_temp     = "max_temp"
    min_temp     = "min_temp"
    setpoint     = "temperature"


class HADeviceInterface(DeviceInterfaceBase):
    # Implementation of DeviceInterfaceBase class

    def __init__(self, devices: dict[str, Device], auto_discovery: list[dict], callbacks: DeviceInterfaceCallbacks):
        global HAAvailable
        self.logger:logging.Logger = logging.getLogger('hcs.hadev')
        self.protocol_type = HAProtocolHandler.get_protocol_type()
        self.callbacks: DeviceInterfaceCallbacks = callbacks
        self.auto_discovered: dict[str, Device] = {}
        # list of devices declared in configuration file
        # dictionary key is entity name
        self.devices: dict[str, Device] = devices
        # list of devices published by automation server
        # dictionary key is entity name
        self.discovered_devices: dict[str, Device] = {}
        self.auto_discovery: list[dict] = auto_discovery
        self.client_name:str = ''
        clients:list = self.callbacks.get_protocol_names_from_type(HAProtocolHandler.get_protocol_type())
        if HAAvailable:
            if len(clients)==0:
                HAAvailable = False
                self.logger.info(f"Home Assistant API interface disabled ('{self.protocol_type}' protocol not present in configuration)")
            else:
                self.client_name = clients[0]
                self.logger.info(f"Home Assistant API interface enabled with protocol client '{self.client_name}'")
                self.ha_api_wrapper:HAApiWrapper = HAApiWrapper(self.__on_climate_change)
        else:
            self.logger.info("Home Assistant API interface disabled (API files are not accessible)")

    def stop(self):
        pass

    def set_device_parameter(self, device: Device, param_name:str, param_value):
        if param_name == 'setpoint' and HAAvailable:
            self.ha_api_wrapper.send_setpoint(device.entity, param_value)

    def on_devices(self, devices: dict[str, Device]):
        self.devices = devices
        
    def on_discovered_devices(self, devices: dict[str, Device]):
        self.discovered_devices = devices

    def on_client_message(self, protocol_client_name: str, message):
        pass

    def on_server_alive_for_client(self, protocol_client_name: str, is_alive: bool):
        pass

    def on_server_alive(self, is_alive: bool):
        # We need to get HA status to change devices availability to False if HA goes offline
        if is_alive == False:
            self.__on_not_reachable()

    def __str_2_device_reachable_state(data: str) -> bool:
        if data == 'unavailable' or data == '':
            return False
        return True

    def on_client_connect(self, protocol_client_name: str):
        pass

    def on_client_disconnect(self, protocol_client_name: str):
        pass

    # END OF DeviceInterfaceBase implementation

    # Private methods

    # Function called when a change is detected on a climate entity in HA
    # The goal here is to get the new state of the climate entity
    async def __on_climate_change(self, entity:str, old_state, new_state):
        #self.logger.debug(f"Entity change : id={entity}, state={new_state.attributes}")

        # Filter entities of the 'climate' domain
        if entity.startswith("climate."):
            # Replace "climate".entity with client_name.entity 
            entity = f"{self.client_name}.{entity.split('.')[1]}"
            if new_state is not None and entity in self.devices:
                self.__on_device_data(self.devices[entity], new_state, True)
            if new_state is not None and entity in self.discovered_devices:
                self.__on_device_data(self.discovered_devices[entity], new_state, False)

            for item in self.auto_discovery:
                client_name = item['protocol_name']
                # auto discovery is enabled
                if new_state is None:
                    if entity in self.auto_discovered:
                        self.logger.info(f"removed device in HA <{self.auto_discovered[entity]}>")
                        self.callbacks.on_removed_device(device)
                else:
                    device: Device = None
                    if not entity in self.auto_discovered:
                        device = Device('', entity, self.protocol_type, '', {})
                        self.auto_discovered[entity] = device
                    else:
                        device = self.auto_discovered[entity]
                    self.__on_device_data(device, new_state, False)

                    new_name:str = None
                    if EDevHAAttr.name.value in new_state.attributes:
                        new_name = str(new_state.attributes[EDevHAAttr.name.value]).strip('"\'')
                        if device.name == '' and new_name != '':
                            device.name = new_name

                    if not entity in self.discovered_devices:
                        if device.last_updated != DEVICE_DEFAULT_UPDATED_DATE and device.name != '':
                            # we add this device only if we have a name and a last_updated date
                            self.logger.info(f"discovered device in HA <{device}>")
                            self.callbacks.on_discovered_device(device)


    def __on_device_data(self, dev:Device, ha_state:dict, notify2callback:bool) -> bool:
        ### Process a update received from home assistant for given device
        #self.logger.debug(f"__on_device_data : id={dev.entity}, state={ha_state}")
        #self.logger.debug(f"device attr : name={ha_state.attributes.get(EDevHAAttr.name.value)}, current_temp={ha_state.attributes.get(EDevHAAttr.current_temp.value)}, setpoint={ha_state.attributes.get(EDevHAAttr.setpoint.value)}, min_temp={ha_state.attributes.get(EDevHAAttr.min_temp.value)}, max_temp={ha_state.attributes.get(EDevHAAttr.max_temp.value)}>")
        
        if ha_state.last_updated != dev.last_updated:
            if notify2callback:
                self.callbacks.on_device_last_updated(dev, ha_state.last_updated)
            dev.last_updated = ha_state.last_updated

        reachable = HADeviceInterface.__str_2_device_reachable_state(ha_state.state)
        if reachable != dev.reachable:
            if notify2callback:
                self.callbacks.on_device_reachable(dev, reachable)
            dev.reachable = reachable
        
        for key in ha_state.attributes:
            match key:
                case EDevHAAttr.current_temp.value:
                    value = ha_state.attributes[EDevHAAttr.current_temp.value]
                    if value != dev.current_temperature:
                        if notify2callback:
                            self.callbacks.on_device_current_temperature(dev, value)
                        dev.current_temperature = value

                case EDevHAAttr.min_temp.value:
                    value = ha_state.attributes[EDevHAAttr.min_temp.value]
                    if value != dev.min_temperature:
                        if notify2callback:
                            self.callbacks.on_device_min_temperature(dev, value)
                        dev.min_temperature = value

                case EDevHAAttr.max_temp.value:
                    value = ha_state.attributes[EDevHAAttr.max_temp.value]
                    if value != dev.max_temperature:
                        if notify2callback:
                            self.callbacks.on_device_max_temperature(dev, value)
                        dev.max_temperature = value

                case EDevHAAttr.setpoint.value:
                    value = ha_state.attributes[EDevHAAttr.setpoint.value]
                    if value != dev.setpoint:
                        if notify2callback:
                            self.callbacks.on_device_setpoint(dev, value)
                        dev.setpoint = value

    def __on_not_reachable(self, protocol_client_name: str = None):
        for dev in self.devices.values():
            if (protocol_client_name == None or dev.protocol_client_name == protocol_client_name) and dev.reachable:
                # This device is no longer available
                self.callbacks.on_device_reachable(dev, False)
                dev.reachable = False