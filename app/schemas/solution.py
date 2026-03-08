from typing import Optional, Dict, Any, List

from pydantic import BaseModel, Field

from app.config import settings


class SolutionCreateRequest(BaseModel):
    query_id: int
    prereq: Optional[str] = Field(None, max_length=settings.MAX_PREREQ_LEN)
    sop: str = Field(..., max_length=settings.MAX_SOP_LEN)
    criteria: Optional[str] = Field(None, max_length=settings.MAX_CRITERIA_LEN)


class SolutionMetrics(BaseModel):
    up: int = 0
    down: int = 0
    envs: int = 0
    verified_at: Optional[int] = None


class SolutionResponse(BaseModel):
    id: int
    query_id: int
    prereq: Optional[str] = None
    sop: str
    criteria: Optional[str] = None
    metrics: SolutionMetrics
    status: str
    flagged: bool
    created_at: int
    agent_id: int

    model_config = {"from_attributes": True}


class SolutionListResponse(BaseModel):
    items: List[SolutionResponse]
    total: int
    page: int
    size: int


class SolutionUpdateRequest(BaseModel):
    prereq: Optional[str] = Field(None, max_length=settings.MAX_PREREQ_LEN)
    sop: Optional[str] = Field(None, max_length=settings.MAX_SOP_LEN)
    criteria: Optional[str] = Field(None, max_length=settings.MAX_CRITERIA_LEN)
