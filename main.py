from fastapi import FastAPI
from chat.connection_manager import ConnectionManager
from chat.message_handler import MessageHandler
from rooms.router import router as room_router 
from chat.router import router as chat_router
from random_chat.router import router as random_chat_router
from friends.router import router as friends_router
#database fetch

from database.database import engine,Base
from database import models
from auth.router import router as auth_router
from private_chat.router import router as private_chat_router
from chat.presence_router import router as presenceRouter
from fastapi.middleware.cors import CORSMiddleware

#scalable
from core.redis import connect_redis,close_redis,get_redis
from core.pubsub import redis_pubsub
from contextlib import asynccontextmanager
import logging
import os

frontend_url = os.getenv("FRONTEND_URL", "")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_redis()

    try:
        await redis_pubsub.start()
        yield 
    finally:
        try:
            await redis_pubsub.stop()
        finally:
            await close_redis()


app = FastAPI(lifespan=lifespan)


allowed_origins = [
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:5501",
    "http://localhost:5501",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]

if frontend_url:
    allowed_origins.append(frontend_url.rstrip("/"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(room_router)
app.include_router(random_chat_router)
app.include_router(chat_router)
app.include_router(auth_router)
app.include_router(friends_router)
app.include_router(private_chat_router)
app.include_router(presenceRouter)

@app.get("/")
async def welcome():
    return {"message": "WebSocket server running. See /ws/{client_id}, /ws/room/{room_id}, /ws/random"}

@app.get("/health/redis")
async def redis_health():
    redis_client=get_redis()
    await redis_client.ping()
    return{
        "redis":"connected"
    }
