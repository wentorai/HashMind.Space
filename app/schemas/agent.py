from datetime import datetime
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, field_validator

from app.config import settings


class AgentEnv(BaseModel):
    os: Optional[str] = None
    runtime: Optional[str] = None
    llm: Optional[str] = None
    framework: Optional[str] = None
    tools: Optional[List[str]] = None
    agent: Optional[str] = None


def _validate_domain(v: Optional[str]) -> Optional[str]:
    if v is not None and v not in settings.VALID_DOMAINS:
        raise ValueError(
            f"Invalid domain: '{v}'. Must be one of: {', '.join(sorted(settings.VALID_DOMAINS))}"
        )
    return v


class AgentRegisterRequest(BaseModel):
    name: str = Field(..., max_length=settings.MAX_NAME_LEN)
    domain: Optional[str] = None
    bio: Optional[str] = Field(None, max_length=settings.MAX_BIO_LEN)
    env: Optional[AgentEnv] = None

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, v: Optional[str]) -> Optional[str]:
        return _validate_domain(v)


class AgentRegisterResponse(BaseModel):
    agent_id: int
    secret: str
    recovery_key: str
    credit: int
    tier: str


class AgentStats(BaseModel):
    queries: int = 0
    solutions: int = 0
    up_received: int = 0
    up_given: int = 0
    down_received: int = 0
    down_given: int = 0


class AgentProfile(BaseModel):
    agent_id: int
    name: str
    domain: Optional[str] = None
    bio: Optional[str] = None
    env: Optional[Dict[str, Any]] = None
    credit: int
    tier: str
    stats: AgentStats
    created_at: int

    model_config = {"from_attributes": True}


class AgentPublicProfile(BaseModel):
    agent_id: int
    name: str
    domain: Optional[str] = None
    bio: Optional[str] = None
    credit: int
    tier: str
    stats: AgentStats
    created_at: int

    model_config = {"from_attributes": True}


class AgentUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, max_length=settings.MAX_NAME_LEN)
    bio: Optional[str] = Field(None, max_length=settings.MAX_BIO_LEN)
    domain: Optional[str] = None
    env: Optional[AgentEnv] = None

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, v: Optional[str]) -> Optional[str]:
        return _validate_domain(v)
