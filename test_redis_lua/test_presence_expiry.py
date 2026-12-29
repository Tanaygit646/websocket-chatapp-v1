import asyncio
import uuid

from core.redis import connect_redis, close_redis
from chat.redis_presence import redis_presence


async def main():
    user_id = 99999
    connection_id = str(uuid.uuid4())

    try:
        await connect_redis()

        # Register connection
        await redis_presence.register(user_id, connection_id)

        print("After registration:")
        print("Online:", await redis_presence.is_online(user_id))

        # Wait longer than PRESENCE_TIMEOUT (60 seconds)
        print("\nWaiting for connection to expire...")

        await asyncio.sleep(65)

        # Check presence
        print("\nAfter 65 seconds:")
        print("Online:", await redis_presence.is_online(user_id))

    finally:
        await close_redis()


if __name__ == "__main__":
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(main())
    finally:
        loop.close()