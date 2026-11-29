"""MQTT subscriber: receives messages from the broker and hands them to the Ingestor.

paho-mqtt runs its network loop in its own background thread (loop_start),
reconnecting automatically if the broker connection drops.
"""
import logging
import secrets

import paho.mqtt.client as mqtt

from .ingest import Ingestor

log = logging.getLogger("ebg.mqtt")


class MqttIngest:
    def __init__(self, host: str, port: int, prefix: str, ingestor: Ingestor):
        self.host, self.port, self.prefix = host, port, prefix
        self.ingestor = ingestor
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"ebg-backend-{secrets.token_hex(4)}")
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT connect refused: %s", reason_code)
            return
        topics = [f"{self.prefix}/+/{kind}" for kind in ("status", "event", "online")]
        for t in topics:
            client.subscribe(t, qos=1)
        log.info("Connected to %s:%s, subscribed to %s", self.host, self.port, ", ".join(topics))

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        log.warning("MQTT disconnected (%s); paho will reconnect", reason_code)

    def _on_message(self, client, userdata, msg):
        self.ingestor.handle(msg.topic, msg.payload)  # handle() never raises

    def start(self) -> None:
        log.info("Connecting to MQTT broker %s:%s ...", self.host, self.port)
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.disconnect()
        self.client.loop_stop()
