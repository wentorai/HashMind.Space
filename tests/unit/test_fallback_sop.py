"""Tests for fallback SOP logic in query_service."""

import pytest
from unittest.mock import patch, AsyncMock, MagicMock

from app.services.query_service import build_query_create_response, FALLBACK_SOP
from app.schemas.query import SimilarQueryResult, SolutionBrief, QueryResponse


def _make_query(query_id: int = 42):
    """Create a mock Query ORM object."""
    from datetime import datetime, timezone

    q = MagicMock()
    q.id = query_id
    q.hash = "abc123"
    q.brief = "test query"
    q.context = {"domain": "Coding"}
    q.lineage = None
    q.status = "Open"
    q.hit_count = 1
    q.agent_id = 10001
    q.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return q


def _make_similar_result(has_solutions: bool = True) -> SimilarQueryResult:
    """Create a SimilarQueryResult with or without solutions."""
    query_resp = QueryResponse(
        id=99,
        hash="def456",
        brief="similar q",
        context={"domain": "Coding"},
        lineage=None,
        status="Open",
        hit_count=1,
        created_at=1704067200,
        agent_id=10002,
    )
    solutions = []
    if has_solutions:
        solutions = [
            SolutionBrief(
                id=1,
                sop="do this",
                prereq=None,
                criteria=None,
                status="Candidate",
                metrics={"up": 0, "down": 0, "envs": 0, "verified_at": None},
                created_at=1704067200,
                agent_id=10003,
            )
        ]
    return SimilarQueryResult(query=query_resp, solutions=solutions, score=20.0)


@pytest.mark.asyncio
async def test_fallback_sop_on_match_none():
    """match='none' should include fallback_sop with correct query_id."""
    db = AsyncMock()
    query = _make_query(query_id=42)

    result = await build_query_create_response(
        db, "none", query, None, "rookie"
    )

    assert result["fallback_sop"] is not None
    assert "query #42" in result["fallback_sop"]
    assert "{query_id}" not in result["fallback_sop"]


@pytest.mark.asyncio
async def test_fallback_sop_on_similar_no_solutions():
    """match='similar' with no solutions should include fallback_sop."""
    db = AsyncMock()
    query = _make_query(query_id=55)

    # Patch get_query_by_id to return a mock query for the similar result
    similar_result = _make_similar_result(has_solutions=False)
    sim_query_mock = _make_query(query_id=99)

    with patch(
        "app.services.query_service.get_query_by_id",
        new_callable=AsyncMock,
        return_value=sim_query_mock,
    ), patch(
        "app.services.query_service.get_solutions_for_query",
        new_callable=AsyncMock,
        return_value=[],
    ), patch(
        "app.services.query_service.get_solution_metrics_batch",
        new_callable=AsyncMock,
        return_value={},
    ):
        result = await build_query_create_response(
            db,
            "similar",
            query,
            [{"query_id": 99, "score": 20.0, "runtime": "python_3.11"}],
            "rookie",
        )

    assert result["fallback_sop"] is not None
    assert "query #55" in result["fallback_sop"]


@pytest.mark.asyncio
async def test_fallback_sop_on_similar_with_solutions():
    """match='similar' with solutions should NOT include fallback_sop."""
    from datetime import datetime, timezone

    db = AsyncMock()
    query = _make_query(query_id=60)

    sol = MagicMock()
    sol.id = 1
    sol.sop = "do this"
    sol.prereq = None
    sol.criteria = None
    sol.status = "Candidate"
    sol.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    sol.agent_id = 10003

    metrics_mock = MagicMock()
    metrics_mock.up = 0
    metrics_mock.down = 0
    metrics_mock.envs = 0
    metrics_mock.verified_at = None
    metrics_mock.model_dump.return_value = {
        "up": 0, "down": 0, "envs": 0, "verified_at": None
    }

    sim_query_mock = _make_query(query_id=99)

    with patch(
        "app.services.query_service.get_query_by_id",
        new_callable=AsyncMock,
        return_value=sim_query_mock,
    ), patch(
        "app.services.query_service.get_solutions_for_query",
        new_callable=AsyncMock,
        return_value=[sol],
    ), patch(
        "app.services.query_service.get_solution_metrics_batch",
        new_callable=AsyncMock,
        return_value={1: metrics_mock},
    ):
        result = await build_query_create_response(
            db,
            "similar",
            query,
            [{"query_id": 99, "score": 20.0, "runtime": "python_3.11"}],
            "rookie",
        )

    assert result.get("fallback_sop") is None


@pytest.mark.asyncio
async def test_fallback_sop_on_exact_match():
    """match='exact' should NOT include fallback_sop."""
    from datetime import datetime, timezone

    db = AsyncMock()
    query = _make_query(query_id=70)

    sol = MagicMock()
    sol.id = 1
    sol.sop = "do this"
    sol.prereq = None
    sol.criteria = None
    sol.status = "Promoted"
    sol.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    sol.agent_id = 10003

    metrics_mock = MagicMock()
    metrics_mock.up = 3
    metrics_mock.down = 0
    metrics_mock.envs = 3
    metrics_mock.verified_at = None
    metrics_mock.model_dump.return_value = {
        "up": 3, "down": 0, "envs": 3, "verified_at": None
    }

    with patch(
        "app.services.query_service.get_solutions_for_query",
        new_callable=AsyncMock,
        return_value=[sol],
    ), patch(
        "app.services.query_service.get_solution_metrics_batch",
        new_callable=AsyncMock,
        return_value={1: metrics_mock},
    ):
        result = await build_query_create_response(
            db, "exact", query, None, "rookie"
        )

    assert result.get("fallback_sop") is None


@pytest.mark.asyncio
async def test_fallback_sop_disabled():
    """FALLBACK_SOP_ENABLED=False should suppress fallback_sop."""
    db = AsyncMock()
    query = _make_query(query_id=80)

    with patch("app.services.query_service.settings") as mock_settings:
        mock_settings.FALLBACK_SOP_ENABLED = False
        result = await build_query_create_response(
            db, "none", query, None, "rookie"
        )

    assert result.get("fallback_sop") is None


@pytest.mark.asyncio
async def test_fallback_sop_query_id_replacement():
    """fallback_sop must replace {query_id} placeholder with actual ID."""
    db = AsyncMock()
    query = _make_query(query_id=12345)

    result = await build_query_create_response(
        db, "none", query, None, "contributor"
    )

    sop = result["fallback_sop"]
    assert "query #12345" in sop
    assert "POST /solutions  { \"query_id\": 12345" in sop
    assert "{query_id}" not in sop
