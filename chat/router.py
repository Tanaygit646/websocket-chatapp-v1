from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from chat.connection_manager import ConnectionManager
from chat.message_handler import MessageHandler
from chat.online_manager import online_manager
from chat.presence_service import PresenceSession, presence_service
from auth.security import authenticate_websocket
from database.database import SessionLocal
from database.models import User


router = APIRouter()

manager = ConnectionManager()
message_handler = MessageHandler(manager)


@router.websocket("/ws/{client_id}")
async def websocket_connection(
    websocket: WebSocket,
    client_id: str,
):
    # 1. Get JWT from the query parameter
    print("websocket route called:-",client_id)
    token = websocket.query_params.get("token")
    print("Token received:-",bool(token))
    if not token:
        await websocket.close(code=1008)
        return

    # 2. Authenticate the user
    user_id = await authenticate_websocket(websocket, token)
    print("The authorized user:-",user_id)
    if user_id is None:
        return

    # 3. Verify that the user exists
    db = SessionLocal()

    try:
        user = db.query(User).filter(User.id == user_id).first()

        if user is None:
            await websocket.close(code=1008)
            return

        username = user.username

    finally:
        db.close()

    # 4. Register the connection with the global chat manager
    success = await manager.connect(websocket, client_id)

    if not success:
        return

    # 5. Register the authenticated user as online
    # The global manager has already accepted this WebSocket.
    online_manager.register(user_id, websocket)

    presence_session: PresenceSession | None = None
    try:
        presence_session = await presence_service.connect(user_id)
        while True:
            message = await websocket.receive_json()
            await message_handler.handle(client_id, message)

    except WebSocketDisconnect:
        pass

    finally:
        # 6. Remove the connection from both managers
        try:
            if presence_session is not None:
                await presence_service.disconnect(presence_session)
        finally:
            await manager.disconnect(client_id)
            online_manager.disconnect(user_id, websocket)