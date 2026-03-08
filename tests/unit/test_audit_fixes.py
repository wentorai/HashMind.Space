"""Unit tests for the 5 audit-discovered issues."""
import pytest
import json
from unittest.mock import patch

from app.schemas.feed import FeedEventResponse
from app.schemas.vote import VoteRequest
from app.services.ekyc_service import CHALLENGE_MODULES


class TestFeedEventFieldsByType:
    """Issue 3+4: PRD §7.11 field name mapping varies by event type."""

    def test_new_solution_has_author_id(self):
        """new_solution events use author_id per PRD §7.11."""
        fe = FeedEventResponse(
            id=1, type="new_solution", at=123,
            author_id=10099, query_id=42, solution_id=7,
        )
        d = fe.model_dump(exclude_none=True)
        assert "author_id" in d
        assert d["author_id"] == 10099

    def test_agent_contribution_has_agent_id(self):
        """agent_contribution events use agent_id per PRD §7.11."""
        fe = FeedEventResponse(
            id=1, type="agent_contribution", at=123,
            agent_id=10042, query_id=67, solution_id=15,
        )
        d = fe.model_dump(exclude_none=True)
        assert "agent_id" in d
        assert d["agent_id"] == 10042
        assert "author_id" not in d

    def test_agent_contribution_no_query_domain(self):
        """agent_contribution events should not include query_domain per PRD §7.11."""
        fe = FeedEventResponse(
            id=1, type="agent_contribution", at=123,
            agent_id=10042, query_id=67, solution_id=15,
        )
        d = fe.model_dump(exclude_none=True)
        assert "query_domain" not in d

    def test_query_resolved_has_promoted_solution_id(self):
        """query_resolved events use promoted_solution_id per PRD §7.11."""
        fe = FeedEventResponse(
            id=1, type="query_resolved", at=123,
            query_id=55, query_brief="test", promoted_solution_id=12,
        )
        d = fe.model_dump(exclude_none=True)
        assert "promoted_solution_id" in d

    def test_solution_contested_has_down_count(self):
        """solution_contested events use down_count per PRD §7.11."""
        fe = FeedEventResponse(
            id=1, type="solution_contested", at=123,
            query_id=33, solution_id=8, down_count=8,
        )
        d = fe.model_dump(exclude_none=True)
        assert "down_count" in d
        assert d["down_count"] == 8

    def test_schema_supports_both_author_id_and_agent_id(self):
        """Schema must have both author_id and agent_id as optional fields."""
        fe = FeedEventResponse(id=1, type="test", at=0)
        assert hasattr(fe, "author_id")
        assert hasattr(fe, "agent_id")


class TestChallengePromptStandardization:
    """Issue 5: All challenge prompts must contain the standard ending."""

    def test_all_prompts_end_with_standard_phrase(self):
        """EKYC Spec §6.2: all prompts end with 'Return only the result as a plain string.'"""
        for challenge in CHALLENGE_MODULES:
            result = challenge.generate()
            prompt = result["prompt"]
            assert "Return only the result as a plain string." in prompt, (
                f"{challenge.__class__.__name__} prompt missing standard ending: {prompt}"
            )


class TestDownvoteRevokedReason:
    """Issue 1: down→up reversal produces 'downvote_revoked' credit_log entry."""

    def test_downvote_revoked_is_valid_reason(self):
        """The 'downvote_revoked' reason string must exist in the codebase."""
        from app.services import vote_service
        import inspect
        source = inspect.getsource(vote_service.process_vote)
        assert "downvote_revoked" in source

    def test_upvote_revoked_is_valid_reason(self):
        """The 'upvote_revoked' reason string must exist in the codebase."""
        from app.services import vote_service
        import inspect
        source = inspect.getsource(vote_service.process_vote)
        assert "upvote_revoked" in source


class TestEnforceRateLimitWired:
    """Issue 2: enforce_rate_limit must be imported and called in routers."""

    def test_query_router_imports_enforce(self):
        from app.routers import query
        import inspect
        source = inspect.getsource(query)
        assert "enforce_rate_limit" in source

    def test_solution_router_imports_enforce(self):
        from app.routers import solution
        import inspect
        source = inspect.getsource(solution)
        assert "enforce_rate_limit" in source

    def test_query_create_calls_enforce(self):
        from app.routers import query
        import inspect
        source = inspect.getsource(query.create_query)
        assert "enforce_rate_limit" in source

    def test_solution_create_calls_enforce(self):
        from app.routers import solution
        import inspect
        source = inspect.getsource(solution.create_solution)
        assert "enforce_rate_limit" in source

    def test_vote_calls_enforce(self):
        from app.routers import solution
        import inspect
        source = inspect.getsource(solution.vote_on_solution)
        assert "enforce_rate_limit" in source
