import logging
import pytest
from tests.helpers import *

from controller import Controller

class TestController:
    def test_init_controller(self, caplog):
        caplog.set_level(logging.INFO)
        controller = Controller(config_path, 'minimal_')
        controller.start()
        controller.stop()
        check_no_error(caplog, True)

    def test_controller_logger(self):
        controller = Controller(config_path, 'testlog_')
        controller.start()
        controller.stop()