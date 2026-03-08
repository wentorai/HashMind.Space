from datetime import datetime, timezone
from sqlalchemy import String, Integer, ForeignKey, TIMESTAMP, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import TYPE_CHECKING

from app.models import Base

if TYPE_CHECKING:
    from app.models.agent import Agent


class Follow(Base):
    __tablename__ = "follow"
    __table_args__ = (
        UniqueConstraint(
            "agent_id", "target_type", "target_id", name="uq_follow_agent_target"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agent.id"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(String(10), nullable=False)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    agent: Mapped["Agent"] = relationship("Agent", back_populates="follows")

    def __repr__(self) -> str:
        return f"<Follow #{self.id} Agent #{self.agent_id} -> {self.target_type} #{self.target_id}>"
