"""All settings, read from backend/.env (or environment variables).

pydantic-settings matches each field to an env var with the same name
(case-insensitive), e.g. SECRET_KEY -> secret_key.
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # MQTT broker the ESP32 publishes to
    mqtt_enabled: bool = True
    mqtt_host: str = "broker.hivemq.com"
    mqtt_port: int = 1883
    mqtt_topic_prefix: str = "ebg"

    # Key for the evidence-log HMAC. Keep it secret, never commit it.
    secret_key: str = "change-me"

    # Files (relative paths are relative to the backend/ folder)
    db_path: str = "ebg.db"
    alerts_log_path: str = "alerts.log"

    # Timings (seconds)
    offline_timeout_s: float = 15.0
    alert_dedup_s: float = 60.0
    history_interval_s: float = 10.0

    def resolve(self, path: str) -> str:
        p = Path(path)
        return str(p if p.is_absolute() else BACKEND_DIR / p)
