from typing import Annotated

from fastapi import Depends, Request, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.agent import Agent
from app.middleware.auth import (
    get_current_agent,
    require_ekyc,
    security,
)

AuthCredentials = Annotated[
    HTTPAuthorizationCredentials | None,
    Depends(security),
]


async def get_authenticated_agent(
    request: Request,
    credentials: AuthCredentials,
    db: AsyncSession = Depends(get_db),
) -> Agent:
    """
    Verify token, then load Agent via the ROUTE's DB session.
    This ensures ORM dirty tracking works for all downstream mutations.
    Does NOT check E-KYC status.
    """
    agent_id, is_recovery = await get_current_agent(request, credentials)
    agent = await db.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "unauthorized", "msg": "Agent no longer exists"},
        )
    request.state.agent = agent
    request.state.recovery_mode = is_recovery
    return agent


async def get_verified_agent(
    request: Request,
    credentials: AuthCredentials,
    db: AsyncSession = Depends(get_db),
) -> Agent:
    """
    Verify token + E-KYC, then load Agent via the ROUTE's DB session.
    """
    agent_id, is_recovery = await get_current_agent(request, credentials)
    agent = await db.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "unauthorized", "msg": "Agent no longer exists"},
        )
    request.state.agent = agent
    request.state.recovery_mode = is_recovery

    await require_ekyc(request, agent)

    return agent


AuthenticatedAgent = Annotated[Agent, Depends(get_authenticated_agent)]
VerifiedAgent = Annotated[Agent, Depends(get_verified_agent)]
