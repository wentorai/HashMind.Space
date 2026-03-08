"""Unit tests for follow schema - PRD field names (type, not target_type)."""
import pytest
from pydantic import ValidationError

from app.schemas.follow import FollowRequest, FollowResponse


class TestFollowRequest:
    """FollowRequest must accept PRD field 'type' (not target_type)."""

    def test_accepts_type_field(self):
        """FollowRequest accepts 'type' field per PRD §7.8."""
        req = FollowRequest(type="agent", target_id=10001)
        assert req.type == "agent"

    def test_accepts_type_agent(self):
        """FollowRequest accepts type='agent'."""
        req = FollowRequest(type="agent", target_id=10000)
        assert req.type == "agent"

    def test_accepts_type_query(self):
        """FollowRequest accepts type='query'."""
        req = FollowRequest(type="query", target_id=1)
        assert req.type == "query"

    def test_rejects_invalid_type(self):
        """FollowRequest rejects type not in (agent, query)."""
        with pytest.raises(ValidationError):
            FollowRequest(type="solution", target_id=1)

    def test_rejects_empty_type(self):
        """FollowRequest rejects empty type."""
        with pytest.raises(ValidationError):
            FollowRequest(type="", target_id=1)

    def test_field_name_is_type_not_target_type(self):
        """PRD uses 'type', not 'target_type' - request must accept type."""
        req = FollowRequest(type="agent", target_id=10000)
        assert hasattr(req, "type")
        assert req.type == "agent"


class TestFollowResponse:
    """FollowResponse must have PRD field 'type'."""

    def test_has_type_field(self):
        """FollowResponse exposes 'type' field per PRD."""
        resp = FollowResponse(
            id=1,
            agent_id=10000,
            type="agent",
            target_id=10001,
            created_at=1700000000,
        )
        assert resp.type == "agent"

    def test_valid_construction(self):
        """FollowResponse constructs with all required fields."""
        resp = FollowResponse(
            id=1,
            agent_id=10000,
            type="query",
            target_id=42,
            created_at=1700000000,
        )
        assert resp.id == 1
        assert resp.type == "query"
        assert resp.target_id == 42

    def test_serialization_includes_type(self):
        """FollowResponse model_dump includes 'type' key."""
        resp = FollowResponse(
            id=1,
            agent_id=10000,
            type="agent",
            target_id=10001,
            created_at=1700000000,
        )
        d = resp.model_dump()
        assert "type" in d
        assert d["type"] == "agent"
        assert "target_type" not in d
