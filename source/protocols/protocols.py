import logging

from protocols.ha_protocol_handler import HAProtocolHandler
from .mqtt_protocol_handler import MQTTProtocolHandler
from .protocol_handler_base import ProtocolHandlerBase
from .protocol_handler_callbacks import ProtocolHandlerCallbacks
from .mqttclient import MQTTClient

# This class manages all the protocol clients declared in the configuration file.
# It instanciate one protocol handler for each protocol type.
# Each protocol handler instanciate one connexion client per name declared in confguration file.
class Protocols:
    def __init__(self, config_protocols, callbacks: ProtocolHandlerCallbacks):
        self.config_protocols: dict = config_protocols
        self.logger: logging.Logger = logging.getLogger('hcs.protocols')
        self.protocol_handlers: dict[str, ProtocolHandlerBase] = {}
        # Only MQTT protocol is known so far
        MQTT = MQTTProtocolHandler.get_protocol_type()
        if MQTT in config_protocols:
            self.protocol_handlers[MQTT] = MQTTProtocolHandler(config_protocols[MQTT], callbacks)
        HA = HAProtocolHandler.get_protocol_type()
        if HA in config_protocols:
            self.protocol_handlers[HA] = HAProtocolHandler(config_protocols[HA], callbacks)

    def stop(self):
        for protocol in self.protocol_handlers:
            try:
                self.protocol_handlers[protocol].stop()
            except Exception as exc:
                self.logger.error(f"exception occured when stoppping {protocol} protocol handler: {exc}")

    def getProtocolTypes(self) -> list[str]:
        return self.protocol_handlers.keys()

    # Find, in all protocol handlers, the instance of the connexion client from given name
    def get_protocol_client_by_name(self, protocol_client_name: str) -> object:
        for handler in self.protocol_handlers.values():
            client = handler.get_protocol_client_by_name(protocol_client_name)
            if client:
                return client
        return None

    def get_protocol_type_from_name(self, protocol_client_name: str) -> str:
        for prot_type in self.protocol_handlers:
            client = self.protocol_handlers[prot_type].get_protocol_client_by_name(protocol_client_name)
            if client:
                return prot_type
        return None

    def get_protocol_names_from_type(self, protocol_type: str) -> list[str]:
            result:list[str] = []
            if protocol_type in self.config_protocols:
                result = [item['name'] for item in self.config_protocols[protocol_type]]
            return result

    def connect(self) -> bool:
        res = True
        for protocol_type in self.protocol_handlers:
            try:
                self.protocol_handlers[protocol_type].connect()
            except Exception as exc:
                self.logger.error(f"exception occured when connecting to {protocol_type} servers : {exc}")
                res = False
        return res


    def disconnect(self):
        for handler in self.protocol_handlers.values():
            handler.disconnect()

    def is_connected(self, protocol_type, protocol_client_name)->bool:
        if protocol_type in self.protocol_handlers:
            client = self.protocol_handlers[protocol_type].get_protocol_client_by_name(protocol_client_name)
            if client:
                return client.is_connected()
        return False

    def are_all_connected(self)->bool:
        for handler in self.protocol_handlers.values():
            if not handler.is_connected():
                return False
        return True

    # protocol_params content depends on the protocol handler implementation
    def send_message(self, protocol_type: str, protocol_client_name: str, protocol_msg_params:dict):
        handler: ProtocolHandlerBase = self.protocol_handlers.get(protocol_type, None)
        if handler:
            handler.send_message(protocol_client_name, protocol_msg_params)