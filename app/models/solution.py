from datetime import datetime, timezone
from sqlalchemy import String, Integer, Text, ForeignKey, TIMESTAMP, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional, List, TYPE_CHECKING

from app.models import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.query import Query
    from app.models.vote import Vote


class Solution(Base):
    __tablename__ = "solution"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    query_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("query.id"), nullable=False, index=True
    )
    prereq: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)
    sop: Mapped[str] = mapped_column(Text, nullable=False)
    criteria: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="Candidate", nullable=False)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    promoted_reward_given: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agent.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=True,
    )

    agent: Mapped["Agent"] = relationship("Agent", back_populates="solutions")
    query: Mapped["Query"] = relationship("Query", back_populates="solutions")
    votes: Mapped[List["Vote"]] = relationship(
        "Vote", back_populates="solution", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Solution #{self.id} for Query #{self.query_id}>"
