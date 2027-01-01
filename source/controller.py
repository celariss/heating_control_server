__author__      = "Jérôme Cuq"

VERSION = '1.5.1'

## Standalone boilerplate before relative imports 
# For relative imports to work in Python 3.6
import os
from pathlib import Path
import threading
import sys,time,copy
from command_repeater import CommandRepeater, PendingCommand
from errors import *
from logging_wrapper import LoggingWrapper
from thread_base import ThreadBase

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))

from configuration import Configuration
from protocols.protocols import Protocols
from protocols.protocol_handler_base import ProtocolHandlerBase
from protocols.protocol_handler_callbacks import ProtocolHandlerCallbacks
from protocols.mqttclient import MQTTClient
from device_interfaces.device_interfaces import DeviceInterfaces
from device_interfaces.device_interface_callbacks import DeviceInterfaceCallbacks
from scheduler import Scheduler, SchedulerCallbacks
from device import *
from remote.remote_control import RemoteControl
from remote.remote_control_callbacks import RemoteControlCallbacks

import logging

import common

class Controller(
        SchedulerCallbacks,
        ProtocolHandlerCallbacks,
        DeviceInterfaceCallbacks,
        RemoteControlCallbacks):
    
    def __init__(self, config_path:str = '.', config_files_prefix:str = ''):
        self.config_path:str = config_path
        self.config_files_prefix:str = config_files_prefix
        self.logger:logging.Logger = None
        self.remote_control: RemoteControl = None
        self.scheduler: Scheduler = None
        self.configuration: Configuration = None
        self.repeater: CommandRepeater = None
        self.protocols: Protocols = None
        # list of devices declared in configuration file
        # dictionary key is entity name
        self.devices: dict[str,Device] = {}
        # list of devices published by automation server
        # It contains self.devices and other devices not currently in configuration file
        # dictionary key is entity name
        self.discovered_devices: dict[str,Device] = {}
        self.device_interfaces: DeviceInterfaces = None
        self.lost_devices_detector_thread:ThreadBase = ThreadBase()
        self.lost_devices_detector_period_sec:int = 60
        self.logging_wrapper:LoggingWrapper = LoggingWrapper()
        self.devices_lock: threading.RLock = threading.RLock()

    def start(self, parameters:dict = {}) -> bool:
        """
            arguments may contain :
            - For HADeviceInterface :
                - "hass_instance" : (type HomeAssistant)
                - "config_entry" : (type ConfigEntry)
            :raises CfgError: in case of any error in parameters from configuration file
        """

        if self.configuration is not None:
            return True
        
        self.parameters:dict = parameters
        self.logger = logging.getLogger("hcs.controller")
        config_file_path = os.path.join(
            self.config_path,
            self.config_files_prefix + "logging.yaml",
        )
        self.logging_wrapper.init(config_file_path)
        self.logger.info('Smart Heater server V'+VERSION)
        self.configuration = Configuration(self.config_path, self.config_files_prefix)
        Device.lost_device_delay = self.configuration.get_device_lost_delay()
        self.repeater = CommandRepeater(self.configuration.get_repeater_delay())
        config_protocols = self.configuration.get_protocols()
        self.protocols = Protocols(config_protocols, self)

        # Instanciation of devices
        config_devices = self.configuration.get_devices()
        self.devices = {}
        # Create devices from config_devices and device_interface
        for devname in config_devices:
            devparams = config_devices[devname]
            prot = devparams['protocol']
            client_name = prot['name']
            protparams = prot['params']
            protocol_type = self.protocols.get_protocol_type_from_name(client_name)
            if protocol_type:
                self.devices[devparams['entity']] = Device(devname, devparams['entity'], protocol_type, client_name, protparams)
            else:
                self.logger.error("ERROR: can not configure device '"+devname+"': protocol client '"+client_name+"' is not defined")

        self.device_interfaces = DeviceInterfaces(self.devices, self.configuration.get_auto_discovery(), self)

        config_remote = self.configuration.get_remote_control()
        self.remote_control = RemoteControl(config_remote, self.devices, self.discovered_devices, VERSION, self)
        self.remote_control.start()

        if not self.device_interfaces.start():
            self.stop()
            return False

        config_scheduler = self.configuration.get_scheduler()
        self.scheduler = Scheduler(config_scheduler,
                                self, self.devices,
                                self.configuration.get_scheduler_init_delai(),
                                self.configuration.get_scheduler_manual_mode_reset_event())
        
        if not self.protocols.connect():
            self.stop()
            return False

        self.lost_devices_detector_thread.start(self.__lost_devices_detector_thread)

        return True


    def stop(self):
        if not self.configuration:
            return

        self.logger.info('Stopping everything...')
        self.device_interfaces.on_server_alive(False)
        self.device_interfaces.stop()
        self.lost_devices_detector_thread.stop()
        self.remote_control.stop()
        if self.repeater:
            self.repeater.stop()
            self.repeater = None
        if self.scheduler:
            self.scheduler.stop()
            self.scheduler = None
        self.protocols.stop()
        self.protocols = None

        self.remote_control = None
        self.configuration = None
        self.devices = {}
        self.device_interfaces = None
        self.logger.info('Server stopped')
        self.logging_wrapper.close()


    def __set_device_parameter(self, device_entity:str, param_name:str, param_value, force_update: bool) -> CfgError:
        self.logger.debug("__set_device_parameter()")
        device:Device = None
        with self.devices_lock:
            if device_entity in self.devices:
                device = self.devices[device_entity]
        if device:
            self.logger.debug(f"__set_device_parameter() : device <{device.name}, param <{param_name}>, value <{param_value}>")
            cmd:PendingCommand = self.repeater.getCommand(device_entity, param_name)
            if param_name == 'setpoint':
                if cmd and device.setpoint==param_value and not force_update:
                    self.repeater.removeCommand(device_entity, param_name)
                    self.logger.debug("__set_device_parameter() : setpoint is already good => removing existing repeat command")
                else:
                    curSetpoint:float = device.setpoint
                    if cmd and not force_update: curSetpoint = cmd.args[2]
                    if force_update or (curSetpoint != param_value):
                        self.logger.debug("__set_device_parameter() : creating/updating repeat command")
                        maxrepeat:int = 20
                        if force_update: maxrepeat = 2
                        self.repeater.setCommand(device_entity, device.name, param_name, maxrepeat, self.device_interfaces.set_device_parameter, device, param_name, param_value)
                        self.device_interfaces.set_device_parameter(device, param_name, param_value)
                    else:
                        self.logger.debug("__set_device_parameter() : setpoint is already good !")
            else:
                return CfgError(ECfgError.BAD_VALUE, "/devices['"+device_entity+"']/params", None, {'value':param_name}, self.logger)
        else:
            return CfgError(ECfgError.BAD_REFERENCE, '/devices', None, {'reference':device_entity}, self.logger)
        return None


    def __lost_devices_detector_thread(self):
        self.logger.info(f'lost_devices_detector_thread : thread started - delai between each loop = {self.lost_devices_detector_period_sec} sec')
        isAlive:bool = True
        while isAlive:
            self.logger.debug('lost_devices_detector_thread : looking for lost devices')
            try:
                devices_to_notify:list = []
                with self.devices_lock:
                    for entity in self.discovered_devices:
                        device:Device = self.discovered_devices[entity]
                        previous = device.available
                        device.update_available()
                        if previous and not device.available:
                            if entity in self.devices:
                                device = self.devices[entity]
                                previous = device.available
                                device.update_available()
                                if previous!=device.available:
                                    devices_to_notify.append(device)
                            else:
                                self.logger.info("Device['"+device.name+"'] is not available")
                for device in devices_to_notify:
                    self.__on_device_availability_changed(device)
                    self.logger.debug("lost_devices_detector_thread : Device['"+device.name+"'] is lost !")
                isAlive = self.lost_devices_detector_thread.wait(self.lost_devices_detector_period_sec)
            except Exception as e:
                self.logger.error('lost_devices_detector_thread - exception : '+str(e))
                isAlive = False

        self.logger.info('Lost devices detector thread has stopped')


    ################################################################################
    # Implementation of SchedulerCallbacks class
    ################################################################################
    def apply_devices_setpoints(self, setpoints: dict[str,tuple[float,bool]]):
        """
        setpoints :
            - Each key is a device entity, each value a couple (setpoint, isManual) for value
            - a (None, False) value means that the device has no scheduled setpoint
            - a (None, True) means that the device is in manual mode (out of schedule)
            - ALL known devices must have a defined or None setpoint
        """
        self.logger.info("Applying new setpoints : "+self.__format_setpoints(setpoints))
        first = True
        devices:dict = {}
        with self.devices_lock:
            devices = self.devices.copy()
        for device_entity in setpoints:
            if device_entity in devices:
                if not setpoints[device_entity][0]:
                    if not setpoints[device_entity][1]:
                        with self.devices_lock:
                            if device_entity in self.devices:
                                self.devices[device_entity].scheduled_setpoint = None
                else:    
                    new_setpoint = common.toFloat(setpoints[device_entity][0], self.logger, "Invalid parameter in apply_devices_setpoints() : ")
                    if new_setpoint:
                        if first==False: time.sleep(0.5)
                        first = False
                        with self.devices_lock:
                            if device_entity in self.devices:
                                self.devices[device_entity].scheduled_setpoint = new_setpoint
                        self.__set_device_parameter(device_entity, "setpoint", new_setpoint, False)
            else:
                self.logger.error("Can not change setpoint for unknown device entity '"+device_entity+"'")
    ################################################################################
    # END OF SchedulerCallbacks implementation
    ################################################################################
    
    ################################################################################
    # Implementation of ProtocolHandlerCallbacks class
    ################################################################################
    def on_protocol_message(self, protocol_type: str, client_name: str, message):
        # We start the scheduler on first received message from any protocol client
        self.scheduler.start()
        self.device_interfaces.on_client_message(protocol_type, client_name, message)
        self.remote_control.on_client_message(client_name, message)

    def on_protocol_connect(self, protocol_type: str, client_name: str):
        self.remote_control.on_client_connect(client_name)
        self.device_interfaces.on_client_connect(protocol_type, client_name)

        # We need to notify the scheduler about new accessible devices
        new_visible_devices = []
        for device in self.devices.values():
            if device.protocol_type == protocol_type and \
                device.protocol_client_name == client_name:
                new_visible_devices.append(device.entity)
        if len(new_visible_devices)>0:
            self.scheduler.on_devices_connect(new_visible_devices)

    def on_protocol_disconnect(self, protocol_type: str, client_name: str):
        self.device_interfaces.on_client_disconnect(protocol_type, client_name)
        self.remote_control.on_client_disconnect(client_name)
    
    def on_server_alive_for_client(self, protocol_type: str, client_name: str, is_alive:bool):
        self.logger.info("Client['"+client_name+"']: server availability has changed to '"+str(is_alive)+"'")
        self.device_interfaces.on_server_alive_for_client(protocol_type, client_name, is_alive)
        self.remote_control.on_server_alive_for_client(client_name, is_alive)
    ################################################################################
    # END OF ProtocolHandlerCallbacks implementation
    ################################################################################

    ################################################################################
    # Implementation of DeviceInterfaceCallbacks class
    ################################################################################
    def on_device_reachable(self, device:Device, reachable:bool):
        self.logger.debug("Device['"+device.name+"']: received reachable value '"+str(reachable)+"'")
        device_:Device = None
        with self.devices_lock:
            if device.entity in self.devices: device_ = self.devices[device.entity]

        if device_ and device_.reachable != reachable:
            previous_available = device_.available
            self.logger.info("Device['"+device_.name+"']: reachability has changed to '"+str(reachable)+"'")
            device_.reachable = reachable
            device_.update_available()
            if previous_available != device_.available:
                self.__on_device_availability_changed(device_)

        if device.entity in self.discovered_devices:
            device_ = self.discovered_devices[device.entity]
            device_.reachable = reachable
            device_.update_available()

    def on_device_last_updated(self, device:Device, value:datetime):
        self.logger.debug("Device['"+device.name+"']: received last_updated value '"+str(value)+"'")
        device_:Device = None
        with self.devices_lock:
            if device.entity in self.devices: device_ = self.devices[device.entity]

        if device_ and device_.last_updated != value:
            previous_available = device_.available
            device_.last_updated = value
            device_.update_available()
            if previous_available != device_.available:
                self.__on_device_availability_changed(device_)

        if device.entity in self.discovered_devices:
            device_ = self.discovered_devices[device.entity]
            device_.last_updated = value
            device_.update_available()

    def on_device_current_temperature(self, device:Device, value:float):
        self.logger.debug("Device['"+device.name+"']: received current_temperature '"+str(value)+"'")
        device_:Device = None
        with self.devices_lock:
            if device.entity in self.devices: device_ = self.devices[device.entity]
        if device_ and device_.current_temperature != value:
            device_.current_temperature = value
            self.remote_control.on_device_current_temperature(device_)

        if device.entity in self.discovered_devices:
            self.discovered_devices[device.entity].current_temperature = value

    def on_device_min_temperature(self, device:Device, value:float):
        self.logger.debug("Device['"+device.name+"']: received min_temperature '"+str(value)+"'")
        device_:Device = None
        with self.devices_lock:
            if device.entity in self.devices: device_ = self.devices[device.entity]
        if device_ and device_.min_temperature != value:
            device_.min_temperature = value
            self.remote_control.on_device_min_temperature(device_)

        if device.entity in self.discovered_devices:
            self.discovered_devices[device.entity].min_temperature = value

    def on_device_max_temperature(self, device:Device, value:float):
        self.logger.debug("Device['"+device.name+"']: received max_temperature '"+str(value)+"'")
        device_:Device = None
        with self.devices_lock:
            if device.entity in self.devices: device_ = self.devices[device.entity]
        if device_ and device_.max_temperature != value:
            device_.max_temperature = value
            self.remote_control.on_device_max_temperature(device_)

        if device.entity in self.discovered_devices:
            self.discovered_devices[device.entity].max_temperature = value

    def on_device_setpoint(self, device:Device, value:float):
        self.logger.debug("Device['"+device.name+"']: received setpoint '"+str(value)+"'")
        device_:Device = None
        with self.devices_lock:
            if device.entity in self.devices: device_ = self.devices[device.entity]
        if device_:
            self.repeater.removeCommand(device.entity, 'setpoint')
            if device_.setpoint != value:
                device_.setpoint = value
                self.logger.info("Device['"+device_.name+"']: setpoint has changed to "+str(value)+"°")
                self.scheduler.on_device_setpoint(device_)
            self.remote_control.on_device_setpoint(device_)

        if device.entity in self.discovered_devices:
            self.discovered_devices[device.entity].setpoint = value

    def on_discovered_device(self, device:Device):
        self.logger.debug("on_discovered_device('"+device.name+"')")
        availability_changed = False
        with self.devices_lock:
            if not device.entity in self.discovered_devices:
                self.discovered_devices[device.entity] = device
                self.discovered_devices[device.entity].update_available()
                if device.entity in self.devices:
                    device_ = self.devices[device.entity]
                    self.logger.info(f"Discovered device {device_} in server '{device_.protocol_type}:{device_.protocol_client_name}'")
                    device_.current_temperature = device.current_temperature
                    device_.min_temperature = device.min_temperature
                    device_.max_temperature = device.max_temperature
                    device_.setpoint = device.setpoint
                    device_.reachable = device.reachable
                    device_.last_updated = device.last_updated
                    previous = device_.available
                    device_.update_available()
                    availability_changed = previous!=device_.available
                else:
                    self.logger.info(f"Discovered device {device} in server '{device.protocol_type}:{device.protocol_client_name}'")
        if availability_changed:
            self.__on_device_availability_changed(device_)
        # We need to notify devices consumers
        self.device_interfaces.on_discovered_devices(self.discovered_devices)
        self.remote_control.on_discovered_devices(self.discovered_devices)

    def on_removed_device_from_protocol_client(self, device:Device):
        self.logger.debug(f"on_removed_device_from_protocol_client('{device}')")
        availability_changed = False
        with self.devices_lock:
            if device.entity in self.discovered_devices:
                del self.discovered_devices[device.entity]
                # We need to notify devices consumers
                self.device_interfaces.on_discovered_devices(self.discovered_devices)
                self.remote_control.on_discovered_devices(self.discovered_devices)
                if device.entity in self.devices:
                    device_ = self.devices[device.entity]
                    self.logger.info("Device['"+device_.name+"'] removed from domotic server !")
                    device_.reachable = False
                    previous = device_.available
                    device_.update_available()
                    availability_changed = previous!=device_.available
                else:
                    self.logger.info("Device['"+device.name+"'] removed from domotic server")
        
        if availability_changed:
            self.__on_device_availability_changed(device_)

    # protocol_msg_params content depends on the protocol handler implementation
    def send_message_to_device(self, device:Device, protocol_msg_params:dict):
        self.logger.debug("Sending msg to '"+device.name+"': "+str(protocol_msg_params))
        self.protocols.send_message(device.protocol_type, device.protocol_client_name, protocol_msg_params)

    def send_message_to_client(self, protocol_type:str, client_name:str, protocol_msg_params:dict):
        self.logger.debug("Sending msg to '"+client_name+"': "+str(protocol_msg_params))
        self.protocols.send_message(protocol_type, client_name, protocol_msg_params)

    def get_protocol_names_from_type(self, protocol_type: str) -> list[str]:
        return self.protocols.get_protocol_names_from_type(protocol_type)

    def get_start_parameters(self) -> dict:
        return self.parameters
    ################################################################################
    # END OF DeviceInterfaceCallbacks implementation
    ################################################################################

    ################################################################################
    # Implementation of RemoteControlCallbacks class
    ################################################################################
    def get_protocol_type_from_name(self, client_name: str) -> str:
        return self.protocols.get_protocol_type_from_name(client_name)

    def get_client_by_name(self,client_name:str)-> object:
        return self.protocols.get_protocol_client_by_name(client_name)

    def get_scheduler_config(self) -> dict:
        return self.configuration.get_scheduler()

    def set_devices_order(self, remote_name:str, device_names:list, context:any):
        self.logger.info("[from '"+remote_name+"'] Received a new devices order : "+str(device_names))
        err:CfgError = self.configuration.set_devices_order(device_names)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            devices = {}
            with self.devices_lock:
                for devname in device_names:
                    device:Device = self.__find_device_by_name(devname)
                    if device:
                        devices[device.entity] = self.devices[device.entity]
                self.devices = devices
            # We need to notify devices consumers
            self.device_interfaces.on_devices(self.devices)
            self.remote_control.on_devices(self.devices)
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change devices order")

    def set_device_name(self, remote_name:str, old_name:str, new_name:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received name change for a device : '"+old_name+"' -> '"+new_name+"'")
        new_name = common.clean_name_string(new_name)
        err:CfgError = self.configuration.change_device_name(old_name, new_name)
        if not err:
            # We update the device
            device = self.__find_device_by_name(old_name)
            if device:
                device.name = new_name
            self.remote_control.on_server_response(remote_name, context, 'success')
            # We need to notify devices consumers
            self.repeater.setDeviceNameInCommands(old_name, new_name)
            self.device_interfaces.on_devices(self.devices)
            self.remote_control.on_devices(self.devices)
            self.scheduler.on_devices(self.devices, self.configuration.get_scheduler())
            # something changed in scheduler config data
            self.scheduler.set_scheduler(self.configuration.get_scheduler())
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change device name '{old_name}' to '{new_name}'")

    def add_device(self, remote_name:str, name:str, srventity:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received new device '"+name+"' with entity '"+srventity+"'")
        err:CfgError = None
        name = common.clean_name_string(name)
        if not srventity in self.discovered_devices:
            err = CfgError(ECfgError.BAD_REFERENCE, '/entities', None, {'reference':srventity}, self.logger)
        else:
            # TODO : create device if not in discovered rather than sending error
            # (we must either accept to add device when auto-discovery is disabled, or we must consider auto-discovery as mandatory)
            # => Same problem with method set_device_entity()
            device:Device = copy.deepcopy(self.discovered_devices[srventity])
            device.name = name
            self.logger.debug(f"New device : {device.to_string()}")
            err = self.configuration.add_device(device.name, srventity, device.protocol_client_name, device.protocol_params)
            if not err:
                with self.devices_lock:
                    self.devices[device.entity] = device
                self.remote_control.on_server_response(remote_name, context, 'success')
                # We need to notify devices consumers
                self.device_interfaces.on_devices(self.devices)
                self.remote_control.on_devices(self.devices)
        if err:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not add new device with entity '"+srventity+"': not in discovered devices")

    def set_device_entity(self, remote_name:str, name:str, new_srventity:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received device server entity change request for device '"+name+"' with new entity '"+new_srventity+"'")
        new_device:Device = None
        err:CfgError = None
        name = common.clean_name_string(name)
        device:Device = self.__find_device_by_name(name)
        if not device:
            err = CfgError(ECfgError.BAD_REFERENCE, '/devices', None, {'reference':name}, self.logger)
        elif not new_srventity in self.discovered_devices:
            err = CfgError(ECfgError.BAD_REFERENCE, '/entities', None, {'reference':new_srventity}, self.logger)
        else:
            new_device = self.discovered_devices[new_srventity]
            err = self.configuration.change_device_entity(device.name, new_srventity, new_device.protocol_client_name, new_device.protocol_params)
        
        if not err:
            # Changing entity means changing all device parameters but name
            # => we take device parameters from new_device object
            new_device:Device = copy.deepcopy(new_device)
            new_device.name = name
            with self.devices_lock:
                self.devices = {
                    (new_device.entity if k == device.entity else k): (new_device if k == device.entity else v)
                    for k, v in self.devices.items()
                }
            self.repeater.removeAllCommands(new_device.entity)
            self.remote_control.on_server_response(remote_name, context, 'success')
            # We need to notify devices consumers
            self.device_interfaces.on_devices(self.devices)
            self.remote_control.on_devices(self.devices)
            self.remote_control.send_device_data(new_device)
            self.scheduler.refresh_setpoint(new_device.entity)
            # something changed in scheduler config data
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change device '"+name+"' entity to '"+new_srventity+"'")

    def delete_device(self, remote_name:str, name:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received deletion request for device : '"+name+"'")
        err:CfgError = self.configuration.delete_device(name)
        if not err:
            device:Device = self.__find_device_by_name(name)
            if device:
                self.repeater.removeAllCommands(device.entity)
                with self.devices_lock:
                    self.devices.pop(device.entity)
            self.remote_control.on_server_response(remote_name, context, 'success')
            # We need to notify devices consumers
            self.device_interfaces.on_devices(self.devices)
            self.remote_control.on_devices(self.devices)
            self.scheduler.on_devices(self.devices, self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not delete device {name}")

    def set_schedule(self, remote_name:str, schedule:dict, context:any):
        self.logger.info("[from '"+remote_name+"'] Received schedule '"+Configuration.get(schedule, 'alias','no-name')+"'")
        schedule_alias = Configuration.get(schedule, 'alias', None)
        if schedule_alias:
            if not self.configuration.get_schedule(schedule_alias):
                schedule['alias'] = common.clean_name_string(schedule['alias'])
        err:CfgError = self.configuration.set_schedule(schedule)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            # something changed in scheduler data
            self.scheduler.set_schedule(schedule)
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not set invalid schedule")

    def set_scheduler_settings(self, remote_name:str, settings:dict, context:any):
        self.logger.info("[from '"+remote_name+"'] Received new scheduler settings")
        err:CfgError = None
        if 'manual_mode_reset_event' in settings:
            err = self.configuration.set_scheduler_manual_mode_reset_event(settings['manual_mode_reset_event'])
            if not err:
                self.remote_control.on_server_response(remote_name, context, 'success')
                # something changed in scheduler data
                self.scheduler.set_manual_mode_reset_event(settings['manual_mode_reset_event'])
                self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            err = CfgError(ECfgError.MISSING_NODES, '/scheduler', '', {'missing_children':['manual_mode_reset_event']}, self.logger)
        if err:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not set invalid schedule")


    def set_temperature_sets(self, remote_name:str, temperature_sets:list[dict], schedule_name:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received new temperature sets")
        err:CfgError = self.configuration.set_temperature_sets(temperature_sets, schedule_name)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            # something changed in scheduler data
            self.scheduler.set_scheduler(self.configuration.get_scheduler())
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not set invalid temperature sets")

    def set_temperature_set_name(self, remote_name:str, old_name:str, new_name:str, schedule_name:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received name change for a temperature set (schedule:'"+schedule_name+"')")
        new_name = common.clean_name_string(new_name)
        err:CfgError = self.configuration.change_temperature_set_name(old_name, new_name, schedule_name)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            # something changed in scheduler data
            self.scheduler.set_scheduler(self.configuration.get_scheduler())
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change temperature set name")

    def set_schedule_name(self, remote_name:str, old_name:str, new_name:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received name change for a schedule : '"+old_name+"' -> '"+new_name+"'")
        new_name = common.clean_name_string(new_name)
        err:CfgError = self.configuration.change_schedule_name(old_name, new_name)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            # something changed in scheduler data
            self.scheduler.set_scheduler(self.configuration.get_scheduler())
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change schedule name")

    def set_schedule_properties(self, remote_name:str, name:str, new_name:str, parent:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received properties change for a schedule : '"+name+"' -> '"+new_name+"', '"+parent+"'")
        new_name = common.clean_name_string(new_name)
        err:CfgError = self.configuration.change_schedule_properties(name, new_name, parent)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            # something changed in scheduler data
            self.scheduler.set_scheduler(self.configuration.get_scheduler())
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change schedule properties")

    def delete_schedule(self, remote_name:str, schedule_name:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received a deletion request for schedule : '"+schedule_name+"'")
        err:CfgError = self.configuration.delete_schedule(schedule_name)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            # something changed in scheduler data
            self.scheduler.set_scheduler(self.configuration.get_scheduler())
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not delete non existing schedule !")

    def set_active_schedule(self, remote_name:str, schedule_name:str, context:any):
        self.logger.info("[from '"+remote_name+"'] Received a new active schedule request ('"+schedule_name+"')")
        err:CfgError = self.configuration.set_active_schedule(schedule_name)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            # something changed in scheduler data
            self.scheduler.on_active_schedule_changed(self.configuration.get_scheduler()['active_schedule'])
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change active schedule")

    def set_schedules_order(self, remote_name:str, schedule_names:list, context:any):
        self.logger.info("[from '"+remote_name+"'] Received a new schedules order : "+str(schedule_names))
        err:CfgError = self.configuration.set_schedules_order(schedule_names)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
            self.remote_control.on_scheduler(self.configuration.get_scheduler())
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error("Could not change schedules order")

    # Ask for a device parameter change
    # param_name may be either :
    # - 'setpoint' : param_value must be a float.
    def set_device_parameter(self, remote_name:str, device_name:str, param_name:str, param_value:any, context:any):
        self.logger.info(f"[from '{remote_name}'] Received a new device parameter for '{device_name}': '{param_name}' = '{param_value}'")
        err:CfgError = None
        device_:Device = self.__find_device_by_name(device_name)
        if device_:
            err = self.__set_device_parameter(device_.entity, param_name, param_value, False)
        else:
            err = CfgError(ECfgError.BAD_REFERENCE, '/devices', None, {'reference':device_name}, self.logger)
        if not err:
            self.remote_control.on_server_response(remote_name, context, 'success')
        else:
            self.remote_control.on_server_response(remote_name, context, 'failure', err.to_dict())
            self.logger.error(f"Could not set device parameter for '{device_name}' with param '{param_name}' = '{param_value}'")
    ################################################################################
    # END OF RemoteControlCallbacks implementation
    ################################################################################


    ################################################################################
    # PRIVATE METHODS
    ################################################################################

    # return True if all clients used by devices are connected
    """  def __are_all_devices_connected(self):
        connected = []
        protocol_clients:list = []
        with self.devices_lock:
            protocol_clients = [(device.protocol_client_name, device.protocol_type) for device in self.devices.values()]
        for client_name, prot_type in protocol_clients:
            if not (client_name in connected):
                if not self.protocols.is_connected(prot_type, client_name):
                    return False
                connected.append(client_name)
        return True
    """

    def __find_device_by_name(self, name:str) -> Device|None:
        with self.devices_lock:
            for device in self.devices.values():
                if device.name == name:
                    return device
        return None

    def __on_device_availability_changed(self, device:Device):
        if device.available==False:
            self.logger.info("Device['"+device.name+"'] is not available")
            self.repeater.removeCommand(device.entity, 'setpoint')
        else:
            self.logger.info("Device['"+device.name+"'] is available again")
            if device.hasScheduledSetpoint()==True and device.setpoint!=device.scheduled_setpoint:
                self.logger.info("This device has a scheduled setpoint : "+str(device.scheduled_setpoint))
                # the current known setpoint may be unaccurate for this device was unreachable for a certain period of time
                # => With give a force update=True 
                self.__set_device_parameter(device.entity, "setpoint", device.scheduled_setpoint, True)
        self.remote_control.on_device_state(device)

    def __format_setpoints(self, setpoints: dict[str,tuple[float,bool]]):
        format:str = ''
        with self.devices_lock:
            for entity in setpoints:
                devname = self.devices[entity].name if entity in self.devices else '???'
                format += f"{', ' if format!='' else ''}'{entity}({devname})': ({setpoints[entity][0]}, isManual:{setpoints[entity][1]})"
        return format