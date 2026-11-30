from pydantic import BaseModel


class TokenData(BaseModel):
    user_id: str
    email: str
    role: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
