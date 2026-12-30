__author__      = "Jérôme Cuq"

import logging
import random

from errors import *
from . import ha_api_wrapper

from .protocol_handler_base import *

class HAClient:
    def is_connected(self)->bool:
        return True

class HAProtocolClient(ProtocolClientBase):
    def __init__(self, name:str, client: HAClient, client_config:dict):
        self.client:HAClient = client
        self.name:str = name
        self.config:dict = client_config

    def is_connected(self)->bool:
        return self.client.is_connected()

class HAProtocolHandler(ProtocolHandlerBase):
    # Implementation of ProtocolHandlerBase class

    def __init__(self, clients_config: list, callbacks: ProtocolHandlerCallbacks):
        self.logger: logging.Logger = logging.getLogger('hcs.ha_api')
        self.callbacks: ProtocolHandlerCallbacks = callbacks
        self.connected: bool = False
        self.client:HAProtocolClient = None
        self.ha_api_wrapper:ha_api_wrapper.HAApiWrapper = None
        if len(clients_config) > 1:
            raise CfgError(ECfgError.UNEXPECTED_ITEM, f"/protocols/{HAProtocolHandler.get_protocol_type()}", None, {'item':str(clients_config[1]['name'])}, self.logger)
        if len(clients_config) == 1:
            name = clients_config[0]['name']
            self.client = HAProtocolClient(name, HAClient(), clients_config[0])
        self.HAAvailable:bool = True

    def stop(self):
        self.disconnect()

    def get_protocol_type() -> str:
        return 'home_assistant'

    def get_protocol_client_by_name(self, protocol_client_name: str) -> object:
        if self.client.name == protocol_client_name:
            return self.client.client
        return None

    def connect(self):
        self.HAAvailable = ha_api_wrapper.HAApiImport.HAFilesAvailable
        log_text = None
        if self.HAAvailable:
            if self.client is None:
                self.HAAvailable = False
                log_text = f"Home Assistant API interface disabled ('{HAProtocolHandler.get_protocol_type()}' protocol not present in configuration)"
            else:
                self.logger.info(f"Home Assistant API interface enabled with protocol client '{self.client.name}'")
                params:dict = self.callbacks.get_start_parameters()
                hass_instance = params.get('hass_instance', None)
                config_entry = params.get('config_entry', None)
                if not self.ha_api_wrapper:
                    self.ha_api_wrapper = ha_api_wrapper.HAApiWrapper(hass_instance, config_entry, self.logger, self.__on_climate_change, start_delai_sec=1)
                self.ha_api_wrapper.start()
                self.logger.info("["+self.client.name+"]: Connected !")
                self.callbacks.on_protocol_connect(HAProtocolHandler.get_protocol_type(), self.client.name)
        else:
            log_text = "Home Assistant API interface disabled (API files are not accessible)"
        if log_text:
            self.logger.info(log_text)

    def is_connected(self)->bool:
        if self.client is None:
            return False
        return self.client.client.is_connected()
        
    def disconnect(self):
        if self.ha_api_wrapper:
            self.ha_api_wrapper.stop()
            self.logger.info("Interface '"+self.client.name+"' : disconnected")
        self.ha_api_wrapper = None
        self.callbacks.on_protocol_disconnect(HAProtocolHandler.get_protocol_type(), self.client.name)

    # protocol_params must be : { 'entity': str_value, 'param_name': str_value, 'param_value': str_value}
    # param_name : must be 'setpoint'
    # param_value : must be a float
    def send_message(self, protocol_client_name: str, protocol_params:dict):
        if protocol_client_name in self.client.name and self.client.is_connected():
            if self.HAAvailable:
                param_name = protocol_params.get('param_name', None)
                param_value = protocol_params.get('param_value', None)
                device_entity = protocol_params.get('entity', None)
                if device_entity is not None:
                    if param_name == 'setpoint' and param_value is not None and isinstance(param_value,float):
                        ha_entity = device_entity.split('.')[1] if '.' in device_entity else device_entity
                        self.ha_api_wrapper.send_setpoint(ha_entity, param_value)
                    else:
                        self.logger.error(f'Can not set {param_name} on device [{device_entity}] : invalid param or value <{param_name}={param_value}>')
                else:
                    self.logger.error(f'Can not set {param_name} : missing device entity')
            else:
                self.logger.warning(f'Can not set {param_name} on device [{device_entity}] : HA API is not available')
    # END OF ProtocolHandlerBase implementation

    # Function called when a change is detected on a climate entity in HA
    # The goal here is to get the new state of the climate entity
    async def __on_climate_change(self, entity:str, old_state, new_state):
        #self.logger.debug(f"Entity change : id={entity}, state={new_state.attributes}")
        if self.client:
            entity = f"{self.client.name}.{entity}"
            message:dict = {'entity':entity, 'old_state':old_state, 'new_state':new_state}
            self.callbacks.on_protocol_message(HAProtocolHandler.get_protocol_type(), self.client.name, message)