"""FastAPI app: wires storage, ingest, alerts, MQTT and the API together.

Run from the backend/ folder:   uvicorn app.main:app --reload
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .alerts import AlertEngine
from .api import router
from .config import Settings
from .db import Database
from .ingest import Ingestor
from .mqtt_client import MqttIngest
from .notifiers import AlertNotifier, ConsoleNotifier
from .ws import ConnectionManager

log = logging.getLogger("ebg")


def _setup_logging() -> None:
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)


def create_app(settings: Settings | None = None, notifier: AlertNotifier | None = None) -> FastAPI:
    settings = settings or Settings()
    _setup_logging()
    if settings.secret_key == "change-me":
        log.warning("SECRET_KEY is the default - set your own in backend/.env")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        loop = asyncio.get_running_loop()
        db = Database(settings.resolve(settings.db_path))
        ws = ConnectionManager()
        alerts = AlertEngine(notifier or ConsoleNotifier(log_path=settings.resolve(settings.alerts_log_path)),
                             dedup_s=settings.alert_dedup_s, offline_timeout_s=settings.offline_timeout_s)

        def publish(device_id: str, message: dict) -> None:
            # Called from the MQTT thread -> hand the send over to the server's event loop.
            asyncio.run_coroutine_threadsafe(ws.broadcast(device_id, message), loop)

        ingestor = Ingestor(db, settings.secret_key, settings.mqtt_topic_prefix,
                            settings.history_interval_s, alerts=alerts, publish=publish)
        app.state.settings, app.state.db, app.state.ws = settings, db, ws
        app.state.alerts, app.state.ingestor = alerts, ingestor

        async def offline_watchdog():
            while True:
                await asyncio.sleep(1)
                alerts.check_offline()

        watchdog = asyncio.create_task(offline_watchdog())
        mqtt = None
        if settings.mqtt_enabled:
            mqtt = MqttIngest(settings.mqtt_host, settings.mqtt_port, settings.mqtt_topic_prefix, ingestor)
            mqtt.start()
        try:
            yield
        finally:
            watchdog.cancel()
            if mqtt:
                mqtt.stop()
            db.close()

    app = FastAPI(title="Engine Bay Guardian API",
                  description="Evidence log, live status and alerts for the Engine Bay Guardian ESP32.",
                  version="0.3.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware,
                       allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
                       allow_methods=["GET"], allow_headers=["*"])
    app.include_router(router)
    return app


app = create_app()
