## v1.5.1 (2027-01-01) : MAJOR UPDATE
- added features :
	- Multi MQTT brokers routing
	- New protocol interface for Home Assistant local API :
		- The server uses local API to connect with HA climate devices
		- If heating controle server is run within HA, then
		  MQTT is no longer needed for communication between heating control server and HA
- changes in configuration yaml file :
	- renamed 'last_updated_subtopic' to 'on_last_updated_subtopic' in devices mqtt params
- added optional 'cid' in request/response messages between the heating server and remote clients
- added thread lock in controller to protect self.devices
- bug fix : missing update to flutter after device renaming
- HA integration :
	- completly rewritten
	- MQTT functions moved to mqtt_handler.py
	- added 2 options in config flow :
		- 'mqtt_relay'    (default=false) : if true, HA devices are exposed to mqtt
		- 'enable_server' (default=true)  : if true, heating control server is enabled
	- added icons
	- bug fixed :
		- reload integration from HA GUI failed
		- settings button failed to show up
		- cleanup missing on HA instance shutdown

## v1.4.0 (2026-12-15) :
- Changed primary key for devices dictionaries in all classes
- fixed devices availability management (autodiscover and autoremove)
- bug fix : devices list was not updated on server start

## v1.3.3 (2026-10-25) :
- HA_integration : Removed need to alter HA configuration.yaml and automations.yaml
  . updated __init__.py to publish changes in climate entities to mqtt
  . updated install.py

## v1.3.2 (2026-01-10) :
- switched to V2 callback api in mqttclient
- minor bug fix in scheduler
- updated tests

## v1.3.1 (2025-12-22) :
- important bug fix : setting a newly created schedule as active schedule was leading to a scheduler crash

## v1.3.0 (2025-04-28) :
- enhancements in tests (87% coverage):
  - added global tests
  - added pytest coverage
  - added scheduler tests (for schedule inheritance)
- improved error detection in commands
- bug fix : server can now stop correctly on keyboard interrupt event
- bug fix in scheduler for inheritance handling
- few other bugs fix
 
## v1.2.0 (2025-01-28) :
- history.txt renamed to CHANGELOG.md
- Added schedule inheritance management : a schedule may now inherits from another schedule
- Changes in configuration file format :
	- format version is now 7
	- added 'parent_schedule' field to scheduler/schedules
	- added new command 'set_schedule_properties' to remote_control/receive_topic
- new format for is_alive command
- mqtt_remote_client : format of incoming commands is now checked to avoid crash in case of malformed messages

## v1.1.0 (2025-01-08) :
- Changes in configuration file format :
	- moved 'manual_mode_reset_event' field to '/Scheduler/settings/' so that any remote client can read its value
	- Added new 'set_scheduler_settings' command in remote_control so that any remote client can change settings
- 'manual_mode_reset_event' setting is now handled by the scheduler
- Added some tests using pytest

## v1.0.0 (2023-12-11) :
- Changes in configuration file format :
	- added "add_device", "delete_device", "set_device_entity" to remote api
	- added "on_entities" notification to remote api

## v0.9.5 (2023-11-23) :
- Changes in configuration file format :
	- added timeslots for odd and even weeks in schedule items
	- added last_updated_subtopic in settings/auto_discovery to avoid the detection of an old device

## V0.9.4 (2023-11-19) :
- Changes in configuration file format and interface API with remote clients :
	- Added is_alive message
	- Added min/max temperatures for each device
- bug fix : error in scheduler after a device name change
- state topics for old devices are now automatically cleaned up
- default configuration updated
- custom integration now appears in home assistant and can be installed/uninstalled/stopped/started from GUI

## V0.9.3 (2023-02-18) :
- New mqtt interface definition for remote app
  -> flutter app version must be >= 0.3.0
- New configuration file format
  -> format version updated to 3
- HA install script improved and fully tested

## V0.9.2 (2023-02-11) :
- Added auto install script (for Home Assistant)

## V0.9.1 (2023-02-08) :
- Added auto discover feature (to automatically add exposed devices into configuration file)
  - Configuration file format has changed ("devices" and "settings" sections)
  - Update of client app is needed to maintain compatibility
- Improvements in configuration file error detection (missing file, parsing error)