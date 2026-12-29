import asyncio
import logging
from dataclasses import dataclass
from uuid import uuid4

from chat.redis_presence import redis_presence

logger = logging.getLogger(__name__)


@dataclass
class PresenceSession:
    user_id: int
    connection_id: str
    heartbeat_task: asyncio.Task[None]


class PresenceService:
    HEARTBEAT_INTERVAL = 20

    async def connect(self, user_id: int) -> PresenceSession:
        connection_id = str(uuid4())
        await redis_presence.register(user_id, connection_id)
        heartbeat_task = asyncio.create_task(
            self._heartbeat(user_id, connection_id),
            name=f"presence-heartbeat:{connection_id}",
        )
        return PresenceSession(user_id, connection_id, heartbeat_task)

    async def disconnect(self, session: PresenceSession) -> None:
        session.heartbeat_task.cancel()
        try:
            await session.heartbeat_task
        except asyncio.CancelledError:
            pass

        await redis_presence.disconnect(session.user_id, session.connection_id)

    async def _heartbeat(self, user_id: int, connection_id: str) -> None:
        while True:
            try:
                await asyncio.sleep(self.HEARTBEAT_INTERVAL)
                if not await redis_presence.heartbeat(user_id, connection_id):
                    logger.warning(
                        "Presence heartbeat expired for user %s connection %s",
                        user_id,
                        connection_id,
                    )
                    await redis_presence.register(user_id, connection_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "Presence heartbeat failed for user %s connection %s",
                    user_id,
                    connection_id,
                )


presence_service = PresenceService()
