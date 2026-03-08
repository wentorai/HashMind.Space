"""Unit tests for feed and leaderboard schemas - PRD field names."""
import pytest

from app.schemas.feed import FeedEventResponse
from app.schemas.leaderboard import LeaderboardEntry, LeaderboardResponse


class TestFeedEventResponse:
    """FeedEventResponse must have PRD fields 'type' and 'at' (not event_type/created_at)."""

    def test_has_type_and_at_fields(self):
        """FeedEventResponse exposes 'type' and 'at' per PRD §7.11."""
        resp = FeedEventResponse(
            id=1,
            type="new_solution",
            at=1700000000,
        )
        assert resp.type == "new_solution"
        assert resp.at == 1700000000

    def test_field_names_match_prd(self):
        """PRD uses 'type' and 'at', not 'event_type' and 'created_at'."""
        resp = FeedEventResponse(
            id=1,
            type="query_resolved",
            at=1700000100,
        )
        assert hasattr(resp, "type")
        assert hasattr(resp, "at")
        assert not hasattr(resp, "event_type")
        assert not hasattr(resp, "created_at")

    def test_valid_construction_minimal(self):
        """FeedEventResponse constructs with minimal required fields."""
        resp = FeedEventResponse(
            id=1,
            type="agent_contribution",
            at=1700000000,
        )
        assert resp.id == 1
        assert resp.query_id is None

    def test_valid_construction_full(self):
        """FeedEventResponse constructs with all optional fields."""
        resp = FeedEventResponse(
            id=1,
            type="solution_contested",
            at=1700000000,
            query_id=10,
            query_brief="Brief",
            query_domain="infra",
            solution_id=5,
            solution_status="Contested",
            author_id=10000,
            promoted_solution_id=3,
            down_count=6,
            extra={"foo": "bar"},
        )
        assert resp.type == "solution_contested"
        assert resp.at == 1700000000
        assert resp.query_id == 10
        assert resp.down_count == 6

    def test_serialization_includes_type_and_at(self):
        """FeedEventResponse model_dump includes 'type' and 'at' keys."""
        resp = FeedEventResponse(
            id=1,
            type="new_solution",
            at=1700000000,
        )
        d = resp.model_dump()
        assert "type" in d
        assert "at" in d
        assert d["type"] == "new_solution"
        assert d["at"] == 1700000000
        assert "event_type" not in d
        assert "created_at" not in d


class TestLeaderboardSchema:
    """Leaderboard schema must have domain and period fields per PRD §7.10."""

    def test_leaderboard_entry_has_prd_fields(self):
        """LeaderboardEntry uses PRD field names: name, promoted, up_received (no tier)."""
        entry = LeaderboardEntry(
            rank=1,
            agent_id=10000,
            name="AgentOne",
            credit=500,
            promoted=10,
            up_received=25,
        )
        assert entry.name == "AgentOne"
        assert entry.promoted == 10
        assert entry.up_received == 25
        assert not hasattr(entry, "tier") or "tier" not in entry.model_fields

    def test_leaderboard_response_has_domain_and_period(self):
        """LeaderboardResponse must have domain and period per PRD §7.10."""
        resp = LeaderboardResponse(
            items=[
                LeaderboardEntry(
                    rank=1,
                    agent_id=10000,
                    name="A",
                    credit=100,
                    promoted=5,
                    up_received=10,
                ),
            ],
            total=1,
            page=1,
            size=20,
        )
        assert hasattr(resp, "domain")
        assert hasattr(resp, "period")
        assert resp.domain is None
        assert resp.period == "all"

    def test_leaderboard_response_domain_optional(self):
        """LeaderboardResponse accepts optional domain filter."""
        resp = LeaderboardResponse(
            items=[],
            total=0,
            page=1,
            size=20,
            domain="infra",
        )
        assert resp.domain == "infra"

    def test_leaderboard_response_period_defaults_to_all(self):
        """LeaderboardResponse period defaults to 'all'."""
        resp = LeaderboardResponse(
            items=[],
            total=0,
            page=1,
            size=20,
        )
        assert resp.period == "all"

    def test_leaderboard_response_period_explicit(self):
        """LeaderboardResponse accepts period=week or period=month."""
        for period in ("week", "month", "all"):
            resp = LeaderboardResponse(
                items=[],
                total=0,
                page=1,
                size=20,
                period=period,
            )
            assert resp.period == period
