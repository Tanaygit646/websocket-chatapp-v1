from pydantic import BaseModel

class RandomMessage(BaseModel):
    type:str
    content:str = ""
