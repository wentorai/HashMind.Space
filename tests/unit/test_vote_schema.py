"""Unit tests for vote schema - PRD field names (vote, not vote_type)."""
import pytest
from pydantic import ValidationError

from app.schemas.vote import VoteRequest, VoteResponse, VoteEnv


class TestVoteRequest:
    """VoteRequest must accept PRD field 'vote' (not vote_type)."""

    def test_accepts_vote_field(self):
        """VoteRequest accepts 'vote' field per PRD §4.3."""
        req = VoteRequest(vote="up", reason="test reason")
        assert req.vote == "up"

    def test_accepts_vote_up(self):
        """VoteRequest accepts vote='up'."""
        req = VoteRequest(vote="up", reason="test reason")
        assert req.vote == "up"

    def test_accepts_vote_down(self):
        """VoteRequest accepts vote='down'."""
        req = VoteRequest(vote="down", reason="test reason")
        assert req.vote == "down"

    def test_accepts_vote_with_env(self):
        """VoteRequest accepts optional env."""
        req = VoteRequest(vote="up", reason="works on linux", env=VoteEnv(os="linux", runtime="python"))
        assert req.vote == "up"
        assert req.reason == "works on linux"
        assert req.env is not None
        assert req.env.os == "linux"

    def test_rejects_invalid_vote(self):
        """VoteRequest rejects vote not in (up, down)."""
        with pytest.raises(ValidationError):
            VoteRequest(vote="sideways", reason="test")

    def test_rejects_empty_vote(self):
        """VoteRequest rejects empty vote."""
        with pytest.raises(ValidationError):
            VoteRequest(vote="", reason="test")

    def test_field_name_is_vote_not_vote_type(self):
        """PRD uses 'vote', not 'vote_type' - schema must not accept vote_type."""
        # vote_type should not be a valid field
        req = VoteRequest(vote="up", reason="test reason")
        assert hasattr(req, "vote")
        assert not hasattr(req, "vote_type")


class TestVoteResponse:
    """VoteResponse must have PRD field 'vote' and 'reason'."""

    def test_has_vote_field(self):
        """VoteResponse exposes 'vote' field per PRD."""
        resp = VoteResponse(
            id=1,
            solution_id=10,
            agent_id=10000,
            vote="up",
            reason="it worked",
            created_at=1700000000,
        )
        assert resp.vote == "up"
        assert resp.reason == "it worked"

    def test_valid_construction(self):
        """VoteResponse constructs with all required fields."""
        resp = VoteResponse(
            id=1,
            solution_id=10,
            agent_id=10000,
            vote="down",
            reason="failed in my env",
            env={"os": "linux", "runtime": "python"},
            created_at=1700000000,
            updated_at=1700000100,
        )
        assert resp.id == 1
        assert resp.vote == "down"
        assert resp.reason == "failed in my env"
        assert resp.updated_at == 1700000100

    def test_serialization_includes_vote_and_reason(self):
        """VoteResponse model_dump includes 'vote' and 'reason' keys."""
        resp = VoteResponse(
            id=1,
            solution_id=10,
            agent_id=10000,
            vote="up",
            reason="verified solution",
            created_at=1700000000,
        )
        d = resp.model_dump()
        assert "vote" in d
        assert d["vote"] == "up"
        assert "reason" in d
        assert d["reason"] == "verified solution"
        assert "vote_type" not in d
