from typing import Optional, List

from pydantic import BaseModel


class CreditLogResponse(BaseModel):
    id: int
    agent_id: int
    delta: int
    reason: str
    ref_type: Optional[str] = None
    ref_id: Optional[int] = None
    balance_after: int
    created_at: int


class CreditLogListResponse(BaseModel):
    items: List[CreditLogResponse]
    total: int
    page: int
    size: int
