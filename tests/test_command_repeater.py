import threading
import time
import logging
import pytest
from tests.helpers import *

from command_repeater import CommandRepeater

class TestCommandRepeater:
    def callback(self, context):
        self.call_list.append(context)
    
    def test_init_repeater(self, caplog):
        caplog.set_level(logging.INFO)
        repeater = CommandRepeater(0.1, 0.15)
        repeater.stop()
        check_no_error(caplog, True)

    def test_set_commands(self, caplog):
        caplog.set_level(logging.INFO)
        self.call_list:list = []
        repeater:CommandRepeater = CommandRepeater(0.05, 0.1)
        
        repeater.setCommand('entity#1', 'dev#1', 'setpoint', 1, self.callback, 'test#1')
        repeater.setCommand('entity#2', 'dev#2', 'setpoint', 1, self.callback, 'test#2')
        assert not repeater.getCommand('entity', 'setpoint')
        assert not repeater.getCommand('entity#1', 'setpoint_')
        assert repeater.getCommand('entity#1', 'setpoint')
        assert repeater.getCommand('entity#2', 'setpoint')

        time.sleep(0.12)
        assert len(self.call_list) == 2
        assert 'test#1' in self.call_list
        assert 'test#2' in self.call_list

        repeater.stop()
        check_no_error(caplog, True)

    def test_remove_command(self, caplog):
        caplog.set_level(logging.INFO)
        self.call_list:list = []
        repeater:CommandRepeater = CommandRepeater(1, 1)
        repeater.setCommand('entity#1', 'dev#1', 'setpoint', 1, self.callback, 'test#1')
        repeater.setCommand('entity#2', 'dev#2', 'setpoint', 1, self.callback, 'test#2')
        assert not repeater.removeCommand('entity#1', 'setpoint_')
        assert repeater.getCommand('entity#1', 'setpoint')

        assert repeater.removeCommand('entity#1', 'setpoint')
        assert not repeater.removeCommand('entity#1', 'setpoint')
        assert not repeater.getCommand('entity#1', 'setpoint')

        repeater.setCommand('entity#1', 'dev#1', 'new_cmd', 1, self.callback, 'test#1')
        assert repeater.removeCommand('entity#1', 'new_cmd')
        
        repeater.removeAllCommands('entity#1')
        repeater.removeAllCommands('entity#2')
        assert len(repeater.commands) == 0

        repeater.stop()
        check_no_error(caplog, True)

    def test_change_devname(self):
        repeater:CommandRepeater = CommandRepeater(1, 1)
        repeater.setCommand('entity#2', 'dev#2', 'setpoint', 1, self.callback, 'test#2')
        repeater.setCommand('entity#1', 'dev#1', 'setpoint', 1, self.callback, 'test#1')
        repeater.setCommand('entity#2', 'dev#2', 'new_cmd', 1, self.callback, 'test#3')
        repeater.setDeviceNameInCommands('dev#2', 'DEVICE')
        assert len(repeater.commands) == 3
        for cmd in repeater.commands.values():
            assert cmd.devname in ['dev#1', 'DEVICE']

        repeater.stop()