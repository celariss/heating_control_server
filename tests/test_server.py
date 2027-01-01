import json
import logging
from os import path
from time import sleep
from device_interfaces.ha_device_interface import *
from device_interfaces.mqtt_device_interface import MQTTDeviceInterface
from protocols.ha_api_wrapper import HAApiWrapper, HAApiImport
from tests.fake_ha_api_wrapper import FakeHAApiWrapper
from tests.helpers import *

from controller import Controller
from protocols import mqttclient
from tests.fake_mqtt_client import FakeMQTTClient
from tests.test_server_helpers import *
   

class TestServer:
    @pytest.fixture
    def test_cleanup(self):
        yield
        self.controller.stop()
        FakeMQTTClient.restore_methods(mqttclient.MQTTClient)
        # removing config file created by the server
        remove_file(self.config_file)
    
    def __start_env(self, config_file_prefix:str='global_', fake_ha_api:bool=False):
        self.config_file = path.join(config_path,config_file_prefix+'configuration.yaml')
        # removing config file to come back to default config file
        remove_file(self.config_file)
        FakeMQTTClient.reset_statics()
        FakeMQTTClient.replace_methods(mqttclient.MQTTClient)
        self.controller = Controller(config_path, config_file_prefix)
        if fake_ha_api:
            HAApiImport.HAFilesAvailable = True
            replace_methods(HAApiWrapper, FakeHAApiWrapper)
        self.controller.start()

    def __after_start_check(self, clients_nb=1, remote_client_idx=0):
        # check on protocols
        assert self.controller.protocols.are_all_connected()
        assert 'mqtt' in self.controller.protocols.protocol_handlers
        assert len(self.controller.protocols.protocol_handlers['mqtt'].clients) == clients_nb
        assert self.controller.protocols.are_all_connected()
        assert len(FakeMQTTClient.instances) == clients_nb
        for instance in FakeMQTTClient.instances.values():
            assert instance != None and instance.deleted == False
            assert instance.bconnected==True

        # check on device interfaces
        assert len(self.controller.device_interfaces.interfaces) == 2 # MQTT and HA
        assert 'mqtt' in self.controller.device_interfaces.interfaces

        # Have Messages been published to the right interface client ?
        instances = list(FakeMQTTClient.instances.values())
        for idx in range(len(instances)):
            if idx == remote_client_idx:
                assert remote_is_alive_topic in instances[idx].published_messages
                assert remote_on_scheduler_topic in instances[idx].published_messages
                assert remote_on_devices_topic in instances[idx].published_messages
                assert remote_on_entities_topic in instances[idx].published_messages
            else:
                assert remote_is_alive_topic not in instances[idx].published_messages
                assert remote_on_scheduler_topic not in instances[idx].published_messages
                assert remote_on_devices_topic not in instances[idx].published_messages
                assert remote_on_entities_topic not in instances[idx].published_messages

        TSHelpers.mqtt_check_devices_consistency(remote_mqtt_instance=instances[remote_client_idx])
    
    def __stop_env(self):
        self.controller.stop()
        for instance in FakeMQTTClient.instances.values():
            assert instance.bconnected==False
            assert remote_is_alive_topic not in instance.published_messages or instance.published_messages[remote_is_alive_topic] == ''
            assert instance.deleted == True
    
    # test if the complete server can start and stop without errors
    def test_server_init(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        FakeMQTTClient.connect_allowed = False
        self.__start_env()
        assert self.controller.protocols.are_all_connected() == False
        self.__stop_env()

        FakeMQTTClient.connect_allowed = True
        self.__start_env()
        self.__after_start_check()
        self.__stop_env()
        
        check_no_error(caplog, True)

    def test_server_bad_mqtt_command(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        FakeMQTTClient.send_fake_message_raw("malformed message", remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "MISSING_NODES"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        FakeMQTTClient.instance.published_messages.clear()
        FakeMQTTClient.send_remote_client_fake_message("badcommand", {}, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "badcommand"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "BAD_VALUE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        
        self.__stop_env()

    def test_server_missing_parameter(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        cmdlist = ["set_setpoint","set_device_name","add_device","set_device_entity",
                   "delete_device","set_active_schedule","delete_schedule","set_schedule_name","set_schedule_properties",
                   "set_schedule","set_scheduler_settings","set_tempset_name","set_tempsets"]

        params = {}
        for cmdname in cmdlist:
            FakeMQTTClient.instance.published_messages.clear()
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
            assert remote_response_topic in FakeMQTTClient.instance.published_messages
            assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"id": "MISSING_NODES"' in FakeMQTTClient.instance.published_messages[remote_response_topic], f"command={cmdname}"

        # Special case : "set_devices_order" and "set_schedules_order" expect a list
        cmdlist = ["set_devices_order", "set_schedules_order"]
        for cmdname in cmdlist:
            FakeMQTTClient.instance.published_messages.clear()
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
            assert remote_response_topic in FakeMQTTClient.instance.published_messages
            assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"id": "BAD_VALUE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        self.__stop_env()
        
    def test_server_emptyorbad_parameter(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        TSHelpers.mqtt_create_device('device#1', 'mqtt_ha.test-dev-entity#1', True, False, caplog = caplog)

        cmdlist = [("set_setpoint", {"device_name":"device#1", "setpoint":""}),
                   ("set_devices_order", ""),
                   ("set_device_name", {"old_name":"device#1", "new_name":""}),
                   ("add_device", {"name": "", "srventity": "mqtt_ha.test-dev-entity#1"}),
                   ("set_schedule_name", {"old_name": "schedule#1", "new_name": ""}),
                   ("set_schedule_properties", {"name": "schedule#1", "new_name": "", "parent":""}),
                   ("set_schedule", ""),
                   ("set_scheduler_settings", {"manual_mode_reset_event":""}),
                   ("set_scheduler_settings", {"manual_mode_reset_event":"value"}),
                   ("set_scheduler_settings", {"manual_mode_reset_event":0}),
                   ("set_scheduler_settings", {"manual_mode_reset_event":25}),
                   ("set_schedules_order", ""),
                   ("set_tempset_name", {"old_name":"tset#1", "new_name":"", "schedule_name":""}),
                   ("set_tempsets", {"temperature_sets":"", "schedule_name":""}),
                   ]

        for cmd in cmdlist:
            cmdname = cmd[0]
            params = cmd[1]
            FakeMQTTClient.instance.published_messages.clear()
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
            assert remote_response_topic in FakeMQTTClient.instance.published_messages
            assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"id": "BAD_VALUE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        self.__stop_env()

    def test_server_badreference(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        TSHelpers.mqtt_create_device('device#1', 'mqtt_ha.test-dev-entity#1', True, False, caplog=caplog)

        cmdlist = [("set_setpoint", {"device_name":"", "setpoint":10.0}),
                   ("set_devices_order", ["dev"]),
                   ("set_device_name", {"old_name":"", "new_name":"dd"}),
                   ("add_device", {"name": "myname", "srventity": ""}),
                   ("set_device_entity", {"name": "", "new_srventity": "test-dev-entity#1"}),
                   ("set_device_entity", {"name": "device#1", "new_srventity": ""}),
                   ("delete_device", {"name": ""}),
                   ("delete_device", {"name": "my_device"}),
                   ("set_active_schedule", {"schedule_name":"my_schedule"}),
                   ("delete_schedule", {"schedule_name":"my_schedule"}),
                   ("set_schedule_name", {"old_name": "my_schedule", "new_name": "name"}),
                   ("set_schedule_properties", {"name": "my_schedule", "new_name": "name", "parent":""}),
                   ("set_schedule_properties", {"name": "schedule#1", "new_name": "name", "parent":"my_schedule"}),
                   ("set_schedules_order", ["test"]),
                   ("set_schedules_order", ["schedule#1", "test"]),
                   ("set_tempset_name", {"old_name":"mytset", "new_name":"name", "schedule_name":""}),
                   ("set_tempset_name", {"old_name":"tset#1", "new_name":"name", "schedule_name":"schedule"}),
                   ("set_tempset_name", {"old_name":"tset#1", "new_name":"name", "schedule_name":"schedule#3"}),
                ]

        for cmd in cmdlist:
            cmdname = cmd[0]
            params = cmd[1]
            FakeMQTTClient.instance.published_messages.clear()
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
            assert remote_response_topic in FakeMQTTClient.instance.published_messages
            assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"id": "BAD_REFERENCE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        self.__stop_env()

    def test_server_duplicate_key(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        TSHelpers.mqtt_create_device('device#1', 'mqtt_ha.test-dev-entity#1', True, False, caplog=caplog)

        cmdlist = [("set_device_name", {"old_name":"device#1", "new_name":"device#2"}),
                   ("add_device", {"name":"device#1", "srventity":"mqtt_ha.test-dev-entity#1"}),
                   ("set_schedule_name", {"old_name":"schedule#1", "new_name":"schedule#2"}),
                   ("set_schedule_properties", {"name":"schedule#1", "new_name":"schedule#2", "parent":""}),
                   ("set_tempset_name", {"old_name":"tset#1", "new_name":"tset#2", "schedule_name":""}),
                   ("set_tempset_name", {"old_name":"sch3_tset#1", "new_name":"sch3_tset#2", "schedule_name":"schedule#3"}),
                   ("set_tempsets", {"temperature_sets":[{'alias':'tset#1','devices':[]},{'alias':'tset#1','devices':[]}], "schedule_name":""}),
                ]
        
        for cmd in cmdlist:
            cmdname = cmd[0]
            params = cmd[1]
            FakeMQTTClient.instance.published_messages.clear()
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
            assert remote_response_topic in FakeMQTTClient.instance.published_messages
            assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
            assert '"id": "DUPLICATE_UNIQUE_KEY"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        self.__stop_env()

    def test_server_set_setpoint(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        # We check that the device exists
        assert TSHelpers.mqtt_find_published_device("device#2")

        cmdname = "set_setpoint"
        params = {"device_name": "device#2", "setpoint":20.0}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        #We check that a setpoint command has been sent to mqtt entity
        topic = 'homeassistant/climate/test-dev-entity#2/new_setpoint'
        assert topic in FakeMQTTClient.instance.published_messages
        assert FakeMQTTClient.instance.published_messages[topic] == '20.0'

        self.__stop_env()

    def test_server_set_setpoint_HA_API(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        # Now same thing with HA API
        self.__start_env("multi_HA_", fake_ha_api=True)
        self.__after_start_check(clients_nb=3)
        client_remote:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(0)

        cmdname = "set_setpoint"
        params = {"device_name": "Dev2", "setpoint":20.0}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, remote_mqtt_instance=client_remote)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # We check that a setpoint command has been sent to mqtt entity
        assert 'edev2' in FakeHAApiWrapper.instance.received_messages
        assert FakeHAApiWrapper.instance.received_messages['edev2']['value'] == 20.0

        self.__stop_env()

    def test_server_set_devices_order(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        # We check the devices order
        devices = json.loads(FakeMQTTClient.instance.published_messages[remote_on_devices_topic])
        assert len(devices)==3
        assert devices[0]['name'] == "device#1"
        assert devices[1]['name'] == "device#2"
        assert devices[2]['name'] == "device#3"

        # Checking error detection (missing device#1 in list)
        cmdname = "set_devices_order"
        params = ["device#2", "device#3"]
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "MISSING_VALUE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"value": "device#1"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        caplog.records.clear()
        cmdname = "set_devices_order"
        params = ["device#2", "device#1", "device#3"]
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # We check the new order
        devices = json.loads(FakeMQTTClient.instance.published_messages[remote_on_devices_topic])
        assert len(devices)==3
        assert devices[0]['name'] == "device#2"
        assert devices[1]['name'] == "device#1"
        assert devices[2]['name'] == "device#3"

        self.__stop_env()

    def test_set_device_name(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        # We check the number of references to device#1
        count = TSHelpers.mqtt_count_published_dev_references("device#1")
        assert count > 1

        cmdname = "set_device_name"
        params = {"old_name": "device#1", "new_name": "my_device"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # We check that the device has been actually renamed
        # 1) There is no occurence of device#1 left anywhere in configuration
        assert TSHelpers.mqtt_count_published_dev_references("device#1") == 0
        # 2) The new device name exists
        assert TSHelpers.mqtt_find_published_device("my_device")
        # 2) Every device reference has been renamed
        assert TSHelpers.mqtt_count_published_dev_references("my_device") == count
        device_states:dict = TSHelpers.mqtt_get_published_device_states()
        # We check that the device states published by the server are consistent with the devices list published (on_devices topic)
        TSHelpers.mqtt_check_devices_consistency()
        assert cmp_list(device_states.keys(), ["my_device", "device_2", "device_3"])

        self.__stop_env()

    def test_add_device(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()
        # Check that we can add a new entity on domotic server side then create a device with it
        TSHelpers.mqtt_create_device("my_device", "mqtt_ha.my_entity", True, True, True, caplog=caplog)
        # Now check that we can add a new entity with same name as the previous one, and create a device with a new name with it
        TSHelpers.mqtt_create_device("my_device", "mqtt_ha.my_entity2", True, False, True, caplog=caplog)
        TSHelpers.mqtt_create_device("my_device2", "mqtt_ha.my_entity2", False, True, True, caplog=caplog)
        TSHelpers.mqtt_check_devices_consistency()
        self.__stop_env()

    def test_set_device_entity(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env("multi2_", fake_ha_api=True)
        self.__after_start_check(clients_nb=3)
        client_remote:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(0)

        devices:list = [dev.name for dev in self.controller.devices.values()]

        # check that "set_device_entity" command fails when target entity does not exist
        cmdname = "set_device_entity"
        params = {"name": "Dev1", "new_srventity": "mqtt_1.my_entity"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, client_remote)
        assert remote_response_topic in client_remote.published_messages
        assert '"status": "failure"' in client_remote.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]
        assert '"id": "BAD_REFERENCE"' in client_remote.published_messages[remote_response_topic]

        # publishing a new device entity so that the "set_device_entity" command is good
        TSHelpers.mqtt_create_device("Dev", "mqtt_1.my_entity", True, False, target_mqtt_instance=FakeMQTTClient.get_instance_by_idx(1), caplog=caplog)
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, client_remote)
        assert remote_response_topic in client_remote.published_messages
        assert '"status": "success"' in client_remote.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # Checking 
        TSHelpers.mqtt_check_devices_consistency(remote_mqtt_instance=client_remote)
        device = TSHelpers.mqtt_find_published_device("Dev1", remote_mqtt_instance=client_remote)
        assert isinstance(device, dict)
        assert device['srventity'] == "mqtt_1.my_entity"
        # check that devices order is the same
        new_devices:list = [dev.name for dev in self.controller.devices.values()]
        assert devices == new_devices

        # Now we check that we can change a device entity from one domotic server to another in the same mqtt protocol
        TSHelpers.mqtt_create_device("Dev", "mqtt_2.my_entity_2", True, False, target_mqtt_instance=FakeMQTTClient.get_instance_by_idx(2), caplog=caplog)
        params = {"name": "Dev1", "new_srventity": "mqtt_2.my_entity_2"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, client_remote)
        assert remote_response_topic in client_remote.published_messages
        assert '"status": "success"' in client_remote.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]
        assert "mqtt_2.my_entity_2" in self.controller.devices

         # Checking 
        TSHelpers.mqtt_check_devices_consistency(remote_mqtt_instance=client_remote)
        device = TSHelpers.mqtt_find_published_device("Dev1", remote_mqtt_instance=client_remote)
        assert isinstance(device, dict)
        assert device['srventity'] == "mqtt_2.my_entity_2"
        device = self.controller.devices["mqtt_2.my_entity_2"]
        assert device.protocol_client_name == 'mqtt_2' and device.protocol_type == MQTT_PROTOCOL_TYPE
        # check that devices order is the same
        new_devices:list = [dev.name for dev in self.controller.devices.values()]
        assert devices == new_devices

        # At last we check that we can change a device entity from one domotic server to another in a DIFFERENT protocol (MQTT -> HA)
        #TSHelpers.mqtt_create_device("Dev", "ha_api_1.my_entity_1", True, False, target_mqtt_instance=FakeMQTTClient.get_instance_by_idx(3), caplog=caplog)
        TSHelpers.haapi_publish_new_entity("ha_api_1.my_entity_1", "Dev")
        params = {"name": "Dev1", "new_srventity": "ha_api_1.my_entity_1"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, client_remote)
        assert remote_response_topic in client_remote.published_messages
        assert '"status": "success"' in client_remote.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]

         # Checking 
        TSHelpers.mqtt_check_devices_consistency(remote_mqtt_instance=client_remote)
        device = TSHelpers.mqtt_find_published_device("Dev1", remote_mqtt_instance=client_remote)
        assert isinstance(device, dict)
        assert device['srventity'] == "ha_api_1.my_entity_1"
        device = self.controller.devices["ha_api_1.my_entity_1"]
        assert device.protocol_client_name == 'ha_api_1' and device.protocol_type == HAAPI_PROTOCOL_TYPE
        # check that devices order is the same
        new_devices:list = [dev.name for dev in self.controller.devices.values()]
        assert devices == new_devices
        
        check_no_error(caplog, True)
        self.__stop_env()
    
    def test_server_delete_device(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        # We check that the devices exist
        assert TSHelpers.mqtt_find_published_device("device#1")
        assert TSHelpers.mqtt_find_published_device("device#2")

        # We try to delete a device that is referenced in scheduler
        cmdname = "delete_device"
        params = {"name": "device#1"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "REFERENCED_NODE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"node": "device#1"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        caplog.records.clear()

        # Now we delete a "free" device
        cmdname = "delete_device"
        params = {"name": "device#2"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # We check that the device has been actually deleted
        assert TSHelpers.mqtt_find_published_device("device#2") == None

        self.__stop_env()
        
    def test_set_active_schedule(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()
        
        TSHelpers.mqtt_change_active_schedule("schedule#2", caplog)

        cmdname = "delete_schedule"
        params = {"schedule_name": "schedule#2"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        TSHelpers.mqtt_change_active_schedule("", caplog)

        self.__stop_env()

    def test_delete_schedule(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()
        
        # We change the active schedule
        TSHelpers.mqtt_change_active_schedule("schedule#2", caplog)

        # Trying to delete the schedule#1
        cmdname = "delete_schedule"
        params = {"schedule_name": "schedule#1"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "REFERENCED_NODE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        caplog.records.clear()

        # Now we delete the schedule#2
        cmdname = "delete_schedule"
        params = {"schedule_name": "schedule#2"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # We check that schedule#2 has been deleted
        assert TSHelpers.mqtt_find_published_schedule("schedule#2") == None
        # We check that there is no active schedule anymore
        assert TSHelpers.mqtt_get_published_active_schedule_name() == None

        self.__stop_env()

    def test_set_schedule_name(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        # We change the active schedule
        TSHelpers.mqtt_change_active_schedule("schedule#1", caplog)

        # Now we rename the schedule#1
        cmdname = "set_schedule_name"
        params = {"old_name": "schedule#1", "new_name": "my_schedule"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # We check that :
        # - the schedule has been renamed
        # - the active schedule has been renamed
        # - the schedule#2 parent has been renamed
        assert TSHelpers.mqtt_find_published_schedule("schedule#1") == None
        assert TSHelpers.mqtt_find_published_schedule("my_schedule")
        assert TSHelpers.mqtt_get_published_active_schedule_name() == "my_schedule"
        schedule2 = TSHelpers.mqtt_find_published_schedule("schedule#2")
        assert schedule2 and 'parent_schedule' in schedule2 and schedule2['parent_schedule']=="my_schedule"

        self.__stop_env()

    def test_set_schedule_properties(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        cmdname = "set_schedule_properties"
        params = {"name": "schedule#1", "new_name": "schedule#1", "parent":"schedule#2"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "CIRCULAR_REF"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        caplog.records.clear()

        # We change the active schedule
        TSHelpers.mqtt_change_active_schedule("schedule#1", caplog)

        # Then we rename the schedule#1
        cmdname = "set_schedule_properties"
        params = {"name": "schedule#1", "new_name": "my_schedule", "parent":""}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        # We check that :
        # - the schedule has been renamed
        # - the active schedule has been renamed
        # - the schedule#2 parent has been renamed
        assert TSHelpers.mqtt_find_published_schedule("schedule#1") == None
        assert TSHelpers.mqtt_find_published_schedule("my_schedule")
        assert TSHelpers.mqtt_get_published_active_schedule_name() == "my_schedule"
        schedule2 = TSHelpers.mqtt_find_published_schedule("schedule#2")
        assert schedule2 and 'parent_schedule' in schedule2 and schedule2['parent_schedule']=="my_schedule"

        # Now we change the parent of schedule#3
        cmdname = "set_schedule_properties"
        params = {"name": "schedule#3", "new_name": "schedule#3", "parent":"schedule#2"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        schedule3 = TSHelpers.mqtt_find_published_schedule("schedule#3")
        assert schedule3 and 'parent_schedule' in schedule3 and schedule3['parent_schedule']=="schedule#2"

        self.__stop_env()

    def test_set_schedule(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        schedule3 = TSHelpers.mqtt_find_published_schedule("schedule#3")
        assert schedule3
        schedule3['parent_schedule'] = 'schedule#2'

        cmdname = "set_schedule"
        params = schedule3
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        schedule3 = TSHelpers.mqtt_find_published_schedule("schedule#3")
        assert schedule3
        assert schedule3['parent_schedule'] == 'schedule#2'

        schedule3['alias'] = 'schedule#4'
        cmdname = "set_schedule"
        params = schedule3
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        schedule4 = TSHelpers.mqtt_find_published_schedule("schedule#4")
        assert schedule4
        assert schedule4['parent_schedule'] == 'schedule#2'

        self.__stop_env()

    def test_set_schedule_settings(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        cmdname = "set_scheduler_settings"
        params = {"manual_mode_reset_event": 2}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        cmdname = "set_scheduler_settings"
        params = {"manual_mode_reset_event": "timeslot_change"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        cmdname = "set_scheduler_settings"
        params = {"manual_mode_reset_event": "setpoint_change"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        self.__stop_env()

    def test_set_schedules_order(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        cmdname = "set_schedules_order"
        params = ["schedule#1", "schedule#3", "schedule#2", "schedule#4"]
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        schedules = TSHelpers.mqtt_get_published_schedules()
        assert schedules[0]['alias'] == "schedule#1"
        assert schedules[1]['alias'] == "schedule#3"
        assert schedules[2]['alias'] == "schedule#2"
        assert schedules[3]['alias'] == "schedule#4"

        cmdname = "set_schedules_order"
        params = ["schedule#1", "schedule#3"]
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "MISSING_VALUE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        self.__stop_env()

    def test_set_tempset_name_global(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        # We check the number of references to tset#1
        count = TSHelpers.mqtt_count_global_tempset_references("tset#1")
        assert count > 1

        cmdname = "set_tempset_name"
        params = {"old_name": "tset#1", "new_name":"my_tset", "schedule_name":""}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        assert TSHelpers.mqtt_count_global_tempset_references("tset#1") == 0
        # schedule#4 has a local temperature set named tset#1, 
        # so the local references in schedule items must not have been renamed
        for item in TSHelpers.mqtt_find_published_schedule('schedule#4')['schedule_items']:
            for timeslot_set in item['timeslots_sets']:
                for timeslot in TSHelpers.get_all_timeslots(timeslot_set):
                    assert timeslot['temperature_set'] != "my_tset"
        assert TSHelpers.mqtt_count_global_tempset_references("my_tset") == count

        self.__stop_env()

    def test_set_tempset_name_local(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        # We check the number of references to global tset#1
        count = TSHelpers.mqtt_count_global_tempset_references("tset#1")
        assert count > 1
        assert TSHelpers.mqtt_count_global_tempset_references("my_tset") == 0

        cmdname = "set_tempset_name"
        params = {"old_name": "tset#1", "new_name":"my_tset", "schedule_name":"schedule#4"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        assert TSHelpers.mqtt_count_global_tempset_references("tset#1") == count
        assert TSHelpers.mqtt_count_global_tempset_references("my_tset") == 0
        # schedule#4 has a local temperature set named tset#1 that must have been renamed
        schedule4 = TSHelpers.mqtt_find_published_schedule('schedule#4')
        for item in schedule4['schedule_items']:
            for timeslot_set in item['timeslots_sets']:
                for timeslot in TSHelpers.get_all_timeslots(timeslot_set):
                    assert timeslot['temperature_set'] != "tset#1"
        assert TSHelpers.count_local_tempset_references(schedule4, "my_tset") == 2
        
        self.__stop_env()

    def test_set_tempsets(self, test_cleanup, caplog):
        caplog.set_level(logging.INFO)
        self.__start_env()
        self.__after_start_check()

        cmdname = "set_tempsets"
        params = {"temperature_sets": [{'alias': 'tset#2', 'devices': [{'device_name': 'device#1', 'setpoint': 16.0}]},
                                       {'alias': 'tset#1', 'devices': [{'device_name': 'device#1', 'setpoint': 13.0}]}],
                "schedule_name":""}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        cmdname = "set_tempsets"
        params = {"temperature_sets": [{'alias': 'sch4_tset#2', 'devices': [{'device_name': 'device#1', 'setpoint': 16.0}]},
                                       {'alias': 'sch4_tset#3', 'devices': [{'device_name': 'device#1', 'setpoint': 13.0}]}],
                "schedule_name":"schedule#4"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)

        cmdname = "set_tempsets"
        params = {"temperature_sets": [{'alias': 'tset#2', 'devices': [{'device_name': 'device#1', 'setpoint': 16.0}]},
                                       {'alias': 'tset#3', 'devices': [{'device_name': 'device#1', 'setpoint': 13.0}]}],
                "schedule_name":""}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "BAD_REFERENCE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"reference": "tset#1"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        cmdname = "set_tempsets"
        params = {"temperature_sets": [{'alias': 'tset#2', 'devices': [{'device_name': 'device#1', 'setpoint': 16.0}]}],
                "schedule_name":"schedule#4"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "failure"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"id": "BAD_REFERENCE"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"reference": "sch4_tset#2"' in FakeMQTTClient.instance.published_messages[remote_response_topic]

        self.__stop_env()

    def test_multi_servers(self, test_cleanup, caplog):
            """ The goal here is to test the case when some devices are linked to a specific protocol instance (client)
                and other devices are linked to another instance
                This tests case will check that all messages are correctly routed in the 2 directions
            """
            caplog.set_level(logging.INFO)
            self.__start_env('multi1_')
            remote_client_idx = 2
            # 3 clients declared in config : "mqtt_1", "mqtt_2" and "remote"
            self.__after_start_check(clients_nb=3, remote_client_idx=remote_client_idx)

            interface:MQTTDeviceInterface = self.controller.device_interfaces.interfaces['mqtt']
            # 3 devices : Dev1 and Dev3 are connected to "mqtt_1" client, Dev3 and Dev4 are connected to "mqtt_2"
            assert len(interface.devices) == 4

            # We get the 3 clients
            client1:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(0)
            client2:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(1)
            client_remote:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(remote_client_idx)
            client_remote.published_messages.clear()

            # Checking that a message sent by remote client to "Dev1" is routed toward "client1" server
            cmdname = "set_setpoint"
            params = {"device_name":"Dev1", "setpoint":"12.5"}
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, remote_mqtt_instance=client_remote)
            assert remote_response_topic in client_remote.published_messages
            assert '"status": "success"' in client_remote.published_messages[remote_response_topic]
            assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]
            assert len(client1.published_messages) == 1
            assert len(client2.published_messages) == 0
            assert f"{MQTT_HA_BASE_TOPIC}/edev1/new_setpoint" in  client1.published_messages
            assert client1.published_messages[f"{MQTT_HA_BASE_TOPIC}/edev1/new_setpoint"] == '12.5'

            # Checking that a message sent by remote client to "Dev2" is routed toward "client2" server
            client1.published_messages.clear()
            client2.published_messages.clear()
            client_remote.published_messages.clear()
            cmdname = "set_setpoint"
            params = {"device_name":"Dev2", "setpoint":"13.5"}
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, remote_mqtt_instance=client_remote)
            assert remote_response_topic in client_remote.published_messages
            assert '"status": "success"' in client_remote.published_messages[remote_response_topic]
            assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]
            assert len(client1.published_messages) == 0
            assert len(client2.published_messages) == 1
            assert f"{MQTT_HA_BASE_TOPIC}/edev2/new_setpoint" in  client2.published_messages
            assert client2.published_messages[f"{MQTT_HA_BASE_TOPIC}/edev2/new_setpoint"] == '13.5'
            

            # Checking that a message sent by "client1" and "client2" servers for all devices are routed toward "remote" client
            client1.published_messages.clear()
            client2.published_messages.clear()
            client_remote.published_messages.clear()
            # sending Dev3 message from client1 (Dev3 is purposely linked to the same mqtt path as Dev2, but not on the same server client)
            msg = "14.5"
            topic = f"{MQTT_HA_BASE_TOPIC}/edev2/{MQTT_HA_SETPOINT_SUBTOPIC}"
            FakeMQTTClient.send_fake_message_raw(msg, topic, mqtt_instance=client1)
            # sending Dev4 message from client1 (should be ignored since Dev4 is not linked to client1 server)
            topic = f"{MQTT_HA_BASE_TOPIC}/edev4/{MQTT_HA_SETPOINT_SUBTOPIC}"
            FakeMQTTClient.send_fake_message_raw(msg, topic, mqtt_instance=client1)
            assert len(client1.published_messages) == 0
            assert len(client2.published_messages) == 0
            assert len(client_remote.published_messages) == 1
            assert f"{remote_devices_state_topic}/Dev3" in client_remote.published_messages
            assert '"setpoint": 14.5' in client_remote.published_messages[f"{remote_devices_state_topic}/Dev3"]
            assert self.controller.devices['mqtt_1.edev2'].setpoint == 14.5

            client1.published_messages.clear()
            client2.published_messages.clear()
            client_remote.published_messages.clear()

            check_no_error(caplog, True)

            self.__stop_env()

    def test_multi_clients(self, test_cleanup, caplog):
        """ The goal here is to test the case when several remote clients are connected
            This tests case will check that all request response from the server reach the right client
        """
        caplog.set_level(logging.INFO)
        self.__start_env('multi1_')
        remote_client_idx = 2
        # 3 clients declared in config : "mqtt_1", "mqtt_2" and "remote"
        self.__after_start_check(clients_nb=3, remote_client_idx=remote_client_idx)

        interface:MQTTDeviceInterface = self.controller.device_interfaces.interfaces['mqtt']
        # 3 devices : Dev1 and Dev3 are connected to "mqtt_1" client, Dev3 and Dev4 are connected to "mqtt_2"
        assert len(interface.devices) == 4

        # We get the 3 clients
        client1:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(0)
        client2:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(1)
        client_remote:FakeMQTTClient = FakeMQTTClient.get_instance_by_idx(remote_client_idx)
        client_remote.published_messages.clear()

        # Checking that a message sent by remote client without clientid is answered by a generic response for all clients
        cmdname = "set_setpoint"
        params = {"device_name":"Dev1", "setpoint":"12.5"}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, remote_mqtt_instance=client_remote)
        assert remote_response_topic in client_remote.published_messages
        assert '"status": "success"' in client_remote.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]
        assert '"cid"' not in client_remote.published_messages[remote_response_topic]
        client_remote.published_messages.clear()

        # Checking that a message sent by remote client with a clientid is answered by a response for only the given clientis
        cmdname = "set_setpoint"
        params = {"device_name":"Dev1", "setpoint":"12.5"}
        clientid = '#001'
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, cid=clientid, remote_mqtt_instance=client_remote)
        assert remote_response_topic in client_remote.published_messages
        assert '"status": "success"' in client_remote.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in client_remote.published_messages[remote_response_topic]
        assert '"cid": "'+clientid+'"' in client_remote.published_messages[remote_response_topic]

        client1.published_messages.clear()
        client2.published_messages.clear()
        client_remote.published_messages.clear()

        check_no_error(caplog, True)

        self.__stop_env()
