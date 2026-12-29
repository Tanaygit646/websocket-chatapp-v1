import logging
from redis.asyncio import Redis,from_url
from core.config import REDIS_URL

logger = logging.getLogger(__name__)

redis_client: Redis | None = None

async def connect_redis():
    global redis_client
    redis_client=from_url(
        REDIS_URL,
        decode_responses = True,
        max_connections=20
    )
    await redis_client.ping()

    logger.info("Redis connected successfully")

async def close_redis():
    global redis_client

    if redis_client is not None:
        await redis_client.aclose()
        redis_client=None

        logger.info("Redis connection closed")

def get_redis()->Redis:
    if redis_client is None:
        raise RuntimeError("Redis is not connected")
    return redis_client