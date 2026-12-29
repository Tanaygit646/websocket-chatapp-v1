from sqlalchemy import String,ForeignKey,Text,DateTime  
from sqlalchemy.orm import Mapped,mapped_column
from .database import Base
from datetime import datetime

class User(Base):
    __tablename__="users"
    id: Mapped[int] = mapped_column(primary_key=True,index=True)
    username: Mapped[str] = mapped_column(String(50),unique=True,nullable=False)
    email: Mapped[str] = mapped_column(String(100),unique=True,nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255),nullable=False)

class FriendRequest(Base):
    __tablename__ = "friend_requests"
    id: Mapped[int] = mapped_column(primary_key=True,index=True)
    sender_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False
    )
    receiver_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False
    )

class PrivateMessage(Base):
    __tablename__ = "Private_Messages"

    id:Mapped[int] = mapped_column(
        primary_key=True,
        nullable=False
    )
    sender_id:Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False
    )

    receiver_id:Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False
    )

    content:Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    created_at:Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False
    )
    status: Mapped[str]=mapped_column(
        String(20),
        default="sent",
        nullable=False
    )
    
