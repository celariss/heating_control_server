__author__      = "Jérôme Cuq"

import logging
import random

from paho.mqtt.reasoncodes import ReasonCode
from .protocol_handler_base import *
from .mqttclient import MQTTClient

class MQTTProtocolClient(ProtocolClientBase):
    def __init__(self, client: MQTTClient, client_config:dict):
        self.client:MQTTClient = client
        self.config:dict = client_config

    def is_connected(self)->bool:
            return self.client.is_connected()

class MQTTProtocolHandler(ProtocolHandlerBase):
    # Implementation of ProtocolHandlerBase class

    def __init__(self, clients_config: list, callbacks: ProtocolHandlerCallbacks):
        self.logger: logging.Logger = logging.getLogger('hcs.mqtt')
        self.callbacks: ProtocolHandlerCallbacks = callbacks
        self.connected: bool = False
        self.clients:dict[str, MQTTProtocolClient] = {}
        self.mqtt_transport = 'websockets' # or 'tcp'
        self.broker_status_subscriptions:list = []
        for client_config in clients_config:
            name = client_config['name']
            mqtt_user = client_config['user']
            mqtt_pwd = client_config['pwd']
            mqtt_broker = client_config['broker']
            mqtt_port = client_config['port']
            mqtt_ssl = client_config['ssl']
            mqtt_cleansession = client_config['clean_session']
            mqtt_clientid = f"HCS-{random.randint(10000,99999)}-{name}"
            mqtt_client = MQTTClient(mqtt_clientid, mqtt_broker, mqtt_port, mqtt_user, mqtt_pwd, self.mqtt_transport, userdata=name, clean_session=mqtt_cleansession, ssl=mqtt_ssl)
            mqtt_client.set_callbacks(on_connect=self.__on_connect, on_disconnect=self.__on_disconnect, on_message=self.__on_message)
            self.clients[name] = MQTTProtocolClient(mqtt_client, client_config)

    def stop(self):
        for clientname in self.clients:
            client:MQTTClient = self.clients[clientname].client
            client.delete()
            self.logger.info("Interface '"+clientname+"' : destroyed")
        self.clients.clear()

    def get_protocol_type() -> str:
        return 'mqtt'

    def get_protocol_client_by_name(self, protocol_client_name: str) -> ProtocolClientBase:
        client = self.clients.get(protocol_client_name,None)
        if client:
            return client.client
        return None

    def connect(self):
        self.logger.debug(f"MQTTProtocolHandler.connect()")
        for clientname in self.clients:
            client:MQTTClient = self.clients[clientname].client
            if not client.is_connected():
                self.logger.info("Interface '"+clientname+"' : connecting to mqtt broker:'" + client.broker + ":" + str(client.port) + ", 'user:'" + client.user + "'")
                client.connect()

    def is_connected(self)->bool:
        if len(self.clients)==0:
            return False
        for client in self.clients.values():
            if not client.is_connected():
                return False
        return True
        
    def disconnect(self):
        for clientname in self.clients:
            client = self.clients[clientname].client
            if client.is_connected():
                client.disconnect()
                self.broker_status_subscriptions = []
                self.logger.info("Interface '"+clientname+"' : disconnected")

    # protocol_params may be either:
    #    { 'type': 'publish', 'topic': str_value, 'payload': str_value, 'qos': int, 'retain': bool }
    # or { 'type': 'subscribe', 'topic': str_value, 'qos': int }
    # or { 'type': 'unsubscribe', 'topic': str_value }
    # Note: 'retain' and 'qos' are optional
    def send_message(self, protocol_client_name: str, protocol_params:dict):
        if protocol_client_name in self.clients:
            client:MQTTClient = self.clients[protocol_client_name].client
            if client.is_connected():
                if 'qos' in protocol_params: qos = protocol_params['qos']
                else: qos = 1
                if  protocol_params['type']=='publish':
                    self.logger.debug("Interface '"+protocol_client_name+"' : Publishing '"+str(protocol_params['payload'])+"' to '"+protocol_params['topic']+"'")
                    if 'retain' in protocol_params: retain = protocol_params['retain']
                    else: retain = False
                    client.publish(protocol_params['payload'], protocol_params['topic'], retain, qos=qos)
                elif protocol_params['type']=='subscribe':
                    self.__subscribe(client, protocol_client_name, protocol_params['topic'], qos)
                elif protocol_params['type']=='unsubscribe':
                    self.__unsubscribe(client, protocol_client_name, protocol_params['topic'])
            else:
                self.logger.debug(f"Interface '{protocol_client_name}' NOT CONNECTED : command '{protocol_params['type']}' ignored "
                                  f"(topic:'{protocol_params['topic']}', payload:'{protocol_params['payload'] if 'payload' in protocol_params else 'None'}')")
    
    # END OF ProtocolHandlerBase implementation

    # Private methods
    def __subscribe(self, client:MQTTClient, client_name:str, topic:str, qos:int):
        self.logger.debug("Interface '"+client_name+"' : Subscribing to '"+topic+"'")
        client.subscribe(topic, qos=qos)

    def __unsubscribe(self, client:MQTTClient, client_name:str, topic:str):
        self.logger.debug("Interface '"+client_name+"' : Unsubscribing to '"+topic+"'")
        client.unsubscribe(topic)

    def __on_message(self, client:MQTTClient, protocol_client_name:str, message):
        try:
            message.payload = message.payload.decode("utf-8")
        except UnicodeDecodeError:
            self.logger.error('Received invalid UTF-8 payload')
            pass

        # This message may be a server status change
        for item in self.broker_status_subscriptions:
            if protocol_client_name==item[0] and message.topic==item[1]:
                self.callbacks.on_server_alive_for_client(MQTTProtocolHandler.get_protocol_type(), protocol_client_name, message.payload=='online')
                return
        
        self.callbacks.on_protocol_message(MQTTProtocolHandler.get_protocol_type(), protocol_client_name, message)

    def __on_connect(self, client:MQTTClient, protocol_client_name:str, connect_flags, reasoncode:ReasonCode, properties):
        self.logger.debug(f"MQTTProtocolHandler.__on_connect('{protocol_client_name}': '{reasoncode.getName()}')")
        if reasoncode.getName() != 'Success':
            self.logger.warning("["+protocol_client_name+"]: Not connected ! Return Code :" + str(reasoncode.getName()))
            self.callbacks.on_protocol_disconnect(MQTTProtocolHandler.get_protocol_type(), protocol_client_name)
            self.connected = False
        else:
            self.logger.info("["+protocol_client_name+"]: Connected !")
            self.callbacks.on_protocol_connect(MQTTProtocolHandler.get_protocol_type(), protocol_client_name)
            self.connected = True
            # We need to get HA status to change devices availability to False if HA goes offline
            if protocol_client_name in self.clients:
                protclient = self.clients[protocol_client_name]
                if 'on_ha_status_topic' in protclient.config:
                    topic = protclient.config['on_ha_status_topic']
                    self.__subscribe(protclient.client, protocol_client_name, topic, 1)
                    self.broker_status_subscriptions.append((protocol_client_name,topic))

    def __on_disconnect(self, client:MQTTClient, protocol_client_name:str, disconnect_flags, reason_code:ReasonCode, properties):
        self.logger.debug(f"MQTTProtocolHandler.__on_connect('{protocol_client_name}')")
        self.logger.info("["+protocol_client_name+"]: Disconnected with code: "+str(reason_code.getName()))
        self.connected = False
        self.broker_status_subscriptions = []
        self.callbacks.on_protocol_disconnect(MQTTProtocolHandler.get_protocol_type(), protocol_client_name)
