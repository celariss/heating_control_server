__author__      = "Jérôme Cuq"

from datetime import datetime, timedelta
import logging

from thread_base import ThreadBase


class PendingCommand:
    def __init__(self, entity:str, devname:str, command:str, maxrepeat:int, callback:callable[..., None], args:list):
        self.devname:str = devname
        self.entity = entity
        self.command = command
        self.callback:callable[..., None] = callback
        self.args:list = args
        self.maxRepeat:int = maxrepeat
        self.repeatTime:datetime = datetime.now()

class CommandRepeater:
    def __init__(self, repeatDelay_sec:int, thread_period_sec:int = 10):
        self.logger: logging.Logger = logging.getLogger('hcs.repeater')
        self.logger.info('Starting command repeater : repeatDelay = '+str(repeatDelay_sec)+' sec')
        self.commands:dict[str,PendingCommand] = {}
        self.repeatDelay:timedelta = timedelta(seconds=repeatDelay_sec)
        self.thread_period_sec:int = thread_period_sec
        self.repeat_thread: ThreadBase = ThreadBase()
        self.repeat_thread.start(self.__repeat_thread)

    def stop(self):
        self.logger.info('Stopping command repeater')
        self.repeat_thread.stop()
        self.logger.info('Command repeater has stopped')
    
    # Add or replace repeat command
    def setCommand(self, entity:str, devname:str, command:str, maxrepeat:int, callback:callable[..., None], *args):
        """ Add or update a repeat command for a specified device
            maxrepeat: if -1, then the command is repeated until explicitly removed """
        with self.repeat_thread.lock:
            cmdId:str = CommandRepeater.__get_cmd_id(entity,command)
            self.logger.debug(f"Adding repeat command for <{cmdId}>, device {devname}")
            self.commands[cmdId] = PendingCommand(entity, devname, command, maxrepeat, callback, args)

    def getCommand(self, entity:str, command:str) -> PendingCommand|None:
        with self.repeat_thread.lock:
            cmdId:str = CommandRepeater.__get_cmd_id(entity,command)
            if cmdId in self.commands:
                return self.commands[cmdId]
        return None

    def removeCommand(self, entity:str, command:str) -> bool:
        """ Remove a repeat command if actually in repeater """
        with self.repeat_thread.lock:
            cmdId:str = CommandRepeater.__get_cmd_id(entity,command)
            if cmdId in self.commands:
                self.logger.debug(f"Removing repeat command for <{cmdId}>, device {self.commands[cmdId].devname}")
                self.commands.pop(cmdId)
                return True
        return False

    def removeAllCommands(self, entity:str):
        to_delete:list = []
        with self.repeat_thread.lock:
            for cmdId in self.commands:
                if self.commands[cmdId].entity == entity:
                    to_delete.append(cmdId)
            for cmdId in to_delete:
                self.logger.debug(f"Removing repeat command for <{cmdId}>, device {self.commands[cmdId].devname}")
                self.commands.pop(cmdId)

    def setDeviceNameInCommands(self, old_name:str, new_name:str):
        """ Rename the device in all commands for this device.
            For logging purpose only as device name is only used for logging """
        to_rename:list = []
        with self.repeat_thread.lock:
            for cmdId in self.commands:
                if self.commands[cmdId].devname == old_name:
                    self.logger.debug(f"Renaming device in repeat command <{cmdId}> :  {self.commands[cmdId].devname} => {new_name}")
                    self.commands[cmdId].devname = new_name

    def repeatCommands(self):
        """ Repeat all commands that have reached their timeout (repeat time) """
        #self.logger.debug("repeatCommands()")        
        repeatList:list[PendingCommand] = []
        with self.repeat_thread.lock:
            now:datetime = datetime.now()
            for cmdId in self.commands:
                cmd:PendingCommand = self.commands[cmdId]
                actualDuration:timedelta = now-cmd.repeatTime
                if actualDuration>=self.repeatDelay:
                    repeatList.append(cmd)

        for cmd in repeatList:
            cmdId:str = CommandRepeater.__get_cmd_id(cmd.entity, cmd.command)
            logargs:str = ''
            for idx in range(len(cmd.args)):
                logargs += f"{', ' if idx>0 else ''}[{idx}]=({str(cmd.args[idx])})"
            self.logger.warning(f"Repeat <{cmdId}> command after {actualDuration.seconds} sec -> device:'{cmd.devname}', command:'{cmd.command}', args:'{logargs}'")
            try:
                cmd.callback(*cmd.args)
            except Exception as e:
                self.logger.error(f"Exception during repeat call of <{cmdId}>: "+str(e))
            cmd.repeatTime = datetime.now()
            if cmd.maxRepeat > 0: cmd.maxRepeat = cmd.maxRepeat - 1
            if cmd.maxRepeat == 0:
                self.logger.info(f"command <{cmdId}> has reached max-repeat for '{cmd.devname}'")
                self.removeCommand(cmd.entity, cmd.command)


    # Thread that trigger the repeatition of commands after delay
    def __repeat_thread(self):
        self.logger.info('Command repeater thread started')
        while self.repeat_thread.wait(self.thread_period_sec):
            self.repeatCommands()
        self.logger.info('Command repeater thread has stopped')

    def __get_cmd_id(device:str, command:str) -> str:
        return command + '-' + device