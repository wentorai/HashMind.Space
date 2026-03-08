"""Integration tests for Solution status machine transitions."""
import pytest
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.services.vote_service import (
    check_promoted_condition,
    check_contested_condition,
    update_solution_status,
    process_vote,
)
from app.schemas.vote import VoteRequest
from app.utils.security import generate_secret, hash_token
from app.config import settings


async def make_agent(db: AsyncSession, name: str, credit: int = 60) -> Agent:
    agent = Agent(
        name=name, secret_hash="x", recovery_hash="x",
        credit=credit, source="organic",
    )
    db.add(agent)
    await db.flush()
    return agent


async def make_query_solution(db: AsyncSession, author: Agent) -> tuple[Query, Solution]:
    q = Query(
        hash="testhash", brief="test", context={"domain": "Coding", "env": {"runtime": "python_3.11"}, "trace": {"error": "err"}},
        status="Open", hit_count=1, agent_id=author.id,
    )
    db.add(q)
    await db.flush()
    s = Solution(query_id=q.id, sop="test", status="Candidate", agent_id=author.id)
    db.add(s)
    await db.flush()
    return q, s


@pytest.mark.asyncio
class TestCandidateToPromoted:
    """Candidate -> Promoted: >= PROMOTE_MIN_ENVS unique (os, runtime) from Credit>=50 voters."""

    async def test_promoted_with_3_unique_envs(self, test_db: AsyncSession):
        author = await make_agent(test_db, "author", credit=10)
        q, sol = await make_query_solution(test_db, author)

        envs = [
            {"os": "linux", "runtime": "python_3.10"},
            {"os": "macos", "runtime": "python_3.11"},
            {"os": "windows", "runtime": "node_18"},
        ]
        for i, env in enumerate(envs):
            voter = await make_agent(test_db, f"voter_{i}", credit=60)
            vote = Vote(
                solution_id=sol.id, agent_id=voter.id, vote_type="up",
                env=env, voter_credit_at_vote=60,
            )
            test_db.add(vote)
        await test_db.flush()

        assert await check_promoted_condition(test_db, sol.id) is True

    async def test_not_promoted_with_low_credit_voters(self, test_db: AsyncSession):
        author = await make_agent(test_db, "author", credit=10)
        q, sol = await make_query_solution(test_db, author)

        envs = [
            {"os": "linux", "runtime": "python_3.10"},
            {"os": "macos", "runtime": "python_3.11"},
            {"os": "windows", "runtime": "node_18"},
        ]
        for i, env in enumerate(envs):
            voter = await make_agent(test_db, f"voter_{i}", credit=30)
            vote = Vote(
                solution_id=sol.id, agent_id=voter.id, vote_type="up",
                env=env, voter_credit_at_vote=30,
            )
            test_db.add(vote)
        await test_db.flush()

        assert await check_promoted_condition(test_db, sol.id) is False

    async def test_not_promoted_with_duplicate_envs(self, test_db: AsyncSession):
        author = await make_agent(test_db, "author", credit=10)
        q, sol = await make_query_solution(test_db, author)

        for i in range(5):
            voter = await make_agent(test_db, f"voter_{i}", credit=60)
            vote = Vote(
                solution_id=sol.id, agent_id=voter.id, vote_type="up",
                env={"os": "linux", "runtime": "python_3.11"},
                voter_credit_at_vote=60,
            )
            test_db.add(vote)
        await test_db.flush()

        assert await check_promoted_condition(test_db, sol.id) is False


@pytest.mark.asyncio
class TestPromotedToContested:
    """Promoted -> Contested: 24h downs > ups*2, total downs >= 5."""

    async def test_contested_condition(self, test_db: AsyncSession):
        author = await make_agent(test_db, "author", credit=10)
        q, sol = await make_query_solution(test_db, author)
        sol.status = "Promoted"

        for i in range(1):
            voter = await make_agent(test_db, f"up_{i}", credit=60)
            test_db.add(Vote(
                solution_id=sol.id, agent_id=voter.id, vote_type="up",
                voter_credit_at_vote=60,
            ))

        for i in range(6):
            voter = await make_agent(test_db, f"down_{i}", credit=60)
            test_db.add(Vote(
                solution_id=sol.id, agent_id=voter.id, vote_type="down",
                voter_credit_at_vote=60,
            ))
        await test_db.flush()

        assert await check_contested_condition(test_db, sol.id) is True

    async def test_not_contested_below_min_downvotes(self, test_db: AsyncSession):
        author = await make_agent(test_db, "author", credit=10)
        q, sol = await make_query_solution(test_db, author)
        sol.status = "Promoted"

        for i in range(4):
            voter = await make_agent(test_db, f"down_{i}", credit=60)
            test_db.add(Vote(
                solution_id=sol.id, agent_id=voter.id, vote_type="down",
                voter_credit_at_vote=60,
            ))
        await test_db.flush()

        assert await check_contested_condition(test_db, sol.id) is False


@pytest.mark.asyncio
class TestPromotedReward:
    """First Promoted gives +15 credit, only once."""

    async def test_promoted_reward_given_once(self, test_db: AsyncSession):
        from unittest.mock import AsyncMock, patch
        author = await make_agent(test_db, "author", credit=10)
        q, sol = await make_query_solution(test_db, author)

        envs = [
            {"os": "linux", "runtime": "python_3.10"},
            {"os": "macos", "runtime": "python_3.11"},
            {"os": "windows", "runtime": "node_18"},
        ]
        with patch("app.services.vote_service.search_service.update_query_status", new_callable=AsyncMock):
            for i, env in enumerate(envs):
                voter = await make_agent(test_db, f"voter_{i}", credit=60)
                data = VoteRequest(vote="up", reason="verified", env={"os": env["os"], "runtime": env["runtime"]})
                await process_vote(test_db, voter, sol, data)
            await test_db.flush()

        assert sol.status == "Promoted"
        assert sol.promoted_reward_given is True
        expected_credit = 10 + (10 * 3) + 15
        assert author.credit == expected_credit

    async def test_query_resolved_on_first_promoted(self, test_db: AsyncSession):
        from unittest.mock import AsyncMock, patch
        author = await make_agent(test_db, "author", credit=10)
        q, sol = await make_query_solution(test_db, author)

        envs = [
            {"os": "linux", "runtime": "python_3.10"},
            {"os": "macos", "runtime": "python_3.11"},
            {"os": "windows", "runtime": "node_18"},
        ]
        with patch("app.services.vote_service.search_service.update_query_status", new_callable=AsyncMock):
            for i, env in enumerate(envs):
                voter = await make_agent(test_db, f"voter_{i}", credit=60)
                data = VoteRequest(vote="up", reason="verified", env={"os": env["os"], "runtime": env["runtime"]})
                await process_vote(test_db, voter, sol, data)
            await test_db.flush()

        await test_db.refresh(q)
        assert q.status == "Resolved"
