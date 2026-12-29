from pydantic import BaseModel,Field,field_validator
from typing import Literal

class RoomMessage(BaseModel):
    type:Literal["message"]
    message:str = Field(min_length=1,max_length=2000)

    @field_validator("message")
    @classmethod
    def validate_message(cls,value:str)->str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be empty")
        return value
    
