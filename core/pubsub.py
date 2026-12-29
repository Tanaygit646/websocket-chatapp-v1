import asyncio # Runs asynchronous background tasks.
import json # Converts python dictionaries into JSON and vice versa
import logging # Records error and application events
from collections.abc import Awaitable, Callable #  Python standard-library module that provides abstract base classes and protocols:
from typing import Any
from uuid import uuid4 #Redis needs to identify which server registered itself as a subscriber.(Universally Unique Identifier)

from redis.asyncio.client import PubSub

from core.redis import get_redis

logger = logging.getLogger(__name__)

EventHandler = Callable[[Any], Awaitable[None]] # An event handler is a function that accepts an Any value and returns an awaitable result of None


class RedisPubSub:
    CHANNEL_PATTERN = "app:*"
    SUBSCRIBER_TTL = 60 #Subscriber Time to Leave is in 60 sec
    SUBSCRIBER_REFRESH_INTERVAL = 20 #After every 20 sec refresh happens

    def __init__(self) -> None:
        self.instance_id = str(uuid4()) #Every fastapi instance geta an unique ID .. ex-> Server A:c05840cb-b230-4bee-b54a-9dd0b9504740
        self._handlers: dict[str, dict[str, EventHandler]] = {}
        self._pubsub: PubSub | None = None # Stores PUBSUB connections , initially it stores None
        self._subscriber_task: asyncio.Task[None] | None = None #Stores a background task responsible for continuously receiving Redis messages.

    def _subscriber_key(self, channel: str) -> str:
        return f"app:subscribers:{channel}"
    #This funcion generates a Redis key. suppose channel="app:chat" then it will create app:subscribers:app:chat.
    #This key stores the IDs of FastAPI instances that have registered interest in this channel.
    #     app:subscribers:app:chat
    #{
        #     "server-A",
        #     "server-B"
    # }
    
    
    #start() establishes the redis subscription and launches the message-consumption task.
    async def start(self) -> None:
        if self._subscriber_task is not None and not self._subscriber_task.done(): # If the start is already running then do nothing. This prevents double start
            return
        if self._subscriber_task is not None: # If an earlier task exist but has finished, we await it and clear the reference 
            await self._subscriber_task #This is the init constants....
            self._subscriber_task = None 

        self._pubsub = get_redis().pubsub() #This create a pub/sub object using redis client..
        await self._pubsub.psubscribe(self.CHANNEL_PATTERN) # Subscribe yo every channel whose name matched a global style pattern,instead of nameing each channel[PSUBSCRIBE HELPS THAT]
        await self._refresh_subscriptions()
        self._subscriber_task = asyncio.create_task( #It schedules a coroutine to run in the background.
            self._consume(),
            name="redis-pubsub-subscriber",
        )
        logger.info("Redis Pub/Sub subscriber started")

    async def stop(self) -> None:
        task = self._subscriber_task
        pubsub = self._pubsub
        self._subscriber_task = None
        self._pubsub = None

        try:
            if task is not None:
                task.cancel() #requests cancellation
                try:
                    await task #wait fo cancellation to finish
                except asyncio.CancelledError:
                    pass
        finally:
            try:
                await self._clear_subscriptions() #Removes this instance's subscriber registrations from Redis.
            finally:
                if pubsub is not None:
                    await pubsub.aclose() #close the pubsub connection

        logger.info("Redis Pub/Sub subscriber stopped")

    async def publish(self, channel: str, payload: Any) -> int: #Publish the messages
        event = {
            "origin": self.instance_id,
            "payload": payload,
        }
        return await get_redis().publish(channel, json.dumps(event))
    #suppose server A wants to send the message.
    # await redis_pubsub.publish(
    #     "app:chat",
    #     {
    #         "sender":1,
    #         "receiver":2,
    #         "message":"hello"
    #     }
    # )
    # The code makes it like:-
    # event={
    #     "origin": "server:A",
    #     "payload":{
    #           "sender":1,
    #          "receiver":2,
    #          "message":"hello"
    #     }
    # }


    async def subscribe(self, channel: str, handler: EventHandler) -> str:
        token = str(uuid4()) #Every subcription gets a unique ID
        handlers = self._handlers.setdefault(channel, {}) #If the channel does not exist then create a empty dictionary.
        is_first_handler = not handlers #if it is empty then true or if not then false.
        handlers[token] = handler
        if is_first_handler:
            try:
                await get_redis().eval(
                    """
                    redis.call('SADD', KEYS[1], ARGV[1])
                    redis.call('EXPIRE', KEYS[1], ARGV[2])
                    return 1
                    """,
                    1,
                    self._subscriber_key(channel),
                    self.instance_id,
                    self.SUBSCRIBER_TTL,
                )
            except Exception:
                handlers.pop(token, None)
                self._handlers.pop(channel, None)
                raise
        return token

    async def unsubscribe(self, channel: str, token: str) -> None:
        handlers = self._handlers.get(channel)
        if handlers is None:
            return

        handlers.pop(token, None)
        if not handlers:
            self._handlers.pop(channel, None)
            await self._remove_subscription(channel)

    async def has_subscribers(self, channel: str, *, include_local: bool = True) -> bool:
        subscribers = await get_redis().smembers(self._subscriber_key(channel))
        if not include_local:
            subscribers.discard(self.instance_id)
        return bool(subscribers)

    async def _refresh_subscriptions(self) -> None: #It performs two operation: 1.Ensures the server ID exists in the set[using SADD].
        if not self._handlers:                                                 #2.Refresh the expiration time to 60 sec
            return

        redis = get_redis()
        pipeline = redis.pipeline()
        for channel in self._handlers:
            key = self._subscriber_key(channel)
            pipeline.sadd(key, self.instance_id)
            pipeline.expire(key, self.SUBSCRIBER_TTL)
        await pipeline.execute()

    async def _clear_subscriptions(self) -> None:
        for channel in tuple(self._handlers):
            await self._remove_subscription(channel)
        self._handlers.clear()

    async def _remove_subscription(self, channel: str) -> None:
        await get_redis().eval(
            """
            redis.call('SREM', KEYS[1], ARGV[1])
            if redis.call('SCARD', KEYS[1]) == 0 then
                redis.call('DEL', KEYS[1])
            end
            return 1
            """,
            1,
            self._subscriber_key(channel),
            self.instance_id,
        )

    async def _consume(self) -> None:
        if self._pubsub is None: # Withour a pub/sub connection there nothing to executes
            return

        next_refresh = asyncio.get_running_loop().time() + self.SUBSCRIBER_REFRESH_INTERVAL #Calculates the next refresh registration
        try:
            while True:#server continuosly listen for messgaes
                message = await self._pubsub.get_message( #next new message.It waits for 1 sec for mesage , if no message arrives then return None
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )
                if asyncio.get_running_loop().time() >= next_refresh:
                    await self._refresh_subscriptions()
                    next_refresh = (
                        asyncio.get_running_loop().time()
                        + self.SUBSCRIBER_REFRESH_INTERVAL
                    )
                if message is None or message.get("type") != "pmessage":
                    continue

                channel = message.get("channel") #Extract the channel data 
                raw_data = message.get("data") #Extract the message data
                if not isinstance(channel, str) or not isinstance(raw_data, str):
                    continue

                try:
                    event = json.loads(raw_data)
                except json.JSONDecodeError:
                    logger.exception("Ignoring invalid Redis Pub/Sub JSON")
                    continue

                if not isinstance(event, dict):
                    logger.warning("Ignoring invalid Redis Pub/Sub event on %s", channel)
                    continue
                if event.get("origin") == self.instance_id: #Ignore messages from the same server..
                    continue

                if "payload" not in event:
                    logger.warning("Ignoring invalid Redis Pub/Sub event on %s", channel)
                    continue
                payload = event["payload"] #Extract the payload

                for handler in tuple(self._handlers.get(channel, {}).values()):
                    try:
                        await handler(payload)
                    except Exception:
                        logger.exception(
                            "Redis Pub/Sub handler failed for channel %s",
                            channel,
                        )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Redis Pub/Sub subscriber stopped unexpectedly")
            raise


redis_pubsub = RedisPubSub()

#           FASTAPI STARTUP
#                 |
#                 ▼
#        redis_pubsub.start()
#                 |
#                 ▼
#        Create Redis PubSub
#                 |
#                 ▼
#        PSUBSCRIBE app:*
#                 |
#                 ▼
#        Refresh Registrations
#                 |
#                 ▼
#        asyncio.create_task()
#                 |
#                 ▼
#           _consume()
#                 |
#                 ▼
#        LISTEN CONTINUOUSLY
#                 |
#                 ▼
#          FASTAPI SHUTDOWN
#                 |
#                 ▼
#        redis_pubsub.stop()
#                 |
#                 ▼
#        Cancel Background Task
#                 |
#                 ▼
#        Clear Registrations
#                 |
#                 ▼
#        Close Redis Connection