import logging
import os
import pytest
import inspect


config_path = './tests/config'

def check_no_error(caplog:pytest.LogCaptureFixture, check_non_empty_logs:bool):
    assert check_non_empty_logs==False or len(caplog.records) > 0
    for record in caplog.records:
        assert record.levelname != "ERROR"

def find_first_error(caplog:pytest.LogCaptureFixture) -> logging.LogRecord:
    for record in caplog.records:
        if record.levelname == "ERROR":
            return record
        
def remove_file(path: str):
    if os.path.exists(path):
        os.remove(path)

def replace_methods(targetclass, srcclass, include_std = True):
    for name, member in inspect.getmembers(srcclass):
        if not include_std and name.startswith("__") and name.endswith("__"):
            continue

        valeur_brute = inspect.getattr_static(srcclass, name)
        if isinstance(valeur_brute, (staticmethod, classmethod)):
            setattr(targetclass, name, valeur_brute)
        elif inspect.isfunction(member):
            setattr(targetclass, name, member)