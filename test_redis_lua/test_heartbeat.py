import asyncio
import uuid

from core.redis import connect_redis, close_redis
from chat.redis_presence import redis_presence


async def main():
    user_id = 99999
    connection_id = str(uuid.uuid4())

    try:
        await connect_redis()

        # Register the connection
        await redis_presence.register(user_id, connection_id)

        print("After registration:")
        print("Online:", await redis_presence.is_online(user_id))

        # Send heartbeat
        result = await redis_presence.heartbeat(user_id, connection_id)

        print("\nAfter heartbeat:")
        print("Heartbeat successful:", result == 1)
        print("Online:", await redis_presence.is_online(user_id))

        # Disconnect
        await redis_presence.disconnect(user_id, connection_id)

        print("\nAfter disconnect:")
        print("Online:", await redis_presence.is_online(user_id))

    finally:
        await close_redis()


if __name__ == "__main__":
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(main())
    finally:
        loop.close()