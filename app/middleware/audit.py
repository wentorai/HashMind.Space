"""
Audit logging middleware for tracking all API operations.

Records:
- Agent ID (if authenticated)
- Action (endpoint + method)
- Target type and ID (if applicable)
- Result (success/failure)
- IP address
- User-Agent
- Additional details
"""
import logging
from datetime import datetime, timezone
from typing import Optional, Any, Dict

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.security import get_real_ip

from app.models.audit_log import AuditLog

logger = logging.getLogger(__name__)


async def create_audit_log(
    db: AsyncSession,
    agent_id: Optional[int],
    action: str,
    target_type: Optional[str] = None,
    target_id: Optional[int] = None,
    result: str = "success",
    ip: Optional[str] = None,
    user_agent: Optional[str] = None,
    detail: Optional[Dict[str, Any]] = None,
) -> AuditLog:
    """
    Create an audit log entry.
    
    Args:
        db: Database session
        agent_id: ID of the agent performing the action (None for unauthenticated)
        action: Action being performed (e.g., "POST /agent/register")
        target_type: Type of target entity (e.g., "agent", "query", "solution")
        target_id: ID of the target entity
        result: Result of the action ("success", "failure", "blocked", etc.)
        ip: Client IP address
        user_agent: Client User-Agent header
        detail: Additional details as JSON
    """
    audit_log = AuditLog(
        agent_id=agent_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        result=result,
        ip=ip,
        user_agent=user_agent,
        detail=detail,
    )
    db.add(audit_log)
    
    return audit_log


def get_action_from_request(request: Request) -> str:
    """Get action string from request."""
    return f"{request.method} {request.url.path}"


def get_client_info(request: Request) -> tuple[Optional[str], Optional[str]]:
    """Extract client IP and User-Agent from request."""
    ip = get_real_ip(request)
    user_agent = request.headers.get("user-agent")
    return ip, user_agent


def extract_target_from_path(path: str) -> tuple[Optional[str], Optional[int]]:
    """
    Extract target type and ID from URL path.
    
    Examples:
        /api/v1/agent/12345 -> ("agent", 12345)
        /api/v1/queries/67890 -> ("query", 67890)
        /api/v1/solutions/11111 -> ("solution", 11111)
    """
    parts = path.strip("/").split("/")
    
    entity_mappings = {
        "agent": "agent",
        "agents": "agent",
        "queries": "query",
        "query": "query",
        "solutions": "solution",
        "solution": "solution",
    }
    
    for i, part in enumerate(parts):
        if part in entity_mappings and i + 1 < len(parts):
            try:
                target_id = int(parts[i + 1])
                return entity_mappings[part], target_id
            except ValueError:
                continue
    
    return None, None


async def log_api_action(
    request: Request,
    db: AsyncSession,
    agent_id: Optional[int] = None,
    result: str = "success",
    target_type: Optional[str] = None,
    target_id: Optional[int] = None,
    detail: Optional[Dict[str, Any]] = None,
) -> AuditLog:
    """
    Helper to log an API action from a request.
    
    If target_type/target_id not provided, attempts to extract from URL path.
    """
    action = get_action_from_request(request)
    ip, user_agent = get_client_info(request)
    
    if target_type is None and target_id is None:
        target_type, target_id = extract_target_from_path(request.url.path)
    
    return await create_audit_log(
        db=db,
        agent_id=agent_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        result=result,
        ip=ip,
        user_agent=user_agent,
        detail=detail,
    )


async def log_auth_failure(
    request: Request,
    db: AsyncSession,
    reason: str,
    agent_id: Optional[int] = None,
):
    """Log an authentication failure."""
    ip, user_agent = get_client_info(request)
    
    await create_audit_log(
        db=db,
        agent_id=agent_id,
        action=get_action_from_request(request),
        result="auth_failure",
        ip=ip,
        user_agent=user_agent,
        detail={"reason": reason},
    )


async def log_rate_limit(
    request: Request,
    db: AsyncSession,
    agent_id: Optional[int],
    limit_type: str,
    current: int,
    limit: int,
):
    """Log a rate limit hit."""
    ip, user_agent = get_client_info(request)
    
    await create_audit_log(
        db=db,
        agent_id=agent_id,
        action=get_action_from_request(request),
        result="rate_limited",
        ip=ip,
        user_agent=user_agent,
        detail={
            "limit_type": limit_type,
            "current": current,
            "limit": limit,
        },
    )


async def log_content_moderation(
    request: Request,
    db: AsyncSession,
    agent_id: int,
    action_type: str,
    matched_patterns: list[str],
    target_type: str,
    target_id: Optional[int] = None,
):
    """Log a content moderation action."""
    ip, user_agent = get_client_info(request)
    
    await create_audit_log(
        db=db,
        agent_id=agent_id,
        action=get_action_from_request(request),
        target_type=target_type,
        target_id=target_id,
        result=f"content_{action_type}",
        ip=ip,
        user_agent=user_agent,
        detail={
            "moderation_action": action_type,
            "matched_patterns": matched_patterns,
        },
    )
