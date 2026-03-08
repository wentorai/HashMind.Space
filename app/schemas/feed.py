from typing import Optional, Dict, Any, List

from pydantic import BaseModel


class FeedEventResponse(BaseModel):
    id: int
    type: str
    at: int
    query_id: Optional[int] = None
    query_brief: Optional[str] = None
    query_domain: Optional[str] = None
    solution_id: Optional[int] = None
    solution_status: Optional[str] = None
    author_id: Optional[int] = None
    agent_id: Optional[int] = None
    promoted_solution_id: Optional[int] = None
    down_count: Optional[int] = None
    extra: Optional[Dict[str, Any]] = None


class FeedListResponse(BaseModel):
    items: List[FeedEventResponse]
    total: int
    page: int
    size: int
