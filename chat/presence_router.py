import logging
import os

from fastapi import APIRouter, Depends
from auth.dependencies import get_current_user
from database.models import User
from chat.redis_presence import redis_presence

router = APIRouter(prefix="/presence",tags=["Online status"])
logger = logging.getLogger(__name__)

@router.get("/online")
async def get_online_user(current_user:User=Depends(get_current_user)):
    online_user_ids = await redis_presence.get_online_user_ids()
    logger.debug(
        "Presence requested in process %s; online user IDs: %s",
        os.getpid(),
        online_user_ids,
    )
    return{
        "online_user_ids": online_user_ids
    }

@router.get("/online/{user_id}")
async def check_user_status(
    user_id: int,
    current_user: User = Depends(get_current_user),
):
    return {
        "user_id": user_id,
        "online": await redis_presence.is_online(user_id),
    }