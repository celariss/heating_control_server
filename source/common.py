__author__      = "Jérôme Cuq"

import datetime as dt
import logging


def get_missing_mandatories(dico:dict, keys_list:list) -> list:
    """ each key in list can be either :
        - a tuple (key:str, noneAllowed:bool) : the key must exists, noneAllowed indicates if None is allowed has given key value
        - a mandatory key name : the key must exists and have a actual value (not None)
    """
    result = []
    for item in keys_list:
        if isinstance(item,tuple):
            key = item[0]
            noneAllowed = item[1]
        else:
            key = item
            noneAllowed = False
        if (not key in dico) or (noneAllowed==False and dico[key]==None):
            result.append(key)
    return result

def clean_name_string(name:str) -> str:
    return name.strip(' \t"\'')

def is_int_in_range(value:int, min:int=None, max:int=None) -> bool:
    if (min != None) and (min>value): return False
    if (max != None) and (max<value): return False
    return True

def toFloat(element: any, logger:logging.Logger, error_prefix:str='', default:any=None, empty_allowed:bool=False) -> float:
    if not element is None:
        if isinstance(element,float):
            return element
        if empty_allowed and (element == '' or element == None):
            return default
        try:
            return float(element)
        except ValueError:
            pass
    logger.error(error_prefix+"a float was expected, got '"+str(element)+"'")
    return default

def toInt(element: any, logger:logging.Logger, error_prefix:str='', default:any=None, min:int=None, max:int=None) -> int:
    result:int = None
    if not element is None:
        if isinstance(element,int):
            result = element
        try:
            result = int(element)
        except ValueError:
            pass
    if result!=None:
        if is_int_in_range(result, min, max):
            return result
    logger.error(error_prefix+"an integer in range ["+str(min)+","+str(max)+"] was expected, got '"+str(element)+"'")
    return default

def str2datetime(str_value:str, default:dt.datetime=None) -> dt.datetime:
    try:
        return dt.datetime.fromisoformat(str_value)
    except ValueError:
        pass
    return default

# set the value of the key='name' item. If the value is null, the 'name' key is removed
def set_dico_value(dico:dict, name:str, value, nullvalues:list = [None, '']):
    if value in nullvalues:
        if name in dico:
            dico.pop(name)
    else:
        dico[name] = value