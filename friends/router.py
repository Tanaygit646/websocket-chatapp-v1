from fastapi import HTTPException,APIRouter,Depends
from sqlalchemy.orm import Session
from database.database import get_db
from database.models import User,FriendRequest
from auth.dependencies import get_current_user
from random_chat.randomChatManager import random_match

router = APIRouter(prefix="/friends",tags=["Friends"])

@router.post("/requests/{receiver_id}")
async def send_friend_request(receiver_id:int , db:Session=Depends(get_db),current_user:User = Depends(get_current_user)):
    if receiver_id==current_user.id:
        raise HTTPException(
            status_code=400,
            detail="You cannot send request to yourself"
        )
    receiver = db.query(User).filter(User.id==receiver_id).first()
    if receiver is None:
        raise HTTPException(
            status_code=400,
            detail="User not found"
        )

    existing_request = (
        db.query(FriendRequest).
        filter(
            (
                (
                    (FriendRequest.sender_id == current_user.id)
                    & (FriendRequest.receiver_id == receiver_id)
                )
                |
                (
                    (FriendRequest.sender_id == receiver_id)
                    & (FriendRequest.receiver_id == current_user.id)
                )
            )
            & (FriendRequest.status.in_(("pending", "accepted")))
        )
        .order_by(FriendRequest.id.desc())
        .first()
    )
    if existing_request:
        if existing_request.status == "accepted":
            raise HTTPException(
                status_code=400,
                detail="User already in friend request"
            )
        if existing_request.status == "pending":
            raise HTTPException(
                status_code=400,
                detail="A pending friend request already exists"
            )
    request = FriendRequest(
        sender_id = current_user.id,
        receiver_id = receiver_id,
        status = "pending"
    )
    db.add(request)
    db.commit()
    db.refresh(request)

    await random_match.notify_user(
        receiver_id,
        {
            "type": "friend_request_received",
            "request_id": request.id,
            "sender_id": current_user.id,
            "sender_username": current_user.username,
            "message": f"{current_user.username} sent you a friend request.",
        },
    )

    return{
        "message":"Friend request sent successfully",
        "requst_id":request.id,
        "sender_id":request.sender_id,
        "receiver_id":request.receiver_id,
        "status":request.status
    }

@router.get("/requests/incoming")
def get_incoming_requests(db:Session=Depends(get_db) , current_user:User=Depends(get_current_user)):
    requests=(
        db.query(FriendRequest,User).join(User,FriendRequest.sender_id==User.id)
        .filter(FriendRequest.receiver_id==current_user.id,FriendRequest.status=="pending").all()
    )
    return[
        {
            "request_id": request.id,
            "sender_id": sender.id,
            "sender_username": sender.username,
            "status": request.status,
        }
        for request, sender in requests
    ]

@router.put("/requests/{request_id}/accept")
def accept_friend_request(request_id:int,db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    friend_request=(
        db.query(FriendRequest).filter(
            FriendRequest.id==request_id,
            FriendRequest.receiver_id==current_user.id,
            FriendRequest.status=="pending"
        ).first()
    )
    if friend_request is None:
        raise HTTPException(
            status_code=404,
            detail="Pending friend request is not found"
        )
    friend_request.status="accepted"
    db.commit()
    db.refresh(friend_request)
    return{
        "message":"Friend Request accepted",
        "request_id":friend_request.id,
        "status":friend_request.status
    }

@router.put("/requests/{request_id}/reject")
def accept_friend_request(request_id:int,db:Session=Depends(get_db),current_user:User=Depends(get_current_user)):
    friend_request=(
        db.query(FriendRequest).filter(
            FriendRequest.id==request_id,
            FriendRequest.receiver_id==current_user.id,
            FriendRequest.status=="pending"
        ).first()
    )
    if friend_request is None:
        raise HTTPException(
            status_code=404,
            detail="Pending friend request is not found"
        )
    friend_request.status="rejected"
    db.commit()
    db.refresh(friend_request)
    return{
        "message":"Friend Request accepted",
        "request_id":friend_request.id,
        "status":friend_request.status
    }
@router.get("/")
def get_friends(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Find all accepted requests involving the current user
    friendships = (
        db.query(FriendRequest)
        .filter(
            (
                FriendRequest.sender_id == current_user.id
            )
            |
            (
                FriendRequest.receiver_id == current_user.id
            ),
            FriendRequest.status == "accepted",
        )
        .all()
    )

    friends = []

    for friendship in friendships:
        # Determine the other user's ID
        if friendship.sender_id == current_user.id:
            friend_id = friendship.receiver_id
        else:
            friend_id = friendship.sender_id

        # Fetch the friend's user details
        friend = db.query(User).filter(User.id == friend_id).first()

        if friend:
            friends.append({
                "id": friend.id,
                "username": friend.username,
                "email": friend.email,
            })

    return friends