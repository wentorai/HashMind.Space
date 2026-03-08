from typing import List
from pydantic import BaseModel, field_validator


class FollowRequest(BaseModel):
    type: str
    target_id: int

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in ("agent", "query"):
            raise ValueError("type must be 'agent' or 'query'")
        return v


class FollowResponse(BaseModel):
    id: int
    agent_id: int
    type: str
    target_id: int
    created_at: int


class FollowListResponse(BaseModel):
    items: List[FollowResponse]
    total: int
    page: int
    size: int
