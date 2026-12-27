import datetime
import os
import pytest
from tests.helpers import *

from configuration import Configuration
from errors import *


class TestConfiguration:
    def test_init_missingfile(self):
        with pytest.raises(CfgError) as excinfo:
            config:Configuration = Configuration('.', '_', auto_save=False)
        assert excinfo.value.id == ECfgError.MISSING_FILE

    def test_init_badfile_syntax(self):
        with pytest.raises(CfgError) as excinfo:
            config:Configuration = Configuration(config_path, 'bad_', auto_save=False)
        assert excinfo.value.id == ECfgError.BAD_FILE_CONTENT

    def test_init_goodfile(self):
        config:Configuration = Configuration(config_path, 'good_', auto_save=False)

    def test_init_minimalfile(self):
        config:Configuration = Configuration(config_path, 'minimal_', auto_save=False)

    def test_init_default_file(self):
        path = config_path + '/configuration.yaml'
        if os.path.exists(path):
            os.remove(path)
        config:Configuration = Configuration(config_path, '')
        assert os.path.exists(path)
        os.remove(path)

    def test_schedule_parent(self):
        # Preparing a configuration to test 'parent' management
        config:Configuration = Configuration(config_path, 'minimal_', auto_save=False)
        config_scheduler = config.get_scheduler()
        excinfo = config.add_device('Dev1', '', '', {})
        assert not excinfo
        excinfo = config.set_temperature_sets([{'alias': 'TSet1', 'devices':[{'device_name':'Dev1','setpoint':10.0}]}])
        assert not excinfo
        items = [{'devices':['Dev1'],
                  'timeslots_sets':[{'dates':['1','2','3','4','5','6','7'],'timeslots':[
                           {'start_time':datetime.time.fromisoformat('00:00:00'),
                            'temperature_set':'TSet1'}]}]}]
        
        excinfo = config.set_schedule({'alias':'test', 'schedule_items':items, 'parent_schedule':''})
        assert excinfo and excinfo.id == ECfgError.BAD_REFERENCE
        excinfo = config.set_schedule({'alias':'test', 'schedule_items':items, 'parent_schedule':'toto'})
        assert excinfo and excinfo.id == ECfgError.BAD_REFERENCE
        excinfo = config.set_schedule({'alias':'parent', 'schedule_items':items})
        assert not excinfo
        excinfo = config.set_schedule({'alias':'test', 'schedule_items':items, 'parent_schedule':'parent'})
        assert config.get_schedule('test') != None
        # Testing circular reference detection
        excinfo = config.set_schedule({'alias':'test2', 'schedule_items':items, 'parent_schedule':'test'})
        assert not excinfo
        excinfo = config.set_schedule({'alias':'parent', 'schedule_items':items, 'parent_schedule':'test2'})
        assert excinfo and excinfo.id == ECfgError.CIRCULAR_REF

    def test_get_scheduler_manual_mode_reset(self):
        config:Configuration = Configuration(config_path, 'good_', auto_save=False)
        assert type(config.get_scheduler_manual_mode_reset_event()) == int
        assert config.get_scheduler_manual_mode_reset_event() == 6

    def test_settings_manualreset1(self, caplog):
        with pytest.raises(CfgError) as excinfo:
            config:Configuration = Configuration(config_path, 'bad_set_ms1_', auto_save=False)
        assert excinfo.value.id == ECfgError.BAD_VALUE
        assert excinfo.value.node_path == "/scheduler.settings.manual_mode_reset_event"
        assert 'value' in excinfo.value.params and excinfo.value.params['value']=="test_value"
        assert find_first_error(caplog)
        assert "scheduler.settings.manual_mode_reset_event" in caplog.text
        assert "test_value" in caplog.text

    def test_settings_manualreset2(self, caplog):
        with pytest.raises(CfgError) as excinfo:
            config:Configuration = Configuration(config_path, 'bad_set_ms2_', auto_save=False)
        assert excinfo.value.id == ECfgError.BAD_VALUE
        assert excinfo.value.node_path == "/scheduler.settings.manual_mode_reset_event"
        assert 'value' in excinfo.value.params and excinfo.value.params['value']==25
        assert find_first_error(caplog)
        assert "scheduler.settings.manual_mode_reset_event" in caplog.text
        assert "25" in caplog.text

    def test_add_device_error(self, caplog):
        config:Configuration = Configuration(config_path, 'good_', auto_save=False)
        err:CfgError = config.add_device('Dev1', 'entity', 'mqtt_ha', {'a':'b'})
        assert err.id == ECfgError.DUPLICATE_UNIQUE_KEY
        assert 'key' in err.params
        assert err.params['key'] == 'Dev1'

        err = config.add_device('NewDev', 'valve_2', 'mqtt_ha', {'a':'b'})
        assert err.id == ECfgError.DUPLICATE_UNIQUE_KEY
        assert 'key' in err.params
        assert err.params['key'] == 'valve_2'

    def test_change_device_name_error(self, caplog):
        config:Configuration = Configuration(config_path, 'good_', auto_save=False)
        err:CfgError = config.change_device_name('Dev1', 'Dev2')
        assert err.id == ECfgError.DUPLICATE_UNIQUE_KEY
        assert 'key' in err.params
        assert err.params['key'] == 'Dev2'

        err = config.change_device_name('NewDev', 'Dev5')
        assert err.id == ECfgError.BAD_REFERENCE
        assert 'reference' in err.params
        assert err.params['reference'] == 'NewDev'

    def test_change_device_entity(self, caplog):
        config:Configuration = Configuration(config_path, 'good_', auto_save=False)
        err:CfgError = config.change_device_entity('Dev1', 'valve_2', 'mqtt_1', {})
        assert err.id == ECfgError.DUPLICATE_UNIQUE_KEY
        assert 'key' in err.params
        assert err.params['key'] == 'valve_2'

        err = config.change_device_entity('NewDev', 'entity', 'mqtt_1', {})
        assert err.id == ECfgError.BAD_REFERENCE
        assert 'reference' in err.params
        assert err.params['reference'] == 'NewDev'

        err = config.change_device_entity('Dev1', 'entity', 'mqtt_3', {})
        assert err.id == ECfgError.BAD_REFERENCE
        assert 'reference' in err.params
        assert err.params['reference'] == 'mqtt_3'

        config = Configuration(config_path, 'multi2_', auto_save=False)
        err:CfgError = config.change_device_entity('Dev1', 'ha_api_1.myentity_1', 'ha_api_1', {})
        assert err is None
        assert config.get_device('Dev1')['protocol']['name'] == 'ha_api_1'

    def test_delete_device_error(self, caplog):
            config:Configuration = Configuration(config_path, 'good_', auto_save=False)
            err:CfgError = config.delete_device('MyDev')
            assert err.id == ECfgError.BAD_REFERENCE
            assert 'reference' in err.params
            assert err.params['reference'] == 'MyDev'