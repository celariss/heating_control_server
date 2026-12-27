__author__      = "Jérôme Cuq"

from device_interfaces.ha_device_interface import HADeviceInterface
from device_interfaces.device_interface_base import DeviceInterfaceBase
from protocols.ha_protocol_handler import HAProtocolHandler
#from device_interfaces.ha_device_interface import HADeviceInterface
from .mqtt_device_interface import MQTTDeviceInterface
from .device_interface_callbacks import DeviceInterfaceCallbacks
from protocols.mqtt_protocol_handler import MQTTProtocolHandler
from device import Device

import logging

class DeviceInterfaces:
    """
        This class manages communication with devices.
        It instanciates one device interface class for each protocol type.
    """
    def __init__(self, devices: dict[str,Device], auto_discovery:list[dict], callbacks:DeviceInterfaceCallbacks):
        """ctor for this class. Raises CfgError if some protocol settings are invalid

        :param devices: list of actual devices
        :type devices: dict[str,Device] (key is entity name)
        :param auto_discovery: auto_discovery parameters
        :type auto_discovery: list[dict]
        :param callbacks: Callback to the controller
        :type callbacks: DeviceInterfaceCallbacks
        :raises CfgError: in case of error in auto_discovery or device.protocol_params format
        """
        self.logger: logging.Logger = logging.getLogger('hcs.devint')
        self.interfaces:dict[str,DeviceInterfaceBase] = {}
        self.callbacks = callbacks

        autodiscovery_enabled_clients:list = [item['protocol_name'] for item in auto_discovery]
       
        MQTT = MQTTProtocolHandler.get_protocol_type()
        clients = self.callbacks.get_protocol_names_from_type(MQTT)
        for client in clients:
            self.logger.info(f"Auto discovery is {'enabled' if client in autodiscovery_enabled_clients else 'disabled'} "
                             f"for protocol client '{client}' on '{MQTT}' interface")
        prot_auto_discovery = self.__get_auto_discovery(auto_discovery, MQTT)
        prot_devices = self.__get_devices(devices, MQTT)
        self.logger.info(f"Initializing protocol <{MQTT}> : {len(prot_devices)} devices out of {len(devices)}")
        self.interfaces[MQTT] = MQTTDeviceInterface(prot_devices, prot_auto_discovery, callbacks)

        HA = HAProtocolHandler.get_protocol_type()
        clients = self.callbacks.get_protocol_names_from_type(HA)
        for client in clients:
            self.logger.info(f"Auto discovery is {'enabled' if client in autodiscovery_enabled_clients else 'disabled'} "
                             f"for protocol client '{client}' on '{HA}' interface")
        prot_auto_discovery = self.__get_auto_discovery(auto_discovery, HA)
        prot_devices = self.__get_devices(devices, HA)
        self.logger.info(f"Initializing protocol <{HA}> : {len(prot_devices)} devices out of {len(devices)}")
        self.interfaces[HA] = HADeviceInterface(prot_devices, prot_auto_discovery, callbacks)

    def start(self) -> bool:
        self.logger.info("starting device interfaces")
        res = True
        for protocol in self.interfaces:
            try:
                self.interfaces[protocol].start()
            except Exception as exc:
                self.logger.error(f"exception occured when starting {protocol} device interface: {exc}")
                res = False
        return res

    def stop(self):
        self.logger.info("stopping device interfaces")
        for protocol in self.interfaces:
            try:
                self.interfaces[protocol].stop()
            except Exception as exc:
                self.logger.error(f"exception occured when stoppping {protocol} device interface: {exc}")

    def on_client_connect(self, protocol_type: str, protocol_client_name: str):
        self.interfaces[protocol_type].on_client_connect(protocol_client_name)

    def on_client_disconnect(self, protocol_type: str, protocol_client_name: str):
        self.interfaces[protocol_type].on_client_disconnect(protocol_client_name)

    def on_client_message(self, protocol_type: str, protocol_client_name: str, message):
        self.interfaces[protocol_type].on_client_message(protocol_client_name, message)

    def on_server_alive_for_client(self, protocol_type: str, protocol_client_name: str, is_alive:bool):
        self.interfaces[protocol_type].on_server_alive_for_client(protocol_client_name, is_alive)

    def on_server_alive(self, is_alive:bool):
        for item in self.interfaces.values():
            item.on_server_alive(is_alive)

    def on_devices(self, devices:dict[str,Device]):
        for protocol_type in self.interfaces:
            prot_devices = self.__get_devices(devices, protocol_type)
            self.interfaces[protocol_type].on_devices(prot_devices)

    def on_discovered_devices(self, devices:dict[str,Device]):
        for protocol_type in self.interfaces:
            prot_devices = self.__get_devices(devices, protocol_type)
            self.interfaces[protocol_type].on_discovered_devices(prot_devices)

    # Ask for a device parameter change
    # param_name may be either :
    # - 'setpoint' : param_value must be a float.
    def set_device_parameter(self, device: Device, param_name:str, param_value):
        if param_name not in ['setpoint']:
            self.logger.error("set_device_parameter() : invalid param_name '"+param_name+"'")
        else:
            self.interfaces[device.protocol_type].set_device_parameter(device, param_name, param_value)


    # private methods
    def __get_devices(self, devices: dict[str,Device], protocol_type:str) -> dict[str,Device]:
        prot_devices:dict[str,Device] = {}
        for device in devices.values():
            if device.protocol_type == protocol_type:
                prot_devices[device.entity] = device
        return prot_devices

    def __get_auto_discovery(self, auto_discovery:list[dict], protocol_type:str) -> list:
        prot_auto_discovery:list = []
        if auto_discovery:
            for item in auto_discovery:
                if 'protocol_name' in item:
                    if self.callbacks.get_protocol_type_from_name(item['protocol_name']) == protocol_type:
                        prot_auto_discovery.append(item)
        return prot_auto_discovery
