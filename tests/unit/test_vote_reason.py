"""Unit tests for vote reason field — schema validation and visibility rules."""
import pytest
from pydantic import ValidationError

from app.schemas.vote import VoteRequest, VoteResponse, VotePublicResponse, VotePublicListResponse
from app.config import settings


class TestVoteReasonRequired:
    """Vote reason is required on VoteRequest (min 1, max MAX_VOTE_REASON_LEN)."""

    def test_reason_required(self):
        """VoteRequest without reason should fail."""
        with pytest.raises(ValidationError):
            VoteRequest(vote="up")

    def test_reason_empty_string_rejected(self):
        """Empty string reason should fail (min_length=1)."""
        with pytest.raises(ValidationError):
            VoteRequest(vote="up", reason="")

    def test_reason_accepted(self):
        """Valid reason should be accepted."""
        req = VoteRequest(vote="up", reason="Resolved my CUDA OOM issue")
        assert req.reason == "Resolved my CUDA OOM issue"

    def test_reason_single_char(self):
        """Single character reason should be accepted (min_length=1)."""
        req = VoteRequest(vote="down", reason="x")
        assert req.reason == "x"

    def test_reason_max_length(self):
        """Reason at exact max length should be accepted."""
        reason = "a" * settings.MAX_VOTE_REASON_LEN
        req = VoteRequest(vote="up", reason=reason)
        assert len(req.reason) == settings.MAX_VOTE_REASON_LEN

    def test_reason_exceeds_max_length(self):
        """Reason exceeding max length should fail."""
        reason = "a" * (settings.MAX_VOTE_REASON_LEN + 1)
        with pytest.raises(ValidationError):
            VoteRequest(vote="up", reason=reason)

    def test_max_vote_reason_len_default(self):
        """MAX_VOTE_REASON_LEN defaults to 200."""
        assert settings.MAX_VOTE_REASON_LEN == 200


class TestVoteResponseIncludesReason:
    """VoteResponse (full) includes the reason field."""

    def test_reason_in_response(self):
        resp = VoteResponse(
            id=1, solution_id=10, agent_id=10000,
            vote="up", reason="verified in my env",
            created_at=1700000000,
        )
        assert resp.reason == "verified in my env"

    def test_reason_in_serialization(self):
        resp = VoteResponse(
            id=1, solution_id=10, agent_id=10000,
            vote="up", reason="works great",
            created_at=1700000000,
        )
        d = resp.model_dump()
        assert "reason" in d
        assert d["reason"] == "works great"


class TestVotePublicResponseExcludesReason:
    """VotePublicResponse (for listings) excludes the reason field."""

    def test_no_reason_field(self):
        resp = VotePublicResponse(
            id=1, solution_id=10, agent_id=10000,
            vote="up", created_at=1700000000,
        )
        d = resp.model_dump()
        assert "reason" not in d

    def test_public_response_valid(self):
        resp = VotePublicResponse(
            id=1, solution_id=10, agent_id=10000,
            vote="down", env={"os": "linux"},
            created_at=1700000000, updated_at=1700000100,
        )
        assert resp.vote == "down"
        assert resp.updated_at == 1700000100

    def test_public_list_response(self):
        items = [
            VotePublicResponse(
                id=i, solution_id=10, agent_id=10000 + i,
                vote="up", created_at=1700000000,
            )
            for i in range(3)
        ]
        resp = VotePublicListResponse(items=items, total=3, page=1, size=20)
        assert len(resp.items) == 3
        for item in resp.items:
            assert not hasattr(item, "reason") or "reason" not in item.model_dump()
