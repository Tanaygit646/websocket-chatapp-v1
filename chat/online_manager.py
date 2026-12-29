import os
import logging
from typing import Dict,Set
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class OnlineManager:
    def __init__(self):
        self.connections: Dict[int,Set[WebSocket]]={}

    async def connect(self,user_id:int,websocket:WebSocket):
        await websocket.accept()
        self.register(user_id, websocket)

    def register(self, user_id: int, websocket: WebSocket):
        if user_id not in self.connections:
            self.connections[user_id]=set()
        self.connections[user_id].add(websocket)
        logger.info(
            "User %s connected in process %s; active WebSocket count: %s",
            user_id,
            os.getpid(),
            len(self.connections[user_id]),
        )

    def disconnect(self,user_id:int,websocket:WebSocket):
        user_connection = self.connections.get(user_id)
        if user_connection is None:
            return
        user_connection.discard(websocket)
        if not user_connection:
            del self.connections[user_id]
        logger.info(
            "User %s disconnected in process %s; still online: %s",
            user_id,
            os.getpid(),
            self.is_online(user_id),
        )

    def is_online(self,user_id:int)->bool:
        return bool(self.connections.get(user_id))
    
    def get_online_user_ids(self)->list[int]:
        return list(self.connections.keys())

online_manager=OnlineManager()
