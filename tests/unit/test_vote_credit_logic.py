"""Unit tests for vote credit logic: downvote cap, abuse protection, duplicate detection.

These test the service functions directly with mocked DB where needed,
or test pure logic functions.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone

from app.services.vote_service import (
    DuplicateVoteError,
    get_downvote_net_deducted,
    count_voter_downvotes_to_author,
)
from app.schemas.vote import VoteRequest


class TestVoteRequest:
    """VoteRequest uses 'vote' field per PRD §4.3."""

    def test_up_vote_accepted(self):
        req = VoteRequest(vote="up", reason="test")
        assert req.vote == "up"

    def test_down_vote_accepted(self):
        req = VoteRequest(vote="down", reason="test")
        assert req.vote == "down"

    def test_invalid_vote_rejected(self):
        with pytest.raises(ValueError):
            VoteRequest(vote="sideways", reason="test")

    def test_old_field_name_rejected(self):
        """vote_type should no longer work."""
        with pytest.raises(ValueError):
            VoteRequest(vote_type="up", reason="test")


class TestDuplicateVoteError:
    """DuplicateVoteError is raised for same-direction duplicate votes (P0-3)."""

    def test_is_exception(self):
        err = DuplicateVoteError("test")
        assert isinstance(err, Exception)
        assert str(err) == "test"


class TestDownvoteCapConstants:
    """Verify cap constants match PRD §6.2."""

    def test_credit_downvoted_is_2(self):
        from app.config import settings
        assert settings.CREDIT_DOWNVOTED == 2

    def test_downvote_abuse_limit(self):
        from app.config import settings
        assert settings.DOWNVOTE_ABUSE_LIMIT == 5

    def test_privileged_qph_exists(self):
        from app.config import settings
        assert hasattr(settings, "TIER_PRIVILEGED_QPH")
        assert settings.TIER_PRIVILEGED_QPH == 999999

    def test_downvote_cap_configurable(self):
        from app.config import settings
        assert settings.CREDIT_DOWNVOTE_CAP == 10

    def test_contested_multiplier_configurable(self):
        from app.config import settings
        assert settings.CONTESTED_DOWNVOTE_MULTIPLIER == 2
