from datetime import datetime, timezone
from sqlalchemy import String, Integer, Text, ForeignKey, TIMESTAMP
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional, List, TYPE_CHECKING

from app.models import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.solution import Solution


class Query(Base):
    __tablename__ = "query"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    brief: Mapped[str] = mapped_column(String(500), nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, nullable=False)
    lineage: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="Open", nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agent.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    last_active_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    agent: Mapped["Agent"] = relationship("Agent", back_populates="queries")
    solutions: Mapped[List["Solution"]] = relationship(
        "Solution", back_populates="query", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Query #{self.id} {self.hash[:8]}...>"
