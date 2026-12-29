import asyncio
import logging
import time
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from core.pubsub import redis_pubsub
from core.redis import get_redis
from .schemas import RandomMessage

logger = logging.getLogger(__name__)


class RandomMatchManager:
    CONNECTION_TTL = 75
    MATCH_TTL = 3600
    HEARTBEAT_INTERVAL = 20
    KEY_PREFIX = "random:"

    MATCH_SCRIPT = """
    local waiting_key = KEYS[1]
    local user_key = KEYS[2]
    local connection_key = KEYS[3]
    local match_key = KEYS[4]
    local connection_id = ARGV[1]
    local user_id = ARGV[2]
    local username = ARGV[3]
    local now = tonumber(ARGV[4])
    local connection_ttl = tonumber(ARGV[5])
    local match_ttl = tonumber(ARGV[6])
    local mode = ARGV[7]
    local prefix = ARGV[8]
    local old_partner = ''
    local old_partner_user = ''
    local old_partner_username = ''

    if mode == 'connect' then
        local existing = redis.call('GET', user_key)
        if existing and existing ~= connection_id then
            return {'duplicate'}
        end
        redis.call('SET', user_key, connection_id, 'EX', connection_ttl)
        redis.call('HSET', connection_key, 'user_id', user_id, 'username', username)
    elseif redis.call('GET', user_key) ~= connection_id then
        return {'expired'}
    else
        local previous_partner = redis.call('HGET', match_key, 'partner_connection_id')
        if previous_partner then
            old_partner = previous_partner
            old_partner_user = redis.call('HGET', match_key, 'partner_user_id') or ''
            old_partner_username = redis.call('HGET', match_key, 'partner_username') or ''
            local previous_key = prefix .. 'match:' .. previous_partner
            if redis.call('HGET', previous_key, 'partner_connection_id') == connection_id then
                redis.call('DEL', previous_key)
            end
            redis.call('DEL', match_key)
        end
    end

    redis.call('EXPIRE', user_key, connection_ttl)
    redis.call('EXPIRE', connection_key, connection_ttl)
    redis.call('ZREM', waiting_key, connection_id)

    while true do
        local candidate_data = redis.call('ZRANGE', waiting_key, 0, 0)
        if #candidate_data == 0 then
            break
        end
        local candidate = candidate_data[1]
        local candidate_key = prefix .. 'connection:' .. candidate
        local candidate_match = prefix .. 'match:' .. candidate
        local candidate_user = redis.call('HGET', candidate_key, 'user_id')
        local owner = false
        if candidate_user then
            owner = redis.call('GET', prefix .. 'user:' .. candidate_user)
        end

        if not candidate_user or owner ~= candidate or redis.call('EXISTS', candidate_match) == 1 then
            redis.call('ZREM', waiting_key, candidate)
        elseif candidate_user ~= user_id then
            local candidate_username = redis.call('HGET', candidate_key, 'username') or 'Stranger'
            redis.call('ZREM', waiting_key, candidate)
            redis.call('HSET', match_key,
                'partner_connection_id', candidate,
                'partner_user_id', candidate_user,
                'partner_username', candidate_username,
                'username', username)
            redis.call('HSET', candidate_match,
                'partner_connection_id', connection_id,
                'partner_user_id', user_id,
                'partner_username', username,
                'username', candidate_username)
            redis.call('EXPIRE', match_key, match_ttl)
            redis.call('EXPIRE', candidate_match, match_ttl)
            return {'matched', candidate, candidate_user, candidate_username,
                old_partner, old_partner_user, old_partner_username}
        else
            redis.call('ZREM', waiting_key, candidate)
        end
    end

    redis.call('ZADD', waiting_key, now, connection_id)
    redis.call('EXPIRE', waiting_key, connection_ttl * 2)
    return {'waiting', '', '', '', old_partner, old_partner_user, old_partner_username}
    """

    DISCONNECT_SCRIPT = """
    local waiting_key = KEYS[1]
    local user_key = KEYS[2]
    local connection_key = KEYS[3]
    local match_key = KEYS[4]
    local connection_id = ARGV[1]
    local prefix = ARGV[2]
    local partner = redis.call('HGET', match_key, 'partner_connection_id') or ''
    local partner_user = redis.call('HGET', match_key, 'partner_user_id') or ''
    local partner_username = redis.call('HGET', match_key, 'partner_username') or ''

    redis.call('ZREM', waiting_key, connection_id)
    if redis.call('GET', user_key) == connection_id then
        redis.call('DEL', user_key)
    end
    if partner ~= '' then
        local partner_key = prefix .. 'match:' .. partner
        if redis.call('HGET', partner_key, 'partner_connection_id') == connection_id then
            redis.call('DEL', partner_key)
        end
    end
    redis.call('DEL', connection_key, match_key)
    return {partner, partner_user, partner_username}
    """

    HEARTBEAT_SCRIPT = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then
    return 0
end

redis.call('EXPIRE', KEYS[1], ARGV[2])
redis.call('EXPIRE', KEYS[2], ARGV[2])

if redis.call('EXISTS', KEYS[3]) == 1 then
    redis.call('EXPIRE', KEYS[3], ARGV[3])
end

if redis.call('ZSCORE', KEYS[4], ARGV[1]) then
    redis.call('EXPIRE', KEYS[4], tonumber(ARGV[2]) * 2)
end

return 1
"""

    def __init__(self) -> None:
        self.connections: dict[int, WebSocket] = {}
        self.connection_ids: dict[int, str] = {}
        self.usernames: dict[int, str] = {}
        self._subscriptions: dict[int, list[tuple[str, str]]] = {}
        self._heartbeat_tasks: dict[int, asyncio.Task[None]] = {}

    def _channel(self, connection_id: str) -> str:
        return f"app:random:connection:{connection_id}"

    def _user_channel(self, user_id: int) -> str:
        return f"app:random:user:{user_id}"

    async def connect_and_match(
        self,
        websocket: WebSocket,
        user_id: int,
        username: str,
    ) -> bool:
        await websocket.accept()
        if user_id in self.connections:
            await websocket.send_json({
                "type": "error",
                "message": "You already have an active random chat connection.",
            })
            await websocket.close()
            return False

        connection_id = str(uuid4())
        self.connections[user_id] = websocket
        self.connection_ids[user_id] = connection_id
        self.usernames[user_id] = username
        self._subscriptions[user_id] = []
        try:
            for channel in (
                self._channel(connection_id),
                self._user_channel(user_id),
            ):
                token = await redis_pubsub.subscribe(
                    channel,
                    self._websocket_handler(websocket),
                )
                self._subscriptions[user_id].append((channel, token))
        except Exception:
            await self._cleanup_local(user_id, websocket)
            await websocket.close(code=1011)
            raise

        try:
            result = await self._match(user_id, username, connection_id, "connect")
        except Exception:
            await self._cleanup_local(user_id, websocket)
            await websocket.close(code=1011)
            raise
        if result[0] == "duplicate":
            await self._cleanup_local(user_id, websocket)
            await websocket.send_json({
                "type": "error",
                "message": "You already have an active random chat connection.",
            })
            await websocket.close()
            return False
        if result[0] not in {"waiting", "matched"}:
            await self._cleanup_local(user_id, websocket)
            raise RuntimeError(f"Could not register random-chat connection: {result[0]}")

        self._heartbeat_tasks[user_id] = asyncio.create_task(
            self._heartbeat(user_id, connection_id),
            name=f"random-chat-heartbeat:{connection_id}",
        )
        await self._handle_match_result(
            user_id,
            username,
            connection_id,
            result,
            notify_waiting=True,
        )
        return True

    async def next_stranger(self, user_id: int) -> None:
        connection_id = self.connection_ids.get(user_id)
        username = self.usernames.get(user_id)
        if connection_id is None or username is None:
            return

        result = await self._match(user_id, username, connection_id, "next")
        if result[0] not in {"waiting", "matched"}:
            logger.warning(
                "Could not move user %s to the next random match: %s",
                user_id,
                result[0],
            )
            return

        await self._handle_match_result(
            user_id,
            username,
            connection_id,
            result,
            notify_waiting=True,
        )

    async def relay(self, user_id: int, message: RandomMessage) -> None:
        connection_id = self.connection_ids.get(user_id)
        if connection_id is None:
            return

        match = await get_redis().hgetall(f"{self.KEY_PREFIX}match:{connection_id}")
        partner_connection_id = match.get("partner_connection_id")
        if not partner_connection_id:
            await self._deliver(connection_id, {
                "type": "error",
                "message": "Stranger is disconnected.",
            })
            return

        await self._deliver(partner_connection_id, {
            "type": "message",
            "from": match.get("username", self.usernames.get(user_id, "Stranger")),
            "content": message.content,
        })

    async def notify_user(
        self,
        user_id: int,
        notification: dict,
    ) -> bool:
        websocket = self.connections.get(user_id)
        delivered = False
        if websocket is not None:
            try:
                await websocket.send_json(notification)
                delivered = True
            except (RuntimeError, WebSocketDisconnect):
                logger.warning(
                    "Could not deliver random-chat notification to user %s",
                    user_id,
                    exc_info=True,
                )

        await redis_pubsub.publish(self._user_channel(user_id), notification)
        return delivered or await redis_pubsub.has_subscribers(
            self._user_channel(user_id),
            include_local=False,
        )

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        if self.connections.get(user_id) is not websocket:
            return

        connection_id = self.connection_ids[user_id]
        try:
            result = await get_redis().eval(
                self.DISCONNECT_SCRIPT,
                4,
                f"{self.KEY_PREFIX}waiting",
                f"{self.KEY_PREFIX}user:{user_id}",
                f"{self.KEY_PREFIX}connection:{connection_id}",
                f"{self.KEY_PREFIX}match:{connection_id}",
                f"{self.KEY_PREFIX}waiting",
                connection_id,
                self.KEY_PREFIX,
            )
        finally:
            await self._cleanup_local(user_id, websocket)

        partner_connection_id, _, _ = result
        if partner_connection_id:
            await self._deliver(partner_connection_id, {
                "type": "error",
                "message": "Stranger disconnected.",
            })

    async def _match(
        self,
        user_id: int,
        username: str,
        connection_id: str,
        mode: str,
    ) -> list:
        return await get_redis().eval(
            self.MATCH_SCRIPT,
            4,
            f"{self.KEY_PREFIX}waiting",
            f"{self.KEY_PREFIX}user:{user_id}",
            f"{self.KEY_PREFIX}connection:{connection_id}",
            f"{self.KEY_PREFIX}match:{connection_id}",
            connection_id,
            user_id,
            username,
            time.time(),
            self.CONNECTION_TTL,
            self.MATCH_TTL,
            mode,
            self.KEY_PREFIX,
        )

    async def _handle_match_result(
        self,
        user_id: int,
        username: str,
        connection_id: str,
        result: list,
        notify_waiting: bool,
    ) -> None:
        _, partner_connection_id, partner_user_id, partner_username, old_partner, _, _ = result

        if old_partner:
            await self._deliver(old_partner, {
                "type": "error",
                "message": "Stranger disconnected.",
            })

        if not partner_connection_id:
            if notify_waiting:
                await self._deliver(connection_id, {
                    "type": "waiting",
                    "message": "Waiting for a stranger...",
                })
            return

        await self._deliver(connection_id, {
            "type": "matched",
            "message": "Connected to a stranger!",
            "partner_user_id": int(partner_user_id),
            "partner_username": partner_username,
        })
        await self._deliver(partner_connection_id, {
            "type": "matched",
            "message": "Connected to a stranger!",
            "partner_user_id": user_id,
            "partner_username": username,
        })

    async def _deliver(self, connection_id: str, payload: dict) -> None:
        websocket = next(
            (
                candidate
                for user_id, candidate in self.connections.items()
                if self.connection_ids.get(user_id) == connection_id
            ),
            None,
        )
        if websocket is not None:
            try:
                await websocket.send_json(payload)
            except (RuntimeError, WebSocketDisconnect):
                logger.warning(
                    "Could not deliver random-chat event to connection %s",
                    connection_id,
                    exc_info=True,
                )

        await redis_pubsub.publish(self._channel(connection_id), payload)

    async def _heartbeat(self, user_id: int, connection_id: str) -> None:
        while True:
            try:
                await asyncio.sleep(self.HEARTBEAT_INTERVAL)
                alive = await get_redis().eval(
                    self.HEARTBEAT_SCRIPT,
                    4,
                    f"{self.KEY_PREFIX}user:{user_id}",
                    f"{self.KEY_PREFIX}connection:{connection_id}",
                    f"{self.KEY_PREFIX}match:{connection_id}",
                    f"{self.KEY_PREFIX}waiting",
                    connection_id,
                    self.CONNECTION_TTL,
                    self.MATCH_TTL,
                )
                if not alive:
                    logger.warning(
                        "Random-chat Redis state expired for user %s",
                        user_id,
                    )
                    return
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "Random-chat heartbeat failed for user %s",
                    user_id,
                )

    async def _cleanup_local(self, user_id: int, websocket: WebSocket) -> None:
        heartbeat = self._heartbeat_tasks.pop(user_id, None)
        if heartbeat is not None:
            heartbeat.cancel()
            try:
                await heartbeat
            except asyncio.CancelledError:
                pass

        if self.connections.get(user_id) is websocket:
            self.connections.pop(user_id, None)
            self.connection_ids.pop(user_id, None)
            self.usernames.pop(user_id, None)
        for channel, token in self._subscriptions.pop(user_id, []):
            await redis_pubsub.unsubscribe(channel, token)

    @staticmethod
    def _websocket_handler(websocket: WebSocket):
        async def send(payload: dict) -> None:
            await websocket.send_json(payload)

        return send


random_match = RandomMatchManager()
