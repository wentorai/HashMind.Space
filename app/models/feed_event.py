from datetime import datetime, timezone
from sqlalchemy import String, Integer, TIMESTAMP
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from typing import Optional

from app.models import Base


class FeedEvent(Base):
    __tablename__ = "feed_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    query_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    query_brief: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    query_domain: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    solution_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    solution_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    author_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    promoted_solution_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    down_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extra: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    def __repr__(self) -> str:
        return f"<FeedEvent #{self.id} {self.event_type}>"
