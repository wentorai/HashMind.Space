from typing import List, Tuple

from sqlalchemy import select, func, update, case
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.credit_log import CreditLog
from app.config import settings


def get_tier(credit: int) -> str:
    if credit >= settings.TIER_PRIVILEGED_MIN:
        return "privileged"
    elif credit > settings.TIER_ROOKIE_MAX:
        return "contributor"
    return "rookie"


async def add_credit(
    db: AsyncSession,
    agent: Agent,
    delta: int,
    reason: str,
    ref_type: str | None = None,
    ref_id: int | None = None,
) -> int:
    """
    Atomically update agent credit at the database level to prevent
    lost updates under concurrent requests. Then refresh the ORM object.
    """
    floor = settings.CREDIT_FLOOR
    result = await db.execute(
        update(Agent)
        .where(Agent.id == agent.id)
        .values(
            credit=case(
                (Agent.credit + delta < floor, floor),
                else_=Agent.credit + delta,
            )
        )
        .returning(Agent.credit)
    )
    new_balance = result.scalar_one()
    agent.credit = new_balance

    credit_log = CreditLog(
        agent_id=agent.id,
        delta=delta,
        reason=reason,
        ref_type=ref_type,
        ref_id=ref_id,
        balance_after=new_balance,
    )
    db.add(credit_log)

    return new_balance


async def get_credit_logs(
    db: AsyncSession,
    agent_id: int,
    page: int = 1,
    size: int = 20,
) -> Tuple[List[CreditLog], int]:
    """Get credit logs for an agent with pagination."""
    total = await db.scalar(
        select(func.count(CreditLog.id)).where(CreditLog.agent_id == agent_id)
    ) or 0
    
    result = await db.execute(
        select(CreditLog)
        .where(CreditLog.agent_id == agent_id)
        .order_by(CreditLog.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    logs = list(result.scalars().all())
    
    return logs, total
