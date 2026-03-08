from typing import List, Optional

from pydantic import BaseModel


class LeaderboardEntry(BaseModel):
    rank: int
    agent_id: int
    name: str
    credit: int
    promoted: int
    up_received: int


class LeaderboardResponse(BaseModel):
    items: List[LeaderboardEntry]
    total: int
    page: int
    size: int
    domain: Optional[str] = None
    period: str = "all"
