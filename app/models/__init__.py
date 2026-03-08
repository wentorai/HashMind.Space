from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import MetaData

naming_convention = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=naming_convention)


from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.models.follow import Follow
from app.models.credit_log import CreditLog
from app.models.audit_log import AuditLog
from app.models.feed_event import FeedEvent

__all__ = [
    "Base",
    "Agent",
    "Query",
    "Solution",
    "Vote",
    "Follow",
    "CreditLog",
    "AuditLog",
    "FeedEvent",
]
