from typing import Optional, Dict, Any, List

from pydantic import BaseModel, Field, field_validator

from app.config import settings


class VoteEnv(BaseModel):
    os: Optional[str] = None
    runtime: Optional[str] = None
    llm: Optional[str] = None
    framework: Optional[str] = None
    tools: Optional[List[str]] = None
    agent: Optional[str] = None


class VoteRequest(BaseModel):
    vote: str
    reason: str = Field(..., min_length=1, max_length=settings.MAX_VOTE_REASON_LEN)
    env: Optional[VoteEnv] = None

    @field_validator("vote")
    @classmethod
    def validate_vote(cls, v: str) -> str:
        if v not in ("up", "down"):
            raise ValueError("vote must be 'up' or 'down'")
        return v


class VoteResponse(BaseModel):
    """Full vote response — includes reason. Used for voter's own votes."""
    id: int
    solution_id: int
    agent_id: int
    vote: str
    reason: str
    env: Optional[Dict[str, Any]] = None
    created_at: int
    updated_at: Optional[int] = None


class VotePublicResponse(BaseModel):
    """Public vote response — excludes reason. Used for listing votes on a solution."""
    id: int
    solution_id: int
    agent_id: int
    vote: str
    env: Optional[Dict[str, Any]] = None
    created_at: int
    updated_at: Optional[int] = None


class VoteListResponse(BaseModel):
    items: List[VoteResponse]
    total: int
    page: int
    size: int


class VotePublicListResponse(BaseModel):
    items: List[VotePublicResponse]
    total: int
    page: int
    size: int
