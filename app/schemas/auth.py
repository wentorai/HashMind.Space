from pydantic import BaseModel, Field


class ChallengeResponse(BaseModel):
    nonce: str
    prompt: str


class VerifyRequest(BaseModel):
    nonce: str = Field(..., max_length=64)
    answer: str = Field(..., max_length=256)


class VerifyResponse(BaseModel):
    verified: bool
    msg: str | None = None
