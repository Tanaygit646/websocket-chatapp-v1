from pydantic import BaseModel

class ChatMessage(BaseModel):
    type:str
    to:str
    content:str

