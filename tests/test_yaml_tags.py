import logging, os
import pytest
import yaml
from tests.helpers import *
from yaml_tags import YamlTagsResolver


class TestYamlTags:
    def test_yaml_tags(self, caplog):
        caplog.set_level(logging.INFO)

        # test with a non existing secrets file and no env var defined
        loader:yaml.BaseLoader = YamlTagsResolver.create_yaml_loader(config_path + '/bad.yaml')
        assert loader != None
        configdata = None
        with open(config_path + '/yaml_test.yaml', 'r', encoding='utf-8') as config_file:
            configdata = yaml.load(config_file, yaml.SafeLoader)
        assert configdata == {
                'field1': [
                    'secret1',
                    'secret2',
                    'secret3', 
                    {
                        'field2': {
                            'field3': 'secret4',
                            'field4': 'secret5'
                        }
                    }
                ],
                'field5': 'secret6',
                'field6': 'secret7'
            }

        # test with existing secrets file and env var defined
        os.environ["secret3"] = "test_secret_3"
        os.environ["secret5"] = "test_secret_5"
        os.environ["secret7"] = "test_secret_7"
        loader = YamlTagsResolver.create_yaml_loader(config_path + '/yaml_test_secrets.yaml')
        assert loader != None
        with open(config_path + '/yaml_test.yaml', 'r', encoding='utf-8') as config_file:
            configdata = yaml.load(config_file, yaml.SafeLoader)
        assert configdata == {
                'field1': [
                    'test_secret_1',
                    'test_secret_2',
                    'test_secret_3', 
                    {
                        'field2': {
                            'field3': 'test_secret_4',
                            'field4': 'test_secret_5'
                        }
                    }
                ],
                'field5': 'test_secret_6',
                'field6': 'test_secret_7'
            }
        
        check_no_error(caplog, False)