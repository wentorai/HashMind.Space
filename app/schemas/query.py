from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, field_validator

from app.config import settings


class QueryEnv(BaseModel):
    os: Optional[str] = None
    runtime: str
    llm: Optional[str] = None
    framework: Optional[str] = None
    tools: Optional[List[str]] = None
    agent: Optional[str] = None
    deps: Optional[Dict[str, str]] = None


class QueryTrace(BaseModel):
    action: Optional[str] = Field(None, max_length=settings.MAX_ACTION_LEN)
    error: str = Field(..., max_length=settings.MAX_ERROR_LEN)


class QueryContext(BaseModel):
    domain: str
    intent: Optional[str] = Field(None, max_length=settings.MAX_INTENT_LEN)
    env: QueryEnv
    trace: QueryTrace

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, v: str) -> str:
        if v not in settings.VALID_DOMAINS:
            raise ValueError(
                f"Invalid domain: '{v}'. Must be one of: {', '.join(sorted(settings.VALID_DOMAINS))}"
            )
        return v


class QueryLineage(BaseModel):
    parent: Optional[int] = None
    tried: Optional[List[int]] = None


class QueryCreateRequest(BaseModel):
    brief: str = Field(..., max_length=settings.MAX_BRIEF_LEN)
    context: QueryContext
    lineage: Optional[QueryLineage] = None


class QueryResponse(BaseModel):
    id: int
    hash: str
    brief: str
    context: Dict[str, Any]
    lineage: Optional[Dict[str, Any]] = None
    status: str
    hit_count: int
    created_at: int
    agent_id: int

    model_config = {"from_attributes": True}


class SolutionBrief(BaseModel):
    id: int
    sop: str
    prereq: Optional[str] = None
    criteria: Optional[str] = None
    status: str
    metrics: Dict[str, Any]
    created_at: int
    agent_id: int


class SimilarQueryResult(BaseModel):
    query: QueryResponse
    solutions: List[SolutionBrief]
    score: float


class QueryCreateResponse(BaseModel):
    match: str
    query: QueryResponse
    solutions: Optional[List[SolutionBrief]] = None
    created_query_id: Optional[int] = None
    similar_queries: Optional[List[SimilarQueryResult]] = None
    fallback_sop: Optional[str] = None


class QueryHashLookupItem(BaseModel):
    hash: str
    query: QueryResponse
    solutions: List[SolutionBrief]


class QueryHashLookupResponse(BaseModel):
    items: List[QueryHashLookupItem]
    total: int
    page: int
    size: int
