from logging import Logger
import asyncio

from homeassistant.core import HomeAssistant
from homeassistant import config_entries
from homeassistant.components import mqtt

class MQTTHandler:
    def __init__(self, hass:HomeAssistant, config_entry: config_entries.ConfigEntry, logger:Logger, domain:str):
        self.logger = logger
        self.domain = domain
        self.hass:HomeAssistant = hass
        self.config_entry: config_entries.ConfigEntry = config_entry

    async def clean_climate_topics(self) -> bool:
        return await self.clean_topics("homeassistant/climate")
    
    async def clean_topics(self, base_topic: str) -> bool:
        """Clean all retained topics under the base topic on the MQTT broker."""
        self.logger.debug("%s.clean_topics()", self.domain)

        # Check that MQTT service is available
        if not await mqtt.async_wait_for_mqtt_client(self.hass):
            self.logger.error("The MQTT broker is not available")
            return False

        idle_event = asyncio.Event()
        idle_timer: asyncio.TimerHandle | None = None
        pending_tasks: set[asyncio.Task] = set()
        timeout_seconds = 1.0 # time after last received message, before considering all messages deleted

        def reset_idle_timer() -> None:
            nonlocal idle_timer
            if idle_timer is not None:
                idle_timer.cancel()
            idle_timer = self.hass.loop.call_later(timeout_seconds, idle_event.set)

        async def clear_retained(topic: str) -> None:
            await mqtt.async_publish(self.hass, topic, "", qos=1, retain=True)

        async def message_received(msg: mqtt.ReceiveMessage) -> None:
            """run on every message received on th topic"""
            # ignore our own cleaning payload
            if msg.retain and msg.payload:
                reset_idle_timer()
                task = self.hass.async_create_task(clear_retained(msg.topic))
                pending_tasks.add(task)
                task.add_done_callback(pending_tasks.discard)

        # launch timer
        reset_idle_timer()

        unsubscribe = await mqtt.async_subscribe(
            self.hass, f"{base_topic}/#", message_received, qos=0
        )

        try:
            # 1. Wait that nothing new come during `timeout_seconds`
            await idle_event.wait()
            # 2. Wait that all deletion (qos=1) are confirmed
            if pending_tasks:
                await asyncio.gather(*pending_tasks)
        finally:
            # 3. unsubscribe right away
            if idle_timer is not None:
                idle_timer.cancel()
            unsubscribe()

        self.logger.info("Cleaned all topics under %s", base_topic)
        return True

    async def publish_climate_device_state(self, entity_id:str, old_state, new_state):
        """ Function called when a change is detected on a climate entity in HA
            The goal here is to get the new state of the climate entity and forward it to the heating control GUI via MQTT,
            by publishing the new state on the topic 'homeassistant/climate/my_climate/*'
        """
        hass = self.hass
        if new_state is not None:
            for key in new_state.attributes:
                if (old_state is None) or (not key in old_state.attributes) or (old_state.attributes[key] != new_state.attributes[key]):
                    topic = f"homeassistant/climate/{entity_id}/{key}"
                    # Publish the new attribute on MQTT
                    await mqtt.async_publish(hass, topic, new_state.attributes[key], qos=1, retain=True)
            if (old_state is None) or old_state.state != new_state.state:
                topic = f"homeassistant/climate/{entity_id}/state"
                await mqtt.async_publish(hass, topic, new_state.state, qos=1, retain=True)
            if (old_state is None) or old_state.last_updated != new_state.last_updated:
                topic = f"homeassistant/climate/{entity_id}/last_updated"
                await mqtt.async_publish(hass, topic, new_state.last_updated, qos=1, retain=True)
        else:
            # Entity has been removed, remove topic on MQTT
            discovery_topic = f"homeassistant/climate/{entity_id}"
            # To be tested
            await mqtt.async_publish(hass, discovery_topic, "", qos=1, retain=True)

    async def subscribe_new_setpoint_command(self):
        self.logger.debug("%s.subscribe_new_setpoint_command()",self.domain)

        # Check that MQTT component is available
        if not await mqtt.async_wait_for_mqtt_client(self.hass):
            self.logger.error("The MQTT broker is not available")
            return

        # Subscription (subscribe) to the MQTT topic used by control server to change setpoint
        unsubscribe = await mqtt.async_subscribe(
            self.hass,
            "homeassistant/climate/+/new_setpoint",
            self.__on_mqtt_message_received,
        )
        self.config_entry.async_on_unload(unsubscribe)

    async def __on_mqtt_message_received(self, msg):
        """ Process the received MQTT message.
            Function called when an MQTT message is received on the topic.
            The goal here is to get a setpoint change request from the heating control GUI and forward it to the corresponding climate entity in HA, 
            by calling the HA service 'climate.set_temperature'
        """
        payload = msg.payload
        topic = msg.topic
        
        # Extract the climate name from the topic
        parts = topic.split('/')
        if len(parts) >= 3:
            entity_name = parts[2]
            target_entity_id = f"climate.{entity_name}"

            try:
                temperature = float(payload)
                self.logger.debug(
                    "Received MQTT setpoint for %s : %s°C", target_entity_id, temperature
                )

                # Call the climate.set_temperature service directly in Python
                await self.hass.services.async_call(
                    domain="climate",
                    service="set_temperature",
                    service_data={
                        "entity_id": target_entity_id,
                        "temperature": temperature,
                        "hvac_mode": "heat",
                    },
                    blocking=True,
                )
            except ValueError:
                self.logger.error("Invalid temperature payload : %s", payload)

