__author__      = "Jérôme Cuq"

"""This file implements a simple mqqt client using eclipse paho mqtt library
    see :
    - example : https://cedalo.com/blog/configuring-paho-mqtt-python-client-with-examples/
    - topics : http://www.steves-internet-guide.com/understanding-mqtt-topics/
    - QoS : https://www.hivemq.com/blog/mqtt-essentials-part-6-mqtt-quality-of-service-levels/
         https://cedalo.com/blog/understanding-mqtt-qos/
"""

import logging
import random

import paho.mqtt.client as mqtt
from paho.mqtt.properties import Properties
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.enums import CallbackAPIVersion, MQTTErrorCode

from thread_base import ThreadBase

class MQTTClient:
    # If userdata is not provided (None), it will be set to current instance of MQTTClient on any callback calling
    def __init__(self, clientid:str, broker:str, port:int, user:str, pwd:str, transport:str = "websockets", userdata:any = None, clean_session:bool=True, ssl:bool = True, mqtt_version:str = '3'):
        self.logger: logging.Logger = logging.getLogger('hcs.mqtt')
        self.clientid:str = clientid
        self.user:str = user
        self.pwd:str = pwd
        self.transport:str = transport
        self.broker:str = broker
        self.port:int = port
        self.paho_client:mqtt.Client = None
        self.ssl:bool = ssl
        self.userdata:any = self
        if userdata:
            self.userdata = userdata    
        self.protocol:mqtt.MQTTProtocolVersion = mqtt.MQTTv311
        self.version:str = '3'        
        if mqtt_version == '5':
            self.protocol = mqtt.MQTTv5
            self.version = '5'
            clean_session = None           
        if self.protocol:
            self.paho_client = mqtt.Client(
                client_id=f"{self.clientid}#{random.Random().randrange(10000,99999)}",
                transport=self.transport,
                protocol=self.protocol,
                clean_session=clean_session,
                userdata=self.userdata,
                callback_api_version=CallbackAPIVersion.VERSION2,
                reconnect_on_failure=True)
        self.connect_thread: ThreadBase = ThreadBase()

    def delete(self):
        self.disconnect()

    # Callbacks must have following prototype :  
    # on_connect(paho_client, userdata, connect_flags, reasoncode, properties)
    # on_disconnect(paho_client, userdata, disconnect_flags, reason_code, properties)
    # on_subscribe(self, paho_client, userdata, mid, reason_code_list, properties)
    # on_message(paho_client, userdata, message)
    # on_publish(paho_client, userdata, mid, reason_code, properties)
    # on_connect_fail(client, userdata)
    def set_callbacks(self,
            on_connect:callable=None,
            on_disconnect:callable=None,
            on_subscribe:callable=None,
            on_message:callable=None,
            on_publish:callable=None,
            on_connect_fail:callable=None):
        self.paho_client.on_connect = on_connect
        self.paho_client.on_disconnect = on_disconnect
        self.paho_client.on_subscribe = on_subscribe
        self.paho_client.on_message = on_message
        self.paho_client.on_publish = on_publish
        self.paho_client.on_connect_fail = on_connect_fail

    def connect(self):
        self.connect_thread.start(self.__connect_thread)

    def disconnect(self):
        self.connect_thread.stop()
        self.paho_client.loop_stop()
        self.paho_client.disconnect()

    def is_connected(self):
        return self.paho_client.is_connected()

    def subscribe(self, topic, qos=1):
        self.paho_client.subscribe(topic, qos)

    def unsubscribe(self, topic, qos=1):
        self.paho_client.unsubscribe(topic)

    def publish(self, data, topic:str, retain:bool=False, qos=1) -> bool:
        properties:Properties=Properties(PacketTypes.PUBLISH)
        properties.MessageExpiryInterval=30 # in seconds
        sendData = data
        if isinstance(data,str):
            sendData = bytearray(data, encoding="utf-8")
        mi: mqtt.MQTTMessageInfo = self.paho_client.publish(topic, sendData, retain=retain, qos=qos, properties=properties)
        return mi.rc == mqtt.MQTT_ERR_SUCCESS

    def __connect_thread(self):
        self.logger.debug(f"MQTTClient.__connect_thread()")
        self.paho_client.username_pw_set(self.user, self.pwd)
        # code for tls secured connection
        if self.ssl:
            self.paho_client.tls_set(certfile=None, keyfile=None)

        isAlive:bool = True
        while isAlive:
            if not self.is_connected():
                try:
                    err:MQTTErrorCode = MQTTErrorCode.MQTT_ERR_SUCCESS
                    if self.version == '5':
                        properties:Properties=Properties(PacketTypes.CONNECT)
                        properties.SessionExpiryInterval=30*60 # in seconds
                        err = self.paho_client.connect(self.broker,
                                    port=self.port,
                                    clean_start=mqtt.MQTT_CLEAN_START_FIRST_ONLY,
                                    properties=properties,
                                    keepalive=60)
                    if self.version == '3':
                        err = self.paho_client.connect(self.broker,port=self.port,keepalive=60)

                    if err==MQTTErrorCode.MQTT_ERR_SUCCESS:
                        err = self.paho_client.loop_start()
                    if err!=MQTTErrorCode.MQTT_ERR_SUCCESS:
                        self.logger.debug(f"MQTTClient.__connect_thread - connect error ('{err}'), retrying ...")
                    else:
                        self.logger.debug("MQTTClient.__connect_thread - SUCCESS")
                        return
                
                except TimeoutError:
                    # Need to try again
                    pass
                except Exception as exc:
                    pass
            isAlive = self.connect_thread.wait(5)