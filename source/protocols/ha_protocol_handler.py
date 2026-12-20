__author__      = "Jérôme Cuq"

import logging
import random

from .protocol_handler_base import *

class HAClient:
    def is_connected(self)->bool:
        return True

class HAProtocolClient(ProtocolClientBase):
    def __init__(self, client: HAClient, client_config:dict):
        self.client:HAClient = client
        self.config:dict = client_config

    def is_connected(self)->bool:
            return self.client.is_connected()

class HAProtocolHandler(ProtocolHandlerBase):
    # Implementation of ProtocolHandlerBase class

    def __init__(self, clients_config: list, callbacks: ProtocolHandlerCallbacks):
        self.logger: logging.Logger = logging.getLogger('hcs.ha')
        self.callbacks: ProtocolHandlerCallbacks = callbacks
        self.connected: bool = False
        self.clients:dict[str, ProtocolClientBase] = {}
        for client_config in clients_config:
            name = client_config['name']
            self.clients[name] = HAProtocolClient(HAClient(), client_config)

    def stop(self):
        for clientname in self.clients:
            # nothing to do !
            self.logger.info("Interface '"+clientname+"' : destroyed")
        self.clients.clear()

    def get_protocol_type() -> str:
        return 'home_assistant'

    def get_protocol_client_by_name(self, protocol_client_name: str) -> object:
        client = self.clients.get(protocol_client_name,None)
        if client:
            return client.client
        return None

    def connect(self):
        pass

    def is_connected(self)->bool:
        if len(self.clients)==0:
            return False
        for client in self.clients.values():
            if not client.is_connected():
                return False
        return True
        
    def disconnect(self):
        pass

    # protocol_params may be either:
    #    { 'type': 'publish', 'topic': str_value, 'payload': str_value, 'qos': int, 'retain': bool }
    # or { 'type': 'subscribe', 'topic': str_value, 'qos': int }
    # or { 'type': 'unsubscribe', 'topic': str_value }
    # Note: 'retain' and 'qos' are optional
    def send_message(self, protocol_client_name: str, protocol_params:dict):
        pass
    # END OF ProtocolHandlerBase implementation
