"""Keeps track of open WebSocket connections per device and pushes messages to them."""
from collections import defaultdict

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self.clients: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, device_id: str, ws: WebSocket) -> None:
        self.clients[device_id].add(ws)  # register before accept, so no message is missed
        await ws.accept()

    def disconnect(self, device_id: str, ws: WebSocket) -> None:
        self.clients[device_id].discard(ws)

    async def broadcast(self, device_id: str, message: dict) -> None:
        for ws in list(self.clients.get(device_id, ())):
            try:
                await ws.send_json(message)
            except Exception:  # client went away
                self.disconnect(device_id, ws)
