from pydantic import BaseModel


class RecoverResponse(BaseModel):
    agent_id: int
    secret: str
