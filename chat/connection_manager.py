import typing
from typing import Any
from fastapi import WebSocket
import datetime
import logging

from core.pubsub import redis_pubsub

logger = logging.getLogger(__name__)

class ConnectionManager:
    def __init__(self):
        self.active_connections: typing.Dict[str, WebSocket] = {}
        self._subscriptions: dict[str, list[tuple[str, str]]] = {}

    async def connect(self, websocket:WebSocket, client_id: str) -> bool:
        if client_id in self.active_connections:
            await websocket.accept()
            await websocket.send_json({
                "type":"error",
                "message":"Client ID already taken"
            })
            await websocket.close()
            return False
        await websocket.accept()
        self.active_connections[client_id] = websocket
        subscriptions = []
        try:
            for channel in (f"app:global:{client_id}", "app:global:broadcast"):
                token = await redis_pubsub.subscribe(
                    channel,
                    self._websocket_handler(websocket),
                )
                subscriptions.append((channel, token))
        except Exception:
            self.active_connections.pop(client_id, None)
            for channel, token in subscriptions:
                await redis_pubsub.unsubscribe(channel, token)
            await websocket.close(code=1011)
            raise

        self._subscriptions[client_id] = subscriptions
        return True

    async def disconnect(self, client_id: str):
        self.active_connections.pop(client_id, None)
        for channel, token in self._subscriptions.pop(client_id, []):
            await redis_pubsub.unsubscribe(channel, token)

    async def broadcast_chat(self, message: dict):
        await self._broadcast_local(message)
        await redis_pubsub.publish("app:global:broadcast", message)

    async def broadcast_connection(self, message: str):
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        full_message = f"[{timestamp}] {message}"
        await self._broadcast_local(full_message)
        await redis_pubsub.publish("app:global:broadcast", full_message)

    async def send_personal_message(self, message: dict, client_id: str) -> bool:
        websocket = self.active_connections.get(client_id)
        if websocket is not None:
            await websocket.send_json(message)
        channel = f"app:global:{client_id}"
        await redis_pubsub.publish(channel, message)
        return websocket is not None or await redis_pubsub.has_subscribers(
            channel,
            include_local=False,
        )

    @staticmethod
    def _websocket_handler(websocket: WebSocket):
        async def send(payload: Any) -> None:
            await websocket.send_json(payload)

        return send

    async def _broadcast_local(self, message: dict | str) -> None:
        for connection in tuple(self.active_connections.values()):
            try:
                await connection.send_json(message)
            except Exception:
                logger.exception("Failed to deliver global chat event locally")
