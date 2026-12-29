from pwdlib import PasswordHash
import os
import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, status
from fastapi import WebSocket
from datetime import datetime,timedelta,timezone

load_dotenv()
async def authenticate_websocket(websocket: WebSocket, token: str):
    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")

        if user_id is None:
            print("WebSocket authentication failed: missing sub claim")
            await websocket.close(code=1008)
            return None

        return int(user_id)

    except Exception as exc:
        print(f"WebSocket authentication failed: {type(exc).__name__}: {exc}")
        await websocket.close(code=1008)
        return None

password_hash = PasswordHash.recommended()
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM")

if not JWT_SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY is missing")

if len(JWT_SECRET_KEY) < 32:
    raise RuntimeError("JWT_SECRET_KEY must be at least 32 characters")

if JWT_ALGORITHM != "HS256":
    raise RuntimeError("Unsupported JWT algorithm")

def hash_password(password:str):
    return password_hash.hash(password)

def verify_password(password:str , hashed_password:str)->bool:
    return password_hash.verify(password,hashed_password)

ACCESS_TOKEN_EXPIRE_MINUTES = 30

def create_access_token(data: dict) -> str: #This makes each login token expire after 30 minutes.
    to_encode = data.copy()

    expire = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    to_encode.update({"exp": expire})

    token = jwt.encode(
        to_encode,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )

    return token

def decode_access_token(token: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM]
        )

        return payload

    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token"
        )
