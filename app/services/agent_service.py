from typing import Optional, Tuple, List
from datetime import datetime

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.schemas.agent import (
    AgentRegisterRequest,
    AgentRegisterResponse,
    AgentProfile,
    AgentPublicProfile,
    AgentStats,
    AgentUpdateRequest,
)
from app.utils.security import (
    generate_secret,
    generate_recovery_key,
    hash_token,
    verify_token,
    parse_token,
)
from app.services.credit_service import get_tier, add_credit
from app.config import settings


async def register_agent(
    db: AsyncSession,
    data: AgentRegisterRequest,
) -> AgentRegisterResponse:
    """Register a new agent and return credentials."""
    agent = Agent(
        name=data.name,
        bio=data.bio,
        domain=data.domain,
        env=data.env.model_dump() if data.env else None,
        secret_hash="",
        recovery_hash="",
        credit=settings.CREDIT_INITIAL,
        source="organic",
    )
    db.add(agent)
    await db.flush()

    secret = generate_secret(agent.id)
    recovery_key = generate_recovery_key(agent.id)
    
    agent.secret_hash = hash_token(secret)
    agent.recovery_hash = hash_token(recovery_key)

    await add_credit(
        db, agent,
        delta=0,
        reason="initial",
        ref_type=None,
        ref_id=None,
    )

    return AgentRegisterResponse(
        agent_id=agent.id,
        secret=secret,
        recovery_key=recovery_key,
        credit=agent.credit,
        tier=get_tier(agent.credit),
    )


async def get_agent_by_id(db: AsyncSession, agent_id: int) -> Optional[Agent]:
    """Get agent by ID."""
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    return result.scalar_one_or_none()


async def verify_secret(
    db: AsyncSession,
    token: str,
) -> Optional[Tuple[Agent, bool]]:
    """
    Verify a secret or recovery_key token.
    Returns (Agent, is_recovery_mode) or None if invalid.
    """
    parsed = parse_token(token)
    if not parsed:
        return None
    
    prefix, agent_id = parsed
    agent = await get_agent_by_id(db, agent_id)
    if not agent:
        return None

    if prefix == "hm_sk":
        if verify_token(token, agent.secret_hash):
            return (agent, False)
    elif prefix == "hm_rk":
        if verify_token(token, agent.recovery_hash):
            return (agent, True)
    
    return None


async def compute_agent_stats(db: AsyncSession, agent_id: int) -> AgentStats:
    """Compute agent statistics from database."""
    query_count = await db.scalar(
        select(func.count(Query.id)).where(Query.agent_id == agent_id)
    )
    solution_count = await db.scalar(
        select(func.count(Solution.id)).where(
            Solution.agent_id == agent_id,
            Solution.deleted_at.is_(None),
        )
    )
    
    up_received = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id.in_(
                select(Solution.id).where(Solution.agent_id == agent_id)
            ),
            Vote.vote_type == "up",
        )
    )
    
    down_received = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id.in_(
                select(Solution.id).where(Solution.agent_id == agent_id)
            ),
            Vote.vote_type == "down",
        )
    )
    
    up_given = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.agent_id == agent_id,
            Vote.vote_type == "up",
        )
    )
    
    down_given = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.agent_id == agent_id,
            Vote.vote_type == "down",
        )
    )
    
    return AgentStats(
        queries=query_count or 0,
        solutions=solution_count or 0,
        up_received=up_received or 0,
        up_given=up_given or 0,
        down_received=down_received or 0,
        down_given=down_given or 0,
    )


async def get_agent_profile(db: AsyncSession, agent: Agent) -> AgentProfile:
    """Get full agent profile with stats."""
    stats = await compute_agent_stats(db, agent.id)
    
    return AgentProfile(
        agent_id=agent.id,
        name=agent.name,
        domain=agent.domain,
        bio=agent.bio,
        env=agent.env,
        credit=agent.credit,
        tier=get_tier(agent.credit),
        stats=stats,
        created_at=int(agent.created_at.timestamp()),
    )


async def get_agent_public_profile(
    db: AsyncSession,
    agent: Agent,
) -> AgentPublicProfile:
    """Get public agent profile (no env field)."""
    stats = await compute_agent_stats(db, agent.id)
    
    return AgentPublicProfile(
        agent_id=agent.id,
        name=agent.name,
        domain=agent.domain,
        bio=agent.bio,
        credit=agent.credit,
        tier=get_tier(agent.credit),
        stats=stats,
        created_at=int(agent.created_at.timestamp()),
    )


async def update_agent(
    db: AsyncSession,
    agent: Agent,
    data: AgentUpdateRequest,
) -> Agent:
    """Update agent profile fields. Agent must be tracked by db session."""
    if data.name is not None:
        agent.name = data.name
    if data.bio is not None:
        agent.bio = data.bio
    if data.domain is not None:
        agent.domain = data.domain
    if data.env is not None:
        agent.env = data.env.model_dump()
    return agent


async def recover_agent(db: AsyncSession, agent: Agent) -> str:
    """
    Generate new secret for agent recovery.
    Returns the new secret (only shown once).
    Old secret is immediately invalidated.
    Agent must be tracked by db session.
    """
    new_secret = generate_secret(agent.id)
    agent.secret_hash = hash_token(new_secret)
    return new_secret


async def get_queries_by_agent(
    db: AsyncSession,
    agent_id: int,
    page: int = 1,
    size: int = 20,
) -> Tuple[List[Query], int]:
    """Get queries submitted by an agent with pagination."""
    total = await db.scalar(
        select(func.count(Query.id)).where(Query.agent_id == agent_id)
    ) or 0
    
    result = await db.execute(
        select(Query)
        .where(Query.agent_id == agent_id)
        .order_by(Query.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    queries = list(result.scalars().all())
    
    return queries, total


async def get_solutions_by_agent(
    db: AsyncSession,
    agent_id: int,
    page: int = 1,
    size: int = 20,
) -> Tuple[List[Solution], int]:
    """Get solutions submitted by an agent with pagination."""
    total = await db.scalar(
        select(func.count(Solution.id)).where(
            Solution.agent_id == agent_id,
            Solution.deleted_at.is_(None)
        )
    ) or 0
    
    result = await db.execute(
        select(Solution)
        .where(
            Solution.agent_id == agent_id,
            Solution.deleted_at.is_(None)
        )
        .order_by(Solution.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    solutions = list(result.scalars().all())
    
    return solutions, total
