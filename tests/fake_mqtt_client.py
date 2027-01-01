import json
import paho.mqtt.client as mqtt
from paho.mqtt.reasoncodes import ReasonCode
from paho.mqtt.packettypes import PacketTypes

class save_class:
    pass


class FakeMQTTClient:
    """ This class replaces the functions of the protocols.MQTTClient class
    in order to send and receive fake mqtt command to/from the server
    """

    instance:FakeMQTTClient = None
    instances:dict[str, FakeMQTTClient] = {}
    connect_allowed:bool = True


    # static methods
    def reset_statics():
        FakeMQTTClient.instance = None
        FakeMQTTClient.instances = {}
    
    def replace_methods(target_class:type):
        FakeMQTTClient.change_methods(save_class, target_class)
        FakeMQTTClient.change_methods(target_class, FakeMQTTClient)

    def restore_methods(target_class:type):
        FakeMQTTClient.change_methods(target_class, save_class)
        FakeMQTTClient.reset_statics()

    def change_methods(target_class:type, source_class:type):
        target_class.__init__ = source_class.__init__
        target_class.delete = source_class.delete
        target_class.set_callbacks = source_class.set_callbacks
        target_class.connect = source_class.connect
        target_class.disconnect = source_class.disconnect
        target_class.is_connected = source_class.is_connected
        target_class.subscribe = source_class.subscribe
        target_class.unsubscribe = source_class.unsubscribe
        target_class.publish = source_class.publish

    def get_instance_by_idx(idx:int)->FakeMQTTClient:
        instances = list(FakeMQTTClient.instances.values())
        if len(instances)>idx:
            return instances[idx]
        return None

    def send_remote_client_fake_message(cmdname:str, params:dict, topic:str, cid:str=None, remote_mqtt_instance=None):
        msg = { "command": cmdname, "params": params }
        if cid:
            msg['cid'] = cid
        FakeMQTTClient.send_fake_message_raw(json.dumps(msg, default=str), topic, mqtt_instance=remote_mqtt_instance)

    def send_fake_message_raw(msg:str, topic:str, encode:bool=True, mqtt_instance=None):
        if not mqtt_instance:
            mqtt_instance = FakeMQTTClient.instance
        if mqtt_instance.on_message:
            message:mqtt.MQTTMessage = mqtt.MQTTMessage()
            if encode:
                message.payload = msg.encode("utf-8")
                message.topic = topic.encode("utf-8")
            else:
                message.payload = msg
                message.topic = topic
            mqtt_instance.on_message(mqtt_instance, mqtt_instance.userdata, message)

    # instance members
    def __init__(self, clientid, broker, port, user, pwd, transport = "websockets", userdata = None, clean_session=True, ssl = True):
        self.clientid = clientid
        self.user = user
        self.pwd = pwd
        self.transport = transport
        self.broker = broker
        self.port = port
        self.ssl = ssl
        if userdata:
            self.userdata = userdata
        else:
            self.userdata = self
        self.bconnected = False
        self.published_messages = {}
        self.published_messages_json = {}
        self.deleted = False
        FakeMQTTClient.instances[clientid] = self
        if not FakeMQTTClient.instance:
            FakeMQTTClient.instance = self

    def delete(self):
        self.disconnect()
        self.deleted = True

    def set_callbacks(self, on_connect=None, on_disconnect=None, on_subscribe=None, on_message=None, on_publish=None):
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self.on_subscribe = on_subscribe
        self.on_message = on_message
        self.on_publish = on_publish

    def connect(self):
        self.bconnected = FakeMQTTClient.connect_allowed
        reasoncode:ReasonCode = ReasonCode(PacketTypes.CONNACK)
        if self.bconnected:
            self.on_connect(self, self.userdata, None, reasoncode, None)

    def disconnect(self):
        if self.bconnected:
            self.bconnected = False
            reasoncode:ReasonCode = ReasonCode(PacketTypes.DISCONNECT)
            self.on_disconnect(self, self.userdata, None, reasoncode, None)

    def is_connected(self):
        return self.bconnected

    def subscribe(self, topic, qos=1):
        pass

    def unsubscribe(self, topic, qos=1):
        pass

    def publish(self, data, topic:str, retain:bool=False, qos=1) -> bool:
        if data != '':
            self.published_messages[topic] = data
            try:
                self.published_messages_json[topic] = json.loads(data)
                return True
            except:
                pass
        if topic in self.published_messages_json:
            self.published_messages_json.pop(topic)
        if topic in self.published_messages:
            self.published_messages.pop(topic)
        return True
