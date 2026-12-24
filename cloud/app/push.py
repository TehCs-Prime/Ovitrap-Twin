"""Sends commands to a trap at once over MQTT, instead of waiting for its next reading."""
import logging
from pathlib import Path

from paho.mqtt import publish

BROKER_CA = Path(__file__).with_name("broker_ca.pem")  # public: it proves that this is our broker
log = logging.getLogger("uvicorn.error")


def push(settings, device_id, reply):
    """If this fails nothing is lost: the same commands go out with the reply to the next reading."""
    login = {"username": settings.mqtt_user, "password": settings.mqtt_password}
    try:
        publish.single(f"ovitrap/{device_id}/commands", reply.model_dump_json(exclude_none=True),
                       qos=1, hostname=settings.mqtt_host, port=settings.mqtt_port,
                       tls={"ca_certs": str(BROKER_CA)} if settings.mqtt_port == 8883 else None,
                       auth=login if settings.mqtt_user else None)
    except Exception as error:  # broker down, wrong address and so on
        log.warning("Could not push commands to %s: %s", device_id, error)
