__author__ = "Jérôme Cuq"

import copy
import datetime
import common
import json
import logging
import paho.mqtt.client as mqtt
from device import Device
from protocols.mqttclient import MQTTClient
from thread_base import ThreadBase
from .remote_client_base import RemoteClientBase
from .remote_control_callbacks import RemoteControlCallbacks
from errors import *


class MQTTRemoteClient(RemoteClientBase):
    def __init__(self, remote_name, config_remote_client, client: object, devices: dict[str, Device], discovered_devices: dict[str, Device], server_version:str, callbacks: RemoteControlCallbacks):
        self.logger = logging.getLogger('hcs.mqttremoteclient')
        self.config_remote_client = config_remote_client
        # list of devices declared in configuration file
        # dictionary key is entity name
        self.devices: dict[str,Device] = {}
        # list of devices published by automation server
        # dictionary key is entity name
        self.discovered_devices: dict[str,Device] = discovered_devices
        self.callbacks = callbacks
        self.remote_name = remote_name
        self.config_protocol = config_remote_client['protocol']
        self.client_name = self.config_protocol['name']
        self.server_version = server_version
        if not isinstance(client, MQTTClient):
            self.logger.error("Bad configuration for remote '"+self.remote_name +
                              "': '"+self.client_name+"' is not a MQTT connexion")
            raise CfgError(CfgError.BAD_VALUE, 'remote_control/protocol/name',
                           None, {'value': self.client_name}, self.logger)
        self.client: MQTTClient = client
        params: dict = self.config_protocol['params']
        missing: list = common.get_missing_mandatories(
            params,
            ['receive_topic', 'send_command_response_topic', 'send_scheduler_topic', 'send_devices_topic', \
             'send_entities_topic', 'send_device_states_base_topic', 'send_is_alive_topic', 'is_alive_period'])
        if len(missing) > 0:
            raise CfgError(ECfgError.MISSING_NODES, '/remote_control/protocol/params', None, {'missing_children': missing}, self.logger)

        self.receive_topic = params['receive_topic']
        self.send_command_response_topic = params['send_command_response_topic']
        self.send_scheduler_topic = params['send_scheduler_topic']
        self.send_devices_topic = params['send_devices_topic']
        self.send_entities_topic = params['send_entities_topic']
        self.send_device_states_base_topic = params['send_device_states_base_topic']
        self.send_is_alive_topic = params['send_is_alive_topic']

        self.is_alive:bool = False
        self.is_alive_period = common.toInt(params['is_alive_period'], self.logger, default=-1)
        if self.is_alive_period == -1:
            raise CfgError(ECfgError.BAD_VALUE, '/remote_control/protocol/params', 'is_alive_period', {'value': params['is_alive_period']}, self.logger)
        self.is_alive_thread: ThreadBase = ThreadBase()
        self.devices = copy.deepcopy(devices)

    def start(self):
        self.is_alive_thread.start(self.__is_alive_thread)

    def stop(self):
        self.is_alive_thread.stop()

    def get_name(self) -> str:
        return self.remote_name

    def get_client_name(self) -> str:
        return self.client_name

    def on_scheduler(self, scheduler_config: dict):
        self.logger.debug("MQTTRemoteClient.on_scheduler()")
        data_json = json.dumps(scheduler_config, default=str)
        self.__publish(data_json, self.send_scheduler_topic, 'send scheduler data', retain=True)

    def on_devices(self, devices: dict[str, Device]):
        self.__on_devices(devices, False)

    def on_discovered_devices(self, devices: dict[str, Device]):
        self.discovered_devices = devices
        self.__publish_discovered_devices()
    
    def on_client_connect(self):
        self.logger.debug("MQTTRemoteClient.on_client_connect()")
        
        # subscribe to commands topic
        self.client.subscribe(self.receive_topic, 1)

        scheduler = self.callbacks.get_scheduler_config()
        data_json = json.dumps(scheduler, default=str, ensure_ascii=False)
        self.__publish(data_json, self.send_scheduler_topic, 'send scheduler data', retain=True)
        # self.logger.debug(data_json)

        # Subscribe to output topic :
        # We need to erase all previous published data for old devices may be still there
        self.client.subscribe(self.send_device_states_base_topic+'/#', 1)

        self.__on_devices(self.devices, True)
        self.__publish_discovered_devices()

    def on_client_disconnect(self):
        self.logger.debug("MQTTRemoteClient.on_client_disconnect()")

    def on_server_alive(self, is_alive: bool):
        #self.logger.debug('on_server_alive()')
        self.is_alive = is_alive
        self.__send_is_alive()

    def on_client_message(self, message):
        self.logger.debug(f"MQTTRemoteClient.on_client_message({message.payload})")
        if isinstance(message, mqtt.MQTTMessage):
            command:str = '-'
            context = {'command':'-', 'params':{}}
            try:
                if message.topic.startswith(self.send_device_states_base_topic+'/'):
                    if message.payload != '':
                        # See if this topic is for a known device or an old one
                        mqttid = message.topic[len(self.send_device_states_base_topic)+1:]
                        found:bool = False
                        for device in self.devices.values():
                            devmqttid:str = MQTTRemoteClient.__str2mqtt(device.name)
                            if mqttid == devmqttid:
                                found = True
                                break
                        if not found:
                            self.__remove_device_topic(mqttid)

                elif message.topic == self.receive_topic:
                    try:
                        data = json.loads(message.payload)
                    except json.JSONDecodeError:
                        data = {}
                    err = self.__check_dico(self.receive_topic, data, ['command', 'params'])
                    if not err:
                        context = data
                        command = data['command']
                        params = data['params']

                        if command == 'set_setpoint' and not (err:=self.__check_dico(command, params, ['setpoint', 'device_name'])):
                            floatData = common.toFloat(
                                params['setpoint'], self.logger, "on_client_message(): Received invalid value on '"+message.topic+"' : ")
                            if floatData:
                                self.callbacks.set_device_parameter(
                                    self.remote_name, params['device_name'], 'setpoint', floatData, context)
                            else:
                                err = CfgError(ECfgError.BAD_VALUE, message.topic, None, {"value":str(params['setpoint'])}, self.logger)
                        
                        elif command == 'set_devices_order' and not (err:=self.__check_type(command, params, list)):
                            self.callbacks.set_devices_order(self.remote_name, params, context)
                        
                        elif command == 'set_device_name' and not (err:=self.__check_dico(command, params, ['old_name', 'new_name'])):
                            self.callbacks.set_device_name(self.remote_name, params['old_name'], params['new_name'], context)
                        
                        elif command == 'add_device' and not (err:=self.__check_dico(command, params, ['name', 'srventity'])):
                            self.callbacks.add_device(self.remote_name, params['name'], params['srventity'], context)
                        
                        elif command == 'set_device_entity' and not (err:=self.__check_dico(command, params, ['name', 'new_srventity'])):
                            self.callbacks.set_device_entity(self.remote_name, params['name'], params['new_srventity'], context)
                        
                        elif command == 'delete_device' and not (err:=self.__check_dico(command, params, ['name'])):
                            self.callbacks.delete_device(self.remote_name, params['name'], context)
                        
                        elif command == 'set_schedule' and not (err:=self.__check_type(command, params, dict)):
                            self.callbacks.set_schedule(self.remote_name, params, context)
                        
                        elif command == 'set_scheduler_settings' and not (err:=self.__check_type(command, params, dict)):
                            self.callbacks.set_scheduler_settings(self.remote_name, params, context)
                        
                        elif command == 'set_tempsets' and not (err:=self.__check_dico(command, params, ['temperature_sets', 'schedule_name'])):
                            self.callbacks.set_temperature_sets(
                                self.remote_name, params['temperature_sets'], params['schedule_name'], context)
                        
                        elif command == 'set_tempset_name' and not (err:=self.__check_dico(command, params, ['old_name', 'new_name', 'schedule_name'])):
                            self.callbacks.set_temperature_set_name(
                                self.remote_name, params['old_name'], params['new_name'], params['schedule_name'], context)
                        
                        elif command == 'set_schedule_name' and not (err:=self.__check_dico(command, params, ['old_name', 'new_name'])):
                            self.callbacks.set_schedule_name(self.remote_name, params['old_name'], params['new_name'], context)
                        
                        elif command == 'set_schedule_properties' and not (err:=self.__check_dico(command, params, ['name', 'new_name', 'parent'])):
                            self.callbacks.set_schedule_properties(self.remote_name, params['name'], params['new_name'], params['parent'], context)
                        
                        elif command == 'delete_schedule' and not (err:=self.__check_dico(command, params, ['schedule_name'])):
                            self.callbacks.delete_schedule(self.remote_name, params['schedule_name'], context)
                        
                        elif command == 'set_active_schedule' and not (err:=self.__check_dico(command, params, ['schedule_name'])):
                            self.callbacks.set_active_schedule(self.remote_name, params['schedule_name'], context)
                        
                        elif command == 'set_schedules_order' and not (err:=self.__check_type(command, params, list)):
                            self.callbacks.set_schedules_order(self.remote_name, params, context)
                        
                        else:
                            if not err:
                                err = CfgError(ECfgError.BAD_VALUE, message.topic, None, {"value":'command: '+command}, self.logger)
                        
                    if err:
                        self.on_server_response(context, 'failure', err.to_dict())
            except Exception as exc:
                self.logger.error("on_client_message(): Exception handling received data on topic '" +
                                  message.topic+"', data: '"+str(message.payload)+"'")
                #self.logger.error(str(exc))
                err = CfgError(ECfgError.EXCEPTION, message.topic, None, {'exception':str(exc)}, self.logger)
                self.on_server_response(context, 'failure', err.to_dict())

    def send_device_data(self, device:Device):
        mqttid:str = MQTTRemoteClient.__str2mqtt(device.name)
        topic = self.__get_device_states_topic(mqttid)
        data_json:str = json.dumps(
            {"current_temp": device.current_temperature,
             "setpoint": device.setpoint,
             "state": str(device.available).lower(),
             "min_temp": device.min_temperature,
             "max_temp": device.max_temperature,
             }, default=str)
        self.logger.debug(f"MQTTRemoteClient.send_device_data({data_json})")
        self.__publish(data_json, topic, f"send device '{device.name}' data", retain=True, qos=1)
        
    def on_device_state(self, device:Device):
        self.send_device_data(device)

    def on_device_current_temperature(self, device:Device):
        self.send_device_data(device)

    def on_device_min_temperature(self, device:Device):
        self.send_device_data(device)

    def on_device_max_temperature(self, device:Device):
        self.send_device_data(device)

    def on_device_setpoint(self, device:Device):
        self.send_device_data(device)

    def on_server_response(self, context:any, status: str, error: dict = None):
        topic = self.send_command_response_topic
        ctxdata:dict = context
        data ={'cmd':ctxdata['command'], 'status': status}
        if 'cid' in ctxdata:
            data['cid'] = ctxdata['cid']
        if error:
            data['error'] = error
        data_json = json.dumps(data, default=str)
        self.__publish(data_json, topic, "send server response", retain=False, qos=1)


    ### PRIVATE METHODS ###
    
    def __str2mqtt(string: str):
        return string.replace('+', '_').replace('#', '_').replace('$', '_')

    def __publish_devices(self):
        data_json = '['
        i = 0
        for device in self.devices.values():
            entity:str = device.entity
            mqttid:str = MQTTRemoteClient.__str2mqtt(device.name)
            if i > 0:
                data_json = data_json + ','
            i += 1
            data_json = data_json + '{"name": "' + device.name + \
                '", "mqttid": "' + mqttid + '", "srventity":"' + entity + '"}'
        data_json = data_json + ']'
        self.__publish(data_json, self.send_devices_topic, 'send devices data', retain=True)
        self.logger.debug(f"MQTTRemoteClient.__publish_devices( {data_json} )")

    def __publish_discovered_devices(self):
        self.logger.debug("MQTTRemoteClient.__publish_discovered_devices()")
        data_json = '['
        i = 0
        for device in self.discovered_devices.values():
            entity:str = device.entity
            if i > 0:
                data_json = data_json + ','
            i += 1
            data_json = data_json + '{"name": "' + device.name + \
                '", "srventity":"' + entity + '"}'
        data_json = data_json + ']'
        self.__publish(data_json, self.send_entities_topic, 'send entities', retain=True)
        self.logger.debug(data_json)

    def __on_devices(self, devices: dict[str, Device], force_send:bool):
        # Remove topic of devices that do not exist anymore
        for deventity in self.devices:
            if deventity not in devices or self.devices[deventity].name != devices[deventity].name:
                mqttid:str = MQTTRemoteClient.__str2mqtt(self.devices[deventity].name)
                self.__remove_device_topic(mqttid)
        # must publish data for new devices (current temp & setpoint)
        publish_list:list = []
        for entity in devices:
            if force_send or entity not in self.devices or self.devices[entity].name != devices[entity].name:
                publish_list.append(entity)
        # publish devices list
        self.devices = copy.deepcopy(devices)
        self.__publish_devices()
        # and data for new ones
        self.logger.info(f"Publishing changed devices to remote clients : [{', '.join([f"{self.devices[entity].name}" for entity in publish_list])}]" )
        for entity in publish_list:
            self.send_device_data(self.devices[entity])

    def __send_is_alive(self):
        topic = self.send_is_alive_topic
        if self.is_alive:
            data_json = json.dumps(
            {"date": datetime.datetime.now().isoformat(),
             "ver": self.server_version,
             }, default=str)
        else:
            data_json = ''
        self.client.publish(data_json, topic, retain=True, qos=1)

    def __remove_device_topic(self, mqttid:str):
        if self.__publish('', self.__get_device_states_topic(mqttid), f"remove topic '{mqttid}'", retain=True, qos=1):
            self.logger.info("Removed old device topic : "+mqttid)

    def __get_device_states_topic(self, mqttid:str) -> str:
        return self.send_device_states_base_topic + '/' + mqttid

    def __publish(self, data_json, topic, op_desc, retain=False, qos=1) -> bool:
        if self.client.is_connected():
            if self.client.publish(data_json, topic, retain=retain, qos=qos):
                return True
            else:
                self.logger.warning(f"could not {op_desc}")
        else:
            self.logger.warning(f"could not {op_desc} : NOT CONNECTED")
        return False
            
    # Thread that sends is alive ping
    def __is_alive_thread(self):
        self.logger.info('mqtt "server is alive" thread started')
        while self.is_alive_thread.wait(self.is_alive_period):
            self.__send_is_alive()
        self.logger.info('mqtt "server is alive" thread has stopped')

    # Check that all keys in 'entries' are present in 'data'
    # return None if no error
    def __check_dico(self, topic, data:dict, entries:list) -> CfgError:
        if err := self.__check_type(topic, data, dict):
            return err
        missing_list = []
        for entry in entries:
            if not entry in data:
                missing_list.append(entry)
        if len(missing_list)>0:
            return CfgError(ECfgError.MISSING_NODES, topic, None, {'missing_children':missing_list}, self.logger)
        return None
    
    # Check that type of 'data' is 'type'
    # return None if no error
    def __check_type(self, topic, data:object, type:type) -> CfgError:
        if not isinstance(data, type):
            return CfgError(ECfgError.BAD_VALUE, topic, None, {'value':str(data)}, self.logger)
        return None