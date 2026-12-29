from core.redis import get_redis


class RedisPresenceManager:

    PRESENCE_TIMEOUT = 60
    KEY_PREFIX = "presence:user:"

    def get_key(self, user_id: int) -> str:
        return f"{self.KEY_PREFIX}{user_id}"

    async def register(self, user_id: int, connection_id: str):
        redis = get_redis()

        script = """
        local key = KEYS[1]
        local connection_id = ARGV[1]
        local timeout = tonumber(ARGV[2])

        local time = redis.call('TIME')
        local now = tonumber(time[1]) + tonumber(time[2]) / 1000000

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)
        redis.call('ZADD', key, now + timeout, connection_id)
        redis.call('EXPIRE', key, timeout * 2)

        return 1
        """

        await redis.eval(
            script,
            1,
            self.get_key(user_id),
            connection_id,
            self.PRESENCE_TIMEOUT,
        )

    async def heartbeat(self, user_id: int, connection_id: str):
        redis = get_redis()

        script = """
        local key = KEYS[1]
        local connection_id = ARGV[1]
        local timeout = tonumber(ARGV[2])

        local time = redis.call('TIME')
        local now = tonumber(time[1]) + tonumber(time[2]) / 1000000

        local expiry = redis.call('ZSCORE', key, connection_id)

        if not expiry or tonumber(expiry) <= now then
            redis.call('ZREM', key, connection_id)
            return 0
        end

        redis.call('ZADD', key, now + timeout, connection_id)
        redis.call('EXPIRE', key, timeout * 2)

        return 1
        """

        return await redis.eval(
            script,
            1,
            self.get_key(user_id),
            connection_id,
            self.PRESENCE_TIMEOUT,
        )

    async def disconnect(self, user_id: int, connection_id: str):
        redis = get_redis()

        script = """
        local key = KEYS[1]
        local connection_id = ARGV[1]

        redis.call('ZREM', key, connection_id)

        local time = redis.call('TIME')
        local now = tonumber(time[1]) + tonumber(time[2]) / 1000000

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)

        local remaining = redis.call('ZCARD', key)

        if remaining == 0 then
            redis.call('DEL', key)
        end

        return remaining
        """

        return await redis.eval(
            script,
            1,
            self.get_key(user_id),
            connection_id,
        )

    async def is_online(self, user_id: int) -> bool:
        redis = get_redis()

        script = """
        local key = KEYS[1]

        local time = redis.call('TIME')
        local now = tonumber(time[1]) + tonumber(time[2]) / 1000000

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now)

        return redis.call('ZCARD', key)
        """

        result = await redis.eval(
            script,
            1,
            self.get_key(user_id),
        )

        return result > 0

    async def get_online_user_ids(self) -> list[int]:
        redis = get_redis()
        user_ids = set()

        async for key in redis.scan_iter(match=f"{self.KEY_PREFIX}*"):
            try:
                user_id = int(key.removeprefix(self.KEY_PREFIX))
            except ValueError:
                continue

            if await self.is_online(user_id):
                user_ids.add(user_id)

        return sorted(user_ids)


redis_presence = RedisPresenceManager()

#This is called Redis lua script..