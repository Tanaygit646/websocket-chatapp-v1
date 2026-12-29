import datetime
import logging
from uuid import uuid4

from fastapi import WebSocket

from core.pubsub import redis_pubsub
from core.redis import get_redis

logger = logging.getLogger(__name__)


class RoomManager:
    MEMBERSHIP_PREFIX = "rooms:"

    def __init__(self) -> None:
        self.rooms: dict[str, dict[str, tuple[str, WebSocket]]] = {}
        self._subscriptions: dict[WebSocket, tuple[str, str]] = {}

    def _members_key(self, room: str) -> str:
        return f"{self.MEMBERSHIP_PREFIX}{room}:members"

    def _connections_key(self, room: str, client_id: str) -> str:
        return f"{self.MEMBERSHIP_PREFIX}{room}:user:{client_id}:connections"

    def _channel(self, room: str) -> str:
        return f"app:room:{room}"

    async def join_room(
        self,
        room: str,
        client_id: str,
        websocket: WebSocket,
    ) -> bool:
        connection_id = str(uuid4())
        channel = self._channel(room)
        token = await redis_pubsub.subscribe(
            channel,
            self._websocket_handler(websocket),
        )
        try:
            await get_redis().eval(
                """
                redis.call('SADD', KEYS[1], ARGV[1])
                redis.call('SADD', KEYS[2], ARGV[2])
                return 1
                """,
                2,
                self._members_key(room),
                self._connections_key(room, client_id),
                client_id,
                connection_id,
            )
        except Exception:
            await redis_pubsub.unsubscribe(channel, token)
            raise

        self.rooms.setdefault(room, {})[connection_id] = (client_id, websocket)
        self._subscriptions[websocket] = (channel, token)
        return True

    async def leave_room(
        self,
        room: str,
        client_id: str,
        websocket: WebSocket,
    ) -> None:
        room_connections = self.rooms.get(room)
        if room_connections is None:
            return

        connection_id = next(
            (
                connection_id
                for connection_id, (member, connection) in room_connections.items()
                if member == client_id and connection is websocket
            ),
            None,
        )
        if connection_id is None:
            return

        room_connections.pop(connection_id)
        if not room_connections:
            self.rooms.pop(room, None)

        try:
            await get_redis().eval(
                """
                redis.call('SREM', KEYS[2], ARGV[2])
                if redis.call('SCARD', KEYS[2]) == 0 then
                    redis.call('SREM', KEYS[1], ARGV[1])
                    redis.call('DEL', KEYS[2])
                end
                return 1
                """,
                2,
                self._members_key(room),
                self._connections_key(room, client_id),
                client_id,
                connection_id,
            )
        finally:
            subscription = self._subscriptions.pop(websocket, None)
            if subscription is not None:
                await redis_pubsub.unsubscribe(*subscription)

    async def list_members(self, room: str) -> list[str]:
        members = await get_redis().smembers(self._members_key(room))
        return sorted(members)

    async def is_member(self, room: str, client_id: str) -> bool:
        return bool(await get_redis().sismember(self._members_key(room), client_id))

    async def broadcast_room(self, room: str, message: dict) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        message["timestamp"] = timestamp

        for client_id, connection in tuple(self.rooms.get(room, {}).values()):
            try:
                await connection.send_json(message)
            except Exception:
                logger.exception("Failed to deliver room event to %s", client_id)
                await self.leave_room(room, client_id, connection)

        await redis_pubsub.publish(self._channel(room), message)

    @staticmethod
    def _websocket_handler(websocket: WebSocket):
        async def send(payload: dict) -> None:
            await websocket.send_json(payload)

        return send
