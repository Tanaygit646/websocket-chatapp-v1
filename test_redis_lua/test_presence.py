import asyncio
import uuid

from core.redis import connect_redis, close_redis
from chat.redis_presence import redis_presence


async def main():

    user_id = 99999

    connection_a = str(uuid.uuid4())
    connection_b = str(uuid.uuid4())

    try:
        await connect_redis()

        # Register two connections for the same user
        await redis_presence.register(user_id, connection_a)
        await redis_presence.register(user_id, connection_b)

        print("After registering two connections:")
        print("Online:", await redis_presence.is_online(user_id))

        # Disconnect the first connection
        await redis_presence.disconnect(user_id, connection_a)

        print("\nAfter disconnecting connection A:")
        print("Online:", await redis_presence.is_online(user_id))

        # Disconnect the second connection
        await redis_presence.disconnect(user_id, connection_b)

        print("\nAfter disconnecting connection B:")
        print("Online:", await redis_presence.is_online(user_id))

    finally:
        await close_redis()


if __name__ == "__main__":
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(main())
    finally:
        loop.close()