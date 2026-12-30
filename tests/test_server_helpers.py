import datetime
import json

from tests.fake_ha_api_wrapper import FakeHAApiWrapper, HAEntityState
from tests.fake_mqtt_client import FakeMQTTClient
from tests.helpers import *

remote_cmd_topic = "heatingcontrol/command"
remote_response_topic = "heatingcontrol/on_cmd_response"
remote_is_alive_topic = "heatingcontrol/serverdata/is_alive"
remote_on_scheduler_topic = "heatingcontrol/serverdata/on_scheduler"
remote_on_devices_topic = "heatingcontrol/serverdata/on_devices"
remote_on_entities_topic = "heatingcontrol/serverdata/on_entities"
remote_devices_state_topic = "heatingcontrol/serverdata/devices"

MQTT_PROTOCOL_TYPE = "mqtt"
HAAPI_PROTOCOL_TYPE = "home_assistant"
MQTT_HA_BASE_TOPIC = "homeassistant/climate"
MQTT_HA_SETPOINT_SUBTOPIC = "temperature"


class TSHelpers:
    def mqtt_publish_new_entity(entity:str, name:str, target_mqtt_instance=None, remote_mqtt_instance=None):
        """ publish (through MQTT) a new climate entity on home assistant side """
        # We need to remove the client name in entity
        base_entity = entity.split('.')[1] if '.' in entity else entity
        if not target_mqtt_instance:
            target_mqtt_instance = FakeMQTTClient.instance
        if not remote_mqtt_instance:
            remote_mqtt_instance = FakeMQTTClient.instance
        FakeMQTTClient.send_fake_message_raw('heat', f"{MQTT_HA_BASE_TOPIC}/{base_entity}/state",mqtt_instance=target_mqtt_instance)
        FakeMQTTClient.send_fake_message_raw('5.0', f"{MQTT_HA_BASE_TOPIC}/{base_entity}/min_temp",mqtt_instance=target_mqtt_instance)
        FakeMQTTClient.send_fake_message_raw('35.0', f"{MQTT_HA_BASE_TOPIC}/{base_entity}/max_temp",mqtt_instance=target_mqtt_instance)
        FakeMQTTClient.send_fake_message_raw('19.0', f"{MQTT_HA_BASE_TOPIC}/{base_entity}/{MQTT_HA_SETPOINT_SUBTOPIC}",mqtt_instance=target_mqtt_instance)
        FakeMQTTClient.send_fake_message_raw('20.3', f"{MQTT_HA_BASE_TOPIC}/{base_entity}/current_temperature",mqtt_instance=target_mqtt_instance)
        FakeMQTTClient.send_fake_message_raw(name, f"{MQTT_HA_BASE_TOPIC}/{base_entity}/friendly_name",mqtt_instance=target_mqtt_instance)
        FakeMQTTClient.send_fake_message_raw(datetime.datetime.now(datetime.timezone.utc).isoformat(), f"{MQTT_HA_BASE_TOPIC}/{base_entity}/last_updated",mqtt_instance=target_mqtt_instance)
        FakeMQTTClient.send_fake_message_raw('true', f"{MQTT_HA_BASE_TOPIC}/{base_entity}/restored",mqtt_instance=target_mqtt_instance)

        entities = {item['srventity']:item['name'] for item in json.loads(remote_mqtt_instance.published_messages[remote_on_entities_topic])}
        assert entity in entities

    def haapi_publish_new_entity(entity:str, name:str, setpoint:float = 0, current_temp:float = 0, remote_mqtt_instance=None):
        if not remote_mqtt_instance:
            remote_mqtt_instance = FakeMQTTClient.instance
        FakeHAApiWrapper.instance.publish_entity(HAEntityState.ctor(entity,name,setpoint,current_temp))
        entities = {item['srventity']:item['name'] for item in json.loads(remote_mqtt_instance.published_messages[remote_on_entities_topic])}
        assert entity in entities


    def mqtt_create_device(devname:str, entity:str, publish_entity:bool, add_device:bool, must_be_successful:bool =True, target_mqtt_instance=None, remote_mqtt_instance=None, caplog = None):
        """ Create a new device and/or discovered entity in the server.
            If publish_entity is True, the device entity is published on the HA side
            If add_device is True, the device is added by sending a remote client "add_device" command """
        
        if not target_mqtt_instance:
            target_mqtt_instance = FakeMQTTClient.instance
        if not remote_mqtt_instance:
            remote_mqtt_instance = FakeMQTTClient.instance
        
        # We first need to publish a new device entity to trigger auto-discovery in server
        # This will make the entity available to add a device
        if publish_entity:
            TSHelpers.mqtt_publish_new_entity(entity, devname, target_mqtt_instance, remote_mqtt_instance)

        if add_device:
            devices = json.loads(remote_mqtt_instance.published_messages.get(remote_on_devices_topic, "[]"))
            nb_devices = len(devices)
            # Now we add a new device on this entity
            cmdname = "add_device"
            params = {"name": devname, "srventity": entity}
            FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic, remote_mqtt_instance=remote_mqtt_instance)
            assert remote_response_topic in remote_mqtt_instance.published_messages
            if must_be_successful:
                assert '"status": "success"' in remote_mqtt_instance.published_messages[remote_response_topic]
            else:
                assert '"status": "failure"' in remote_mqtt_instance.published_messages[remote_response_topic]
            if caplog:
                check_no_error(caplog, True)

            # We check that the new device has been pushed to the remote clients by the server
            devices = json.loads(remote_mqtt_instance.published_messages.get(remote_on_devices_topic, "[]"))
            assert isinstance(devices, list)
            assert len(devices) == 1+nb_devices
            device = TSHelpers.mqtt_find_published_device(devname, remote_mqtt_instance=remote_mqtt_instance)
            assert isinstance(device, dict)
            assert device['srventity'] == entity
            assert f"{remote_devices_state_topic}/{device['mqttid']}" in remote_mqtt_instance.published_messages
            #remote_mqtt_instance.published_messages.clear()
        
        caplog.records.clear()

    def mqtt_change_active_schedule(schedule_name:str, caplog):
        """ Send a remote client "set_active_schedule" command """
        caplog.records.clear()
        if schedule_name != '':
            # We check that the schedule exists
            assert TSHelpers.mqtt_find_published_schedule(schedule_name)
        cmdname = "set_active_schedule"
        params = {"schedule_name": schedule_name}
        FakeMQTTClient.send_remote_client_fake_message(cmdname, params, remote_cmd_topic)
        assert remote_response_topic in FakeMQTTClient.instance.published_messages
        assert '"status": "success"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        assert '"cmd": "'+cmdname+'"' in FakeMQTTClient.instance.published_messages[remote_response_topic]
        check_no_error(caplog, True)
        if schedule_name=='':
            assert TSHelpers.mqtt_get_published_active_schedule_name() == None
        else:
            assert TSHelpers.mqtt_get_published_active_schedule_name() == schedule_name

    def mqtt_find_published_device(dev_name:str, remote_mqtt_instance=None)->dict:
        """ return the device with name dev_name currently published on the client remote interface
            return None if not found"""
        if not remote_mqtt_instance:
            remote_mqtt_instance = FakeMQTTClient.instance
        devices = json.loads(remote_mqtt_instance.published_messages[remote_on_devices_topic])
        found = None
        if isinstance(devices, list):
            for device in devices:
                if isinstance(device, dict) and 'name' in device and device['name']==dev_name:
                    assert found == None
                    found = device
        return found
    
    def mqtt_get_published_device_states(remote_mqtt_instance=None) -> dict[str, dict]:
        """ check that the list od devices whose data (temp, setpoint, ...) are published to remote clients"""
        if not remote_mqtt_instance:
            remote_mqtt_instance = FakeMQTTClient.instance
        published_devices:dict = {}
        for topic in remote_mqtt_instance.published_messages:
            if topic.startswith(remote_devices_state_topic+'/'):
                published_devices[topic[len(remote_devices_state_topic)+1:]] = json.loads(remote_mqtt_instance.published_messages[topic])
        return published_devices

    def mqtt_check_devices_consistency(remote_mqtt_instance=None) -> bool:
        """ Check that the device states published by the server (remote_devices_state_topic topic) are consistent
            with the devices list published (remote_on_devices_topic topic) """
        if not remote_mqtt_instance:
            remote_mqtt_instance = FakeMQTTClient.instance
        device_states:dict = TSHelpers.mqtt_get_published_device_states(remote_mqtt_instance=remote_mqtt_instance)
        devices = json.loads(remote_mqtt_instance.published_messages[remote_on_devices_topic])
        assert isinstance(devices, list)
        assert cmp_list(device_states.keys(), [dev['mqttid'] for dev in devices])
        devices_dict:dict = {}
        for dev in devices:
            devices_dict[dev['mqttid']] = dev
        for mqttid in device_states:
                assert devices_dict[mqttid]['mqttid'] == mqttid
        return True
    
    def mqtt_count_published_dev_references(dev_name:str)->int:
        """return the number of references for given device in the schedules currently published on the client remote interface"""
        count:int = 0
        device = TSHelpers.mqtt_find_published_device(dev_name)
        if device:
            count += 1
        
        schedule_names:list = ['']
        schedules = TSHelpers.mqtt_get_published_schedules()
        for schedule in schedules:
            for schedule_item in schedule['schedule_items']:
                if dev_name in schedule_item['devices']:
                    count += 1
            schedule_names.extend(schedule['alias'])

        for schedule in schedule_names:
            temp_sets = TSHelpers.mqtt_get_published_temp_sets(schedule)
            for temp_set in temp_sets:
                for device in temp_set['devices']:
                    if device['device_name'] == dev_name:
                        count += 1
        return count
    
    def mqtt_find_published_tset(tset_name:str, schedule_name:str)->dict|None:
        """find the given tset (for given schedule) currently published on the client remote interface"""
        scheduler = FakeMQTTClient.instance.published_messages_json[remote_on_scheduler_topic]
        temp_sets = None
        if schedule_name=='':
            if 'temperature_sets' in scheduler:
                temp_sets = scheduler['temperature_sets']
        else:
            schedule = TSHelpers.mqtt_find_published_schedule(schedule_name)
            if schedule and 'temperature_sets' in schedule:
                temp_sets = schedule['temperature_sets']
        if temp_sets:
            for tset in temp_sets:
                if tset['alias'] == tset_name:
                    return tset
        return None

    def mqtt_count_global_tempset_references(tset_name:str)->int:
        """Count all references to global tset_name in schedules
        add +1 if tset_name exists in global temperature sets

        :param tset_name: _description_
        :type tset_name: str
        :return: _description_
        :rtype: int
        """
        count:int = 0
        for schedule in TSHelpers.mqtt_get_published_schedules():
            look_in_schedule_items = True
            if 'temperature_sets' in schedule:
                for temp_set in schedule['temperature_sets']:
                    if temp_set['alias'] == tset_name:
                        # There is tset that has the same name, so we won't count references
                        # in this schedule items, for it references the local tset, not the global
                        look_in_schedule_items = False
                    if 'parent' in temp_set and temp_set['parent'] == tset_name:
                        count += 1
            if look_in_schedule_items:
                count += TSHelpers.count_local_tempset_references(schedule, tset_name)
            
        tset = TSHelpers.mqtt_find_published_tset(tset_name, '')
        if tset:
            count += 1
        else:
            # Error in configuration : we have references to a unknown temperature set
            assert count == 0
        return count

    def mqtt_get_published_schedules()->list:
        """return the schedules currently published on the client remote interface"""
        scheduler = FakeMQTTClient.instance.published_messages_json[remote_on_scheduler_topic]
        if 'schedules' in scheduler:
            schedules = scheduler['schedules']
            if isinstance(schedules, list):
                return schedules
        return []
    
    def mqtt_get_published_temp_sets(schedule_name:str='')->list:
        """return the temp sets (for given schedule) currently published on the client remote interface"""
        if schedule_name=='':
            data = FakeMQTTClient.instance.published_messages_json[remote_on_scheduler_topic]
        else:
            data = TSHelpers.mqtt_find_published_schedule(schedule_name)
        if data and 'temperature_sets' in data:
            res = data['temperature_sets']
            if isinstance(res,list):
                return res
        return []
    
    def mqtt_find_published_schedule(schedule_name:str)->dict|None:
        schedules = TSHelpers.mqtt_get_published_schedules()
        for schedule in schedules:
            if isinstance(schedule, dict) and 'alias' in schedule and schedule['alias']==schedule_name:
                return schedule
        return None
    
    def mqtt_get_published_active_schedule_name()->str:
        scheduler = FakeMQTTClient.instance.published_messages_json[remote_on_scheduler_topic]
        if 'active_schedule' in scheduler:
            return scheduler['active_schedule']
        return None
    
    def get_all_timeslots(timeslotSet:dict)->list:
        ts:list = []
        if 'timeslots' in timeslotSet:
            ts.extend(timeslotSet['timeslots'])
        else:
            ts.extend(timeslotSet['timeslots_A'])
            ts.extend(timeslotSet['timeslots_B'])
        return ts
    
    def count_local_tempset_references(schedule:dict, tset_name:str)->int:
        count:int = 0
        for schedule_item in schedule['schedule_items']:
            for timeslot_set in schedule_item['timeslots_sets']:
                for timeslot in TSHelpers.get_all_timeslots(timeslot_set):
                    if timeslot['temperature_set'] == tset_name:
                        count += 1
        return count
