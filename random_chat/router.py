# random_chat/router.py

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .randomChatManager import random_match
from .schemas import RandomMessage

from auth.security import authenticate_websocket
from database.database import SessionLocal
from database.models import User
from chat.online_manager import online_manager
from chat.presence_service import PresenceSession, presence_service

router = APIRouter()


@router.websocket("/ws/random")
async def random_chat(websocket: WebSocket):
    token = websocket.query_params.get("token")

    if not token:
        await websocket.close(code=1008)
        return

    user_id = await authenticate_websocket(websocket, token)

    if user_id is None:
        return

    db = SessionLocal()

    try:
        user = db.query(User).filter(User.id == user_id).first()

        if user is None:
            await websocket.close(code=1008)
            return

        username = user.username

    finally:
        db.close()

    connected = await random_match.connect_and_match(
        websocket=websocket,
        user_id=user_id,
        username=username,
    )
    if not connected:
        return
    online_manager.register(user_id, websocket)
    presence_session: PresenceSession | None = None

    try:
        presence_session = await presence_service.connect(user_id)
        while True:
            data = await websocket.receive_json()

            try:
                message = RandomMessage(**data)
            except Exception:
                await websocket.send_json({
                    "type": "error",
                    "message": "Invalid message format.",
                })
                continue

            if message.type in {"next", "next_stranger"}:
                await random_match.next_stranger(user_id)
                continue

            await random_match.relay(user_id, message)

    except WebSocketDisconnect:
        pass
    finally:
        try:
            if presence_session is not None:
                await presence_service.disconnect(presence_session)
        finally:
            await random_match.disconnect(user_id, websocket)
            online_manager.disconnect(user_id, websocket)