__author__      = "Jérôme Cuq"

import sys, os
import argparse
import time
import logging
import json
import random

from pathlib import Path
import sys
DIR = os.path.join(Path(__file__).resolve().parent, 'source')
sys.path.insert(0, str(DIR))

from protocols import mqttclient
from paho.mqtt.reasoncodes import ReasonCode

removeall:bool = False
collect_file:str = None
publish_file:str = None
data_tree:dict = {}
only_topics:bool = False

def add_element_to_tree(tree:dict, path:list, value=None):
    result:dict = {}
    node:dict = data_tree
    last:str = path.pop()
    for element in path:
        if not element in node:
            node[element] = {}
        node = node[element]
    node[last] = value

def print_tree(tree:dict, level:int=0):
    for element in sorted(tree.keys()):
        for i in range(level):
            print('    ',end='')
        print(element, end='')
        if isinstance(tree[element], dict):
            print()
            print_tree(tree[element], level+1)
        elif tree[element]:
            print(" : "+tree[element])
        else:
            print()

def on_message(client, mqtt_client: mqttclient.MQTTClient, message, tmp=None):
    global removeall
    global collect_file
    global only_topics
    payload = message.payload.decode("utf-8")
    if (not removeall) or payload != '':
        logger.info("Received message '" + payload
            + "' on topic '" + message.topic
            + "', QoS " + str(message.qos)
            + ", retain '" + str(message.retain) + "'")
    if removeall and message.retain:
        logger.info("Removing message...")
        mqtt_client.publish("", message.topic, retain=True, qos=1)
    if collect_file:
        path = message.topic.split('/')
        value = ''
        if not only_topics: value = payload
        add_element_to_tree(data_tree, path, value)
        with open(collect_file, 'w', encoding="utf-8") as config_file:
            json.dump(data_tree, config_file, indent = 4, sort_keys=True, ensure_ascii=False)


def on_connect(client:mqttclient.MQTTClient, client_name:str, connect_flags, reasoncode:ReasonCode, properties):
    global publish_data
    global publish_file
    global EXIT
    if reasoncode.getName() != 'Success':
        print("Not connected ! Return Code :" + str(reasoncode.getName()))
    else:
        print("Connected !")
        if subscribe or removeall or collect_file:
            print('Subscribing ...')
            try:
                mqtt_client.subscribe(topic, 1)
            except Exception as e:
                print(f"Error occurred while subscribing: {e}")
                EXIT = True
        if publish_data:
            if publish_data == "''":
                publish_data = ''
            print('Publishing ...')
            print(f"  - topic: '{topic}'")
            print(f"  - data : '{publish_data}'")
            print(f"  - retain : {retain}")
            mqtt_client.publish(publish_data, topic, retain=retain, qos=1)
            EXIT = True
        if collect_file:
            print('Collecting data to file until script is stopped...')
        if publish_file:
            print('Publishing data from file ...')
            with open(publish_file, 'r', encoding="utf-8") as config_file:
                data_tree = json.load(config_file)
                def publish_tree(tree:dict, base_path:str):
                    for element in sorted(tree.keys()):
                        path = (base_path + '/' + element).strip('/')
                        if isinstance(tree[element], dict):
                            publish_tree(tree[element], path)
                        else:
                            logger.info("published message '" + tree[element]
                                    + "' on topic '" + path
                                    + "', QoS 1"
                                    + ", retain '" + str(retain) + "'")
                            mqtt_client.publish(tree[element], path, retain=retain, qos=1)
                publish_tree(data_tree, '')
            EXIT = True



def on_publish(client, mqtt_client: mqttclient.MQTTClient, mid, reason_code, properties):
    global EXIT
    if publish_data and not subscribe:
        EXIT = True

logger = logging.getLogger()
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(sys.stdout)
handler.setLevel(logging.DEBUG)
formatter = logging.Formatter('%(asctime)s - %(message)s')
handler.setFormatter(formatter)
logger.addHandler(handler)

parser = argparse.ArgumentParser()
parser.add_argument("broker", help='MQTT broker address')
parser.add_argument("port", type=int, help='Broker IP port')
parser.add_argument("user", help='Broker user name')
parser.add_argument("pwd", help='Broker password')
parser.add_argument("transport", help='Transport protocol to use : "ws" (=websockets) or "tcp". defaults to "ws"', nargs='?', default='ws')
parser.add_argument("version", help='MQTT version to use : "3" or "5". defaults to "3"', nargs='?', default='3')
parser.add_argument("-s", "--subscribe", help="Subscribe", nargs=1, metavar=('topic'))
parser.add_argument("-r", "--removeall", help="Remove all published data on topic (data with retain flag)", nargs=1, metavar=('topic'))
parser.add_argument("-p", "--publish", help="Publish data", nargs=2, metavar=('topic', 'data'))
parser.add_argument("-f", "--publishfile", metavar='file', help="Publish data from file")
parser.add_argument("-c", "--collect", metavar=('topic','file'), help="Subscribe and save data tree to file", nargs=2)
parser.add_argument("--no_ssl", action='store_true', help="Disable SSL")
parser.add_argument("--retain", action='store_true', help="Set retain flag (on publish and publishfile)")
parser.add_argument("--only_topics", action='store_true', help="Don't store values (when collecting)")
args = parser.parse_args()

mqtt_clientid = "pyclient_" + str(random.randint(10000,99999))
topic = '#'
EXIT = False

mqtt_transport = 'tcp' if args.transport=='tcp' else 'websockets'
mqtt_version = '5' if args.version=='5' else '3'
mqtt_broker = args.broker
mqtt_port = args.port
mqtt_user = args.user
mqtt_pwd = args.pwd
ssl = not args.no_ssl
retain = args.retain
subscribe = args.subscribe
removeall = args.removeall
publish_data = None
publish = args.publish
collect = args.collect
collect_file = None
only_topics = args.only_topics
publish_file = args.publishfile
topic = None
if not (subscribe or publish or removeall or collect or publish_file):
    print('error: either --subscribe, --publish, --removeall, --publishfile or --collect argument is required')
    print()
    parser.print_help()
    parser.exit()

if subscribe:
    topic = args.subscribe[0]
elif removeall:
    topic = args.removeall[0]
elif collect:
    topic = args.collect[0]
    collect_file = args.collect[1]
elif publish:
    topic = args.publish[0]
    publish_data = args.publish[1]

mqtt_client = mqttclient.MQTTClient(mqtt_clientid, mqtt_broker, mqtt_port, mqtt_user, mqtt_pwd, mqtt_transport, ssl=ssl, mqtt_version=mqtt_version)
mqtt_client.set_callbacks(on_connect=on_connect, on_publish=on_publish, on_message=on_message)
mqtt_client.connect()

while not EXIT:
    time.sleep(1)

if collect_file:
    print_tree(data_tree)