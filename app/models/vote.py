from datetime import datetime, timezone
from sqlalchemy import String, Integer, ForeignKey, TIMESTAMP, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional, TYPE_CHECKING

from app.models import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.solution import Solution


class Vote(Base):
    __tablename__ = "vote"
    __table_args__ = (
        UniqueConstraint("solution_id", "agent_id", name="uq_vote_solution_agent"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    solution_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("solution.id"), nullable=False, index=True
    )
    agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agent.id"), nullable=False, index=True
    )
    vote_type: Mapped[str] = mapped_column(String(4), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    env: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    voter_credit_at_vote: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=True,
    )

    agent: Mapped["Agent"] = relationship("Agent", back_populates="votes")
    solution: Mapped["Solution"] = relationship("Solution", back_populates="votes")

    def __repr__(self) -> str:
        return f"<Vote #{self.id} {self.vote_type} on Solution #{self.solution_id}>"
