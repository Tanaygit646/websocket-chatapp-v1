from datetime import datetime
from sqlalchemy import update
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database.database import get_db
from database.models import User, FriendRequest, PrivateMessage
from auth.dependencies import get_current_user
import logging

from fastapi import WebSocket, WebSocketDisconnect
from database.models import User
from database.database import SessionLocal
from auth.security import authenticate_websocket

from private_chat.connection_manager import private_connection_manager
from chat.online_manager import online_manager
from chat.presence_service import PresenceSession, presence_service
from core.cache import get_cached_json, set_cached_json
from core.redis import get_redis

router = APIRouter(prefix="/private",tags=["Private Chat"])

class MessageCreate(BaseModel):
    receiver_id:int
    content:str= Field(min_length=1 , max_length=5000)


def private_message_cache_key(user_id: int, friend_id: int) -> str:
    first_id, second_id = sorted((user_id, friend_id))
    return f"cache:private:messages:{first_id}:{second_id}"


def private_message_cache_version_key(user_id: int, friend_id: int) -> str:
    first_id, second_id = sorted((user_id, friend_id))
    return f"cache:private:messages:version:{first_id}:{second_id}"


async def invalidate_private_message_cache(user_id: int, friend_id: int) -> None:
    redis = get_redis()
    version_key = private_message_cache_version_key(user_id, friend_id)
    await redis.incr(version_key)
    await redis.expire(version_key, 60)


def are_friends(db: Session, user_id: int, friend_id: int) -> bool:
    friendship = (
        db.query(FriendRequest)
        .filter(
            (
                (
                    (FriendRequest.sender_id == user_id)
                    & (FriendRequest.receiver_id == friend_id)
                )
                |
                (
                    (FriendRequest.sender_id == friend_id)
                    & (FriendRequest.receiver_id == user_id)
                )
            ),
            FriendRequest.status == "accepted",
        )
        .first()
    )

    return friendship is not None

@router.post("/messages")
async def send_private_message(message:MessageCreate,db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    if current_user.id==message.receiver_id:
        raise HTTPException(
            status_code=400,
            detail="You cannot send message your self"
        )
    receiver = db.query(User).filter(User.id==message.receiver_id).first()

    if not receiver:
        raise HTTPException(
            status_code=404,
            detail="REceiver not found"
        )

    friendship = (
        db.query(FriendRequest)
        .filter(
            (
                (
                    (FriendRequest.sender_id == current_user.id)
                    & (FriendRequest.receiver_id == message.receiver_id)
                )
                |
                (
                    (FriendRequest.sender_id == message.receiver_id)
                    & (FriendRequest.receiver_id == current_user.id)
                )
            ),
            FriendRequest.status == "accepted",
        )
        .first()
    )

    if not friendship:
        raise HTTPException(
            status_code=403,
            detail="You can message only friends"
        )
    new_message=PrivateMessage(
        sender_id=current_user.id,
        receiver_id=message.receiver_id,
        content=message.content.strip(),
        created_at=datetime.utcnow()
    )

    if not new_message:
        raise HTTPException(
            status_code=422,
            detail="Message cannot be empty"
        )
    db.add(new_message)
    db.commit()
    db.refresh(new_message)
    await invalidate_private_message_cache(
        current_user.id,
        message.receiver_id,
    )

    return{
        "id":new_message.id,
        "sender_id":new_message.sender_id,
        "receiver_id":new_message.receiver_id,
        "content":new_message.content,
        "created_at":new_message.created_at
    }

@router.get("/messages/{friend_id}")
async def get_private_messages(
    friend_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Prevent retrieving your own conversation
    if current_user.id == friend_id:
        raise HTTPException(
            status_code=400,
            detail="You cannot retrieve a conversation with yourself"
        )

    # 2. Check whether the friend exists
    friend = db.query(User).filter(
        User.id == friend_id
    ).first()

    if not friend:
        raise HTTPException(
            status_code=404,
            detail="Friend not found"
        )

    # 3. Verify that both users are accepted friends
    friendship = (
        db.query(FriendRequest)
        .filter(
            (
                (
                    (FriendRequest.sender_id == current_user.id)
                    & (FriendRequest.receiver_id == friend_id)
                )
                |
                (
                    (FriendRequest.sender_id == friend_id)
                    & (FriendRequest.receiver_id == current_user.id)
                )
            ),
            FriendRequest.status == "accepted",
        )
        .first()
    )

    if not friendship:
        raise HTTPException(
            status_code=403,
            detail="You can view messages only with accepted friends"
        )

    version_key = private_message_cache_version_key(current_user.id, friend_id)
    cache_version = await get_redis().get(version_key) or "0"
    cache_key = f"{private_message_cache_key(current_user.id, friend_id)}:{cache_version}"
    cached_messages = await get_cached_json(cache_key)
    if cached_messages is not None:
        return cached_messages

    # 4. Retrieve messages in both directions
    messages = (
        db.query(PrivateMessage)
        .filter(
            (
                (
                    (PrivateMessage.sender_id == current_user.id)
                    & (PrivateMessage.receiver_id == friend_id)
                )
                |
                (
                    (PrivateMessage.sender_id == friend_id)
                    & (PrivateMessage.receiver_id == current_user.id)
                )
            )
        )
        .order_by(PrivateMessage.created_at.asc(), PrivateMessage.id.asc())
        .all()
    )

    # 5. Return conversation history
    result = [
        {
            "id": message.id,
            "sender_id": message.sender_id,
            "receiver_id": message.receiver_id,
            "content": message.content,
            "created_at": message.created_at,
            "status":message.status
        }
        for message in messages
    ]
    if (await get_redis().get(version_key) or "0") == cache_version:
        await set_cached_json(cache_key, result, ttl_seconds=30)
    return result

logger = logging.getLogger(__name__)
@router.websocket("/ws/private")
async def private_chat_websocket(websocket: WebSocket):
    #Get the JWT token from the WebSocket URL.
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008)
        return
    #Authenticate the user.
    user_id = await authenticate_websocket(websocket, token)
    if user_id is None:
        return
    #Register this user's WebSocket connection.
    await private_connection_manager.connect(user_id, websocket)
    online_manager.register(user_id, websocket)
    presence_session: PresenceSession | None = None
    try:
        presence_session = await presence_service.connect(user_id)
        await deliver_pending_messages(user_id, websocket)
        while True:
            #Receive a JSON message from the client.
            data = await websocket.receive_json()
            print("WEBSOCKET EVENT RECEIVED:", data, flush=True)

            if data.get("type")=="delivery_ack":
                print("DELIVERY ACK RECEIVED:", data)
                print("AUTHENTICATED USER ID:", user_id)
                try:
                    message_id = int(data.get("message_id"))
                except (TypeError,ValueError):
                    await websocket.send_json({
                        "type":"error",
                        "message":"message_id must be a valid integer"
                    })
                    continue
                db = SessionLocal()

                try:
                    message = db.query(PrivateMessage).filter(
                        PrivateMessage.id==message_id , PrivateMessage.receiver_id==user_id 
                    ).first()
                    if message is None:
                        await websocket.send_json({
                            "type":"error",
                            "message":"Message not found or not addressed to you"
                        })
                        continue

                    if message.status=="sent":
                        message.status="delivered"
                        db.commit()
                        await invalidate_private_message_cache(
                            message.sender_id,
                            user_id,
                        )
                        print("MESSAGE STATUS UPDATED:", message.id, message.status)

                    await websocket.send_json({
                        "type":"delivery_ack_processed",
                        "message_id":message.id,
                        "status":message.status
                    })
                        
                except Exception:
                    db.rollback()
                    logger.exception("Failed to process delivery acknowledgement")
                    await websocket.send_json({
                        "type":"error",
                        "message":"Could not process delivery implemented"
                    })
                finally:
                    db.close()
                continue

            if data.get("type") == "read_ack":
                try:
                    message_id = int(data.get("message_id"))
                except (TypeError, ValueError):
                    await websocket.send_json({
                        "type": "error",
                        "message": "message_id must be a valid integer"
                    })
                    continue

                logger.info(
                    "Received read acknowledgement for message %s from user %s",
                    message_id,
                    user_id,
                )
                db = SessionLocal()

                try:
                    message = (
                        db.query(PrivateMessage)
                        .filter(
                            PrivateMessage.id == message_id,
                            PrivateMessage.receiver_id == user_id
                        )
                        .first()
                    )

                    if message is None:
                        await websocket.send_json({
                            "type": "error",
                            "message": "Message not found or not addressed to you",
                            "message_id": message_id
                        })
                        continue

                    update_result = db.execute(
                        update(PrivateMessage)
                        .where(
                            PrivateMessage.id == message_id,
                            PrivateMessage.receiver_id == user_id,
                            PrivateMessage.status.in_(["sent", "delivered"]),
                        )
                        .values(status="read")
                    )

                    db.commit()
                    db.refresh(message)
                    await invalidate_private_message_cache(
                        message.sender_id,
                        user_id,
                    )
                    logger.info(
                        "Committed read status for message %s: status=%s rows_updated=%s",
                        message.id,
                        message.status,
                        update_result.rowcount,
                    )

                    sender_id = message.sender_id
                    message_read_event = {
                        "type": "message_read",
                        "message_id": message.id,
                        "reader_id": user_id,
                        "status": message.status,
                    }

                    await private_connection_manager.send_personal_message(
                        sender_id,
                        message_read_event,
                    )

                    await websocket.send_json({
                        "type": "read_ack_processed",
                        "message_id": message.id,
                        "status": message.status,
                    })

                except Exception:
                    db.rollback()
                    logger.exception("Failed to process read acknowledgement")

                    await websocket.send_json({
                        "type": "error",
                        "message": "Could not process read acknowledgement",
                        "message_id": message_id
                    })

                finally:
                    db.close()

                continue







            # Validate the recipient ID.
            try:
                receiver_id = int(data.get("receiver_id"))
            except (ValueError, TypeError, AttributeError):
                await websocket.send_json({
                    "type": "error",
                    "message": "receiver_id must be a valid integer",
                })
                continue
            #Validate the message content.
            content = data.get("content")
            if not isinstance(content, str) or not content.strip():
                await websocket.send_json({
                    "type": "error",
                    "message": "Message content cannot be empty",
                })
                continue
            content = content.strip()
            if len(content) > 5000:
                await websocket.send_json({
                    "type": "error",
                    "message": "Message cannot exceed 5000 characters",
                })
                continue
            if receiver_id == user_id:
                await websocket.send_json({
                    "type": "error",
                    "message": "You cannot message yourself",
                })
                continue
            #Open a database session for this message.
            db = SessionLocal()
            try:
                #Verify that the recipient exists.
                receiver = (
                    db.query(User)
                    .filter(User.id == receiver_id)
                    .first()
                )

                if receiver is None:
                    await websocket.send_json({
                        "type": "error",
                        "message": "Recipient not found",
                    })
                    continue

                # Verify that both users are accepted friends.
                if not are_friends(db, user_id, receiver_id):
                    await websocket.send_json({
                        "type": "error",
                        "message": "You can message only accepted friends",
                    })
                    continue

                # 6. Save the message in PostgreSQL.
                new_message = PrivateMessage(
                    sender_id=user_id,
                    receiver_id=receiver_id,
                    content=content,
                    created_at=datetime.utcnow(),
                )

                db.add(new_message)
                db.commit()
                db.refresh(new_message)
                await invalidate_private_message_cache(
                    user_id,
                    receiver_id,
                )

                # Prepare the message payload.
                message_payload = {
                    "type": "private_message",
                    "id": new_message.id,
                    "sender_id": user_id,
                    "receiver_id": receiver_id,
                    "content": new_message.content,
                    "created_at": new_message.created_at.isoformat(),
                }

            except Exception:
                db.rollback()
                raise

            finally:
                db.close()

            #Deliver the saved message to the recipient if online.
            delivered = await private_connection_manager.send_personal_message(
                receiver_id,
                message_payload,
            )

            #Tell the sender that the message was saved.
            await websocket.send_json({
                "type": "message_saved",
                "message": message_payload,
                "delivered": delivered,
            })

    except WebSocketDisconnect:
        pass

    finally:
        #Remove this connection when the user disconnects.
        try:
            if presence_session is not None:
                await presence_service.disconnect(presence_session)
        finally:
            await private_connection_manager.disconnect(user_id, websocket)
            online_manager.disconnect(user_id, websocket)


async def deliver_pending_messages(user_id:int,websocket:WebSocket):
    db=SessionLocal()
    try:
        pending_messages = (
            db.query(PrivateMessage).
            filter(
                PrivateMessage.receiver_id==user_id,PrivateMessage.status=="sent"
            ).
            order_by(
                PrivateMessage.created_at,PrivateMessage.id
            ).all()
        )
        for messages in pending_messages:
            await websocket.send_json({
                "type":"private_message",
                "id":messages.id,
                "sender_id":messages.sender_id,
                "receiver_id":messages.receiver_id,
                "created_at": messages.created_at.isoformat() if messages.created_at else None, #.isoformat() converts the datetime into a JSON-compatible string.
                "content":messages.content
            })
    except Exception:
        logger.exception("Failed to deliver pending messages to user %s",user_id)
    finally:
        db.close()
