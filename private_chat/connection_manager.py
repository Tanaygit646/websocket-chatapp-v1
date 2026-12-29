from fastapi import WebSocket

from core.pubsub import redis_pubsub
import logging

logger = logging.getLogger(__name__)


class PrivateConnectionManager:
    def __init__(self):
        self.active_connections: dict[int, set[WebSocket]] = {}
        self._subscriptions: dict[WebSocket, tuple[str, str]] = {}

    async def connect(self, user_id: int, websocket: WebSocket):
        await websocket.accept()
        channel = f"app:private:{user_id}"
        try:
            token = await redis_pubsub.subscribe(
                channel,
                self._websocket_handler(websocket),
            )
        except Exception:
            await websocket.close(code=1011)
            raise

        self.active_connections.setdefault(user_id, set()).add(websocket)
        self._subscriptions[websocket] = (channel, token)

    async def disconnect(self, user_id: int, websocket: WebSocket):
        connections = self.active_connections.get(user_id)
        if connections is not None:
            connections.discard(websocket)
            if not connections:
                self.active_connections.pop(user_id, None)

        subscription = self._subscriptions.pop(websocket, None)
        if subscription is not None:
            await redis_pubsub.unsubscribe(*subscription)

    async def send_personal_message(
        self,
        user_id: int,
        message: dict
    ) -> bool:
        connections = tuple(self.active_connections.get(user_id, ()))
        delivered = False

        for websocket in connections:
            try:
                await websocket.send_json(message)
                delivered = True
            except Exception:
                logger.exception(
                    "WebSocket delivery failed for user %s",
                    user_id,
                )
                await self.disconnect(user_id, websocket)

        channel = f"app:private:{user_id}"
        await redis_pubsub.publish(channel, message)
        return delivered or await redis_pubsub.has_subscribers(
            channel,
            include_local=False,
        )

    @staticmethod
    def _websocket_handler(websocket: WebSocket):
        async def send(payload: dict) -> None:
            await websocket.send_json(payload)

        return send


private_connection_manager = PrivateConnectionManager()