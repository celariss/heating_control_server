import logging
import os
import pytest
import inspect


config_path = './tests/config'

# Compare dictionnaries ignoring items order 
def cmp_dico(dico1:dict, dico2:dict) -> bool:
    if len(dico1) != len(dico2): return False
    for elem in dico1:
        if not elem in dico2:
            return False
        if dico1[elem] != dico2[elem]:
            return False
    return True

def cmp_list(list1:list, list2:list) -> bool:
    if len(list1) != len(list2): return False
    for elem in list1:
        if not elem in list2:
            return False
    return True

def check_no_error(caplog:pytest.LogCaptureFixture, check_non_empty_logs:bool):
    assert check_non_empty_logs==False or len(caplog.records) > 0
    for record in caplog.records:
        assert record.levelname != "ERROR", record.exc_text

def find_first_error(caplog:pytest.LogCaptureFixture) -> logging.LogRecord:
    for record in caplog.records:
        if record.levelname == "ERROR":
            return record
        
def remove_file(path: str):
    if os.path.exists(path):
        os.remove(path)

def replace_methods(targetclass, srcclass, include_std = True, include_private = False):
    for name, member in inspect.getmembers(srcclass):
        if not include_std and name.startswith("__") and name.endswith("__"):
            continue
        if not include_private and name.startswith("__") and not name.endswith("__"):
            continue

        raw_value = inspect.getattr_static(srcclass, name)
        if isinstance(raw_value, (staticmethod, classmethod)):
            setattr(targetclass, name, raw_value)
        elif inspect.isfunction(member):
            setattr(targetclass, name, member)