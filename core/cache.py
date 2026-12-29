import json
import logging
from datetime import date, datetime
from typing import Any

from core.redis import get_redis

logger = logging.getLogger(__name__)


async def get_cached_json(key: str) -> Any | None:
    value = await get_redis().get(key)
    if value is None:
        return None

    try:
        return json.loads(value)
    except json.JSONDecodeError:
        logger.exception("Discarding invalid JSON cache entry for %s", key)
        await get_redis().delete(key)
        return None


async def set_cached_json(key: str, value: Any, ttl_seconds: int) -> None:
    def serialize_date(item: Any) -> str:
        if isinstance(item, (date, datetime)):
            return item.isoformat()
        raise TypeError(f"Cannot serialize {type(item).__name__} in Redis cache")

    await get_redis().set(
        key,
        json.dumps(value, default=serialize_date),
        ex=ttl_seconds,
    )

