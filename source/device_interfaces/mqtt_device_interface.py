__author__ = "Jérôme Cuq"

import copy
from datetime import datetime, timedelta, timezone
import common
import logging
from device import *
from errors import *
from .device_interface_callbacks import DeviceInterfaceCallbacks
from .device_interface_base import DeviceInterfaceBase
from protocols.mqtt_protocol_handler import MQTTProtocolHandler
import re


class EDevTopic(Enum):
    """ Enumeration of device (and auto-discovery) parameters topics
        A topic value is the id of this device parameter in configuration
    """    
    device_base_topic = "device_base_topic"
    on_current_temp_subtopic = "on_current_temp_subtopic"
    on_setpoint_subtopic = "on_setpoint_subtopic"
    on_state_subtopic = "on_state_subtopic"
    on_min_temp_subtopic = "on_min_temp_subtopic"
    on_max_temp_subtopic = "on_max_temp_subtopic"
    set_setpoint_subtopic = "set_setpoint_subtopic"
    on_last_updated_subtopic = "on_last_updated_subtopic"

class EAutoDiscoveryTopic(Enum):
    """ Enumeration of auto-discovery specific parameters topics
    """
    friendly_name_subtopic = 'friendly_name_subtopic'

class MQTTDeviceInterface(DeviceInterfaceBase):
    # Implementation of DeviceInterfaceBase class

    def __init__(self, devices: dict[str, Device], auto_discovery: list[dict], callbacks: DeviceInterfaceCallbacks):
        self.logger = logging.getLogger('hcs.mqttdev')
        self.protocol_type = MQTTProtocolHandler.get_protocol_type()
        self.callbacks: DeviceInterfaceCallbacks = callbacks
        # list of devices declared in configuration file
        # dictionary key is entity name
        self.devices: dict[str, Device] = copy.deepcopy(devices)
        # We check the content of auto_discovery
        err:CfgError = self.__check_auto_discovery(auto_discovery)
        if err: raise err
        # We check the content of devices
        err:CfgError = self.__check_devices(self.devices)
        if err: raise err
        # will contain "partially" auto discovered devices,
        # we wait for friendly_name AND last_update messages before deciding if a device can be automatically added
        # note : dictionary key is the device entity name
        self.__auto_discovered_pool: dict[str, Device] = {}
        # list of devices published by automation server
        # dictionary key is entity name
        self.discovered_devices: dict[str, Device] = {}
        self.auto_discovery_config: list[dict] = auto_discovery
        self.device_topic_re: re.Pattern = re.compile('([^/]+)/([^/]+)/?')

    def start(self):
        self.__auto_discovered_pool = {}

    def stop(self):
        pass

    def set_device_parameter(self, device: Device, param_name:str, param_value):
        if param_name == 'setpoint':
            topic = self.__get_mqtt_topic(
                device.protocol_params, EDevTopic.set_setpoint_subtopic.value)
            if topic:
                self.logger.info(f"[{device.protocol_client_name}]: Setting {param_name}"
                                 f" for device['{device.name}'] with value '{param_value}'")
                self.callbacks.send_message_to_device(
                    device, {'type': 'publish', 'topic': topic, 'payload': str(param_value)})
            else:
                self.logger.error("Missing topic '"+EDevTopic.set_setpoint_subtopic.value +
                                  "' in device '"+device.name+"' configuration")
        else:
            self.logger.warning(f'Can not set {param_name} on device [{device.protocol_client_name}] : invalid param <{param_name}>')

    def on_devices(self, devices: dict[str, Device]):
        # We check the content of devices
        old = self.devices
        self.devices = copy.deepcopy(devices)
        self.__check_devices(self.devices)
        self.__subscribe_to_devices(old)

    def on_discovered_devices(self, devices: dict[str, Device]):
        # We check the content of devices
        self.discovered_devices = copy.deepcopy(devices)
        self.__check_devices(self.discovered_devices)
    
    def on_client_message(self, client_name: str, message):
        dev:Device
        for dev in self.devices.values():
            self.__on_device_message(dev, client_name, message, True)
        for dev in self.discovered_devices.values():
            self.__on_device_message(dev, client_name, message, False)

        for item in self.auto_discovery_config:
            base_topic = item[EDevTopic.device_base_topic.value] + '/'
            if item['protocol_name']==client_name and message.topic.startswith(base_topic):
                match: re.Match = self.device_topic_re.match(message.topic[len(base_topic):])
                if match:
                    mqtt_entity = match.group(1)
                    if mqtt_entity != '':
                        entity = f"{client_name}.{mqtt_entity}"
                        command = match.group(2)
                        device: Device = None
                        if not entity in self.__auto_discovered_pool:
                            device = Device('', entity, self.protocol_type, client_name, {
                                EDevTopic.device_base_topic.value: base_topic + mqtt_entity,
                                EDevTopic.on_current_temp_subtopic.value: item[EDevTopic.on_current_temp_subtopic.value],
                                EDevTopic.on_setpoint_subtopic.value: item[EDevTopic.on_setpoint_subtopic.value],
                                EDevTopic.on_state_subtopic.value: item[EDevTopic.on_state_subtopic.value],
                                EDevTopic.on_min_temp_subtopic.value: item[EDevTopic.on_min_temp_subtopic.value],
                                EDevTopic.on_max_temp_subtopic.value: item[EDevTopic.on_max_temp_subtopic.value],
                                EDevTopic.set_setpoint_subtopic.value: item[EDevTopic.set_setpoint_subtopic.value],
                                EDevTopic.on_last_updated_subtopic.value: item[EDevTopic.on_last_updated_subtopic.value]
                            })
                            self.__auto_discovered_pool[entity] = device
                        else:
                            device = self.__auto_discovered_pool[entity]
                        self.__on_device_message(device, client_name, message, False)

                        new_lastupdated:str = None
                        if command == item[EDevTopic.on_last_updated_subtopic.value]:
                            new_lastupdated = str(message.payload).strip('"\'')
                        new_name:str = None
                        if command == item[EAutoDiscoveryTopic.friendly_name_subtopic.value]:
                            new_name = str(message.payload).strip('"\'')
                            if device.name == '' and new_name != '':
                                device.name = new_name

                        if new_lastupdated!=None or new_name!=None:
                            if entity in self.discovered_devices:
                                if new_lastupdated == '' or new_name == '':
                                    self.callbacks.on_removed_device_from_protocol_client(copy.deepcopy(device))
                            else:
                                if new_lastupdated!='' and new_name!='':
                                    # we add this device only if we have a name and a last_updated date
                                    self.callbacks.on_discovered_device(copy.deepcopy(device))

    def on_server_alive_for_client(self, client_name: str, is_alive: bool):
        # We need to get HA status to change devices availability to False if HA goes offline
        if is_alive == False:
            self.__on_not_reachable(client_name)

    def on_server_alive(self, is_alive: bool):
        # We need to get HA status to change devices availability to False if HA goes offline
        if is_alive == False:
            self.__on_not_reachable()

    def on_client_connect(self, client_name: str):
        if len(self.auto_discovery_config) > 0:
            # auto discovery is enabled
            for item in self.auto_discovery_config:
                base_topic: str = item[EDevTopic.device_base_topic.value]
                if not base_topic.endswith('/'):
                    base_topic = base_topic + '/#'
                else:
                    base_topic = base_topic + '#'
                self.logger.debug(
                    "["+client_name+"]: Subscribing for device auto-discovery on topic '"+base_topic+"'")
                self.callbacks.send_message_to_client(self.protocol_type, client_name, {
                                                      'type': 'subscribe', 'topic': base_topic})
        self.__subscribe_to_devices()

    def on_client_disconnect(self, client_name: str):
        # We need to get HA status to change devices availability to False if HA goes offline
        self.__on_not_reachable(client_name)
        self.__auto_discovered_pool = {}

    # END OF DeviceInterfaceBase implementation


    # Private methods

    def __str_2_device_reachable_state(data: str) -> bool:
        if data == 'unavailable' or data == '':
            return False
        return True
    
    def __check_auto_discovery(self, auto_discovery: list[dict]) -> CfgError:
        mandatories:list = [t.value for t in EDevTopic] + [t.value for t in EAutoDiscoveryTopic]
        for item in auto_discovery:
            missing: list = common.get_missing_mandatories(item, mandatories)
            if len(missing) > 0:
                return CfgError(ECfgError.MISSING_NODES, '/settings/auto_discovery', None, {'missing_children':missing}, self.logger)
            # We remove the trailing /, if present
            item[EDevTopic.device_base_topic.value] = item[EDevTopic.device_base_topic.value].rstrip('/')
            # We remove the starting /, if present
            self.__remove_parameter_starting_slash(item)
        return None

    def __check_devices(self, devices: dict[str, Device]) -> CfgError:
        mandatories:list = [t.value for t in EDevTopic]
        for device in devices.values():
            if device.protocol_type != MQTTProtocolHandler.get_protocol_type():
                return CfgError(ECfgError.BAD_VALUE, '/devices/'+device.name+"/protocol[name='"+device.protocol_client_name+"']/params", 'protocol_type', {'value':device.protocol_type},self.logger)
            missing: list = common.get_missing_mandatories(device.protocol_params, mandatories)
            if len(missing) > 0:
                return CfgError(ECfgError.MISSING_NODES, '/devices/'+device.name+"/protocol[name='"+device.protocol_client_name+"']/params", None, {'missing_children':missing}, self.logger)
            # We remove the trailing /, if present
            device.protocol_params[EDevTopic.device_base_topic.value] = device.protocol_params[EDevTopic.device_base_topic.value].rstrip('/')
            # We remove the starting /, if present
            self.__remove_parameter_starting_slash(device.protocol_params)
        return None

    def __remove_parameter_starting_slash(self, map: dict):
        for item in map.keys():
            if item.endswith('_subtopic'):
                map[item] = map[item].lstrip('/')

    def __subscribe_to_devices(self, old_devices: dict[str, Device] = None):
        current_subscriptions: dict[str, Device] = {}
        if old_devices:
            current_subscriptions = old_devices

        for entity in self.devices:
            if entity in current_subscriptions:
                # We already subscribed for changes on this device
                current_subscriptions.pop(entity)
            else:
                # We need to subscribe for changes on this device
                device:Device = self.devices[entity]
                self.__subscribe(device)

        # Every device name left in current_subscriptions must be unsubcribed
        for device in current_subscriptions.values():
            # We need to unsubscribe for changes on this device
            self.__subscribe(device, 'unsubscribe')

    def __subscribe(self, device: Device, operation='subscribe'):
        """Subscribe or unsubscribe topics for given device

        :param device: device to (un)subscribe to
        :type device: Device
        :param operation: one of ['subscribe', 'unsubscribe'], defaults to 'subscribe'
        :type operation: str, optional
        """
        subtopics = [(EDevTopic.on_current_temp_subtopic.value,'current temperature'),
                     (EDevTopic.on_setpoint_subtopic.value, 'temperature setpoint'),
                     (EDevTopic.on_state_subtopic.value, 'state'), 
                     (EDevTopic.on_min_temp_subtopic.value, 'min temperature'),
                     (EDevTopic.on_max_temp_subtopic.value, 'max temperature'),
                     (EDevTopic.on_last_updated_subtopic.value, 'last updated')]
        for item in subtopics:
            topic = self.__get_mqtt_topic(device.protocol_params, item[0])
            name = item[1]
            if topic:
                self.logger.debug(f"[{device.protocol_client_name}]: {operation} for device['" +
                              device.name+"'] "+name+" with topic '"+topic+"'")
                self.callbacks.send_message_to_device(device, {'type': operation, 'topic': topic})

    def __on_device_message(self, dev:Device, clientname:str, message, notify2callback:bool) -> bool:
        """ Process a message received from MQTT broker for given device
            message is ignored if it is not for this device 
        """
        
        topic_name = self.__get_topic_name(dev, clientname, message.topic)
        if topic_name == None:
            # This message is not for this device
            return False

        err_text:str = f"on_client_message(): Received invalid data on '{topic_name}' : "
        
        if topic_name==EDevTopic.on_setpoint_subtopic.value:
            floatData = common.toFloat(
                message.payload, self.logger, err_text, empty_allowed=True)
            if floatData:
                if notify2callback:
                    self.callbacks.on_device_setpoint(dev, floatData)
                dev.setpoint = floatData
        
        elif topic_name==EDevTopic.on_current_temp_subtopic.value:
            floatData = common.toFloat(
                message.payload, self.logger, err_text, empty_allowed=True)
            if floatData:
                if notify2callback:
                    self.callbacks.on_device_current_temperature(dev, floatData)
                dev.current_temperature = floatData

        elif topic_name==EDevTopic.on_state_subtopic.value:
            state = MQTTDeviceInterface.__str_2_device_reachable_state(message.payload)
            if notify2callback:
                self.callbacks.on_device_reachable(dev, state)
            dev.reachable = state
            dev.update_available()
        
        elif topic_name==EDevTopic.on_min_temp_subtopic.value:
            floatData = common.toFloat(
                message.payload, self.logger, err_text, empty_allowed=True)
            if floatData:
                if notify2callback:
                    self.callbacks.on_device_min_temperature(dev, floatData)
                dev.min_temperature = floatData
                        
        elif topic_name==EDevTopic.on_max_temp_subtopic.value:
            floatData = common.toFloat(
                message.payload, self.logger, err_text, empty_allowed=True)
            if floatData:
                if notify2callback:
                    self.callbacks.on_device_max_temperature(dev, floatData)
                dev.max_temperature = floatData

        elif topic_name==EDevTopic.on_last_updated_subtopic.value:
            if str(message.payload)=='':
                last_updated = DEVICE_DEFAULT_UPDATED_DATE
            else:
                last_updated = common.str2datetime(str(message.payload), dev.last_updated)
            if notify2callback:
                self.callbacks.on_device_last_updated(dev, last_updated)
            dev.last_updated = last_updated
            dev.update_available()
        else:
            return False
        return True

    def __on_not_reachable(self, client_name: str = None):
        for dev in self.devices.values():
            if (client_name == None or dev.protocol_client_name == client_name) and dev.reachable:
                # This device is no longer available
                self.callbacks.on_device_reachable(dev, False)
                dev.reachable = False

    def __get_mqtt_topic(self, mqtt_device_params, topic) -> str:
        if topic in mqtt_device_params:
            return mqtt_device_params[EDevTopic.device_base_topic.value]+'/'+mqtt_device_params[topic]
        return None

    def __get_topic_name(self, dev:Device, clientName:str, mqtt_topic:str) -> str:
        """ return the name of the topic (the key in mqtt_device_params) corresponding to the mqtt_topic
            return None if the given mqtt_topic does not come from the client of the device, or if the topic is not for this device
        """
        if dev.protocol_client_name == clientName:
            base_topic = dev.protocol_params[EDevTopic.device_base_topic.value]
            if mqtt_topic.startswith(base_topic+'/'):
                sub_topic = mqtt_topic[len(base_topic)+1:]
                for name in dev.protocol_params:
                    if dev.protocol_params[name] == sub_topic:
                        return name
        return None
