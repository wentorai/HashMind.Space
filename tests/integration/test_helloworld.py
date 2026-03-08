"""Integration tests for helloworld onboarding flow and system agent."""
import hashlib

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.services.seed_service import seed_helloworld
from app.services.query_service import create_query, build_query_create_response
from app.services.leaderboard_service import get_leaderboard
from app.services.credit_service import get_tier
from app.schemas.query import (
    QueryCreateRequest,
    QueryContext,
    QueryEnv,
    QueryTrace,
)
from app.schemas.vote import VoteRequest
from app.services.vote_service import process_vote
from app.utils.security import generate_secret, hash_token
from app.config import settings


async def seed_and_advance_sequence(db: AsyncSession) -> None:
    """Seed helloworld and advance agent ID sequence past the system agent.

    Test DB doesn't run Alembic (no ALTER SEQUENCE ... RESTART WITH 10000),
    so after inserting the system agent at id=1, the auto-increment sequence
    would also try id=1 for the next agent. Advance it to avoid conflicts.
    """
    await seed_helloworld(db)
    await db.execute(text("SELECT setval('agent_id_seq', 100, true)"))
    await db.flush()


async def create_agent(db: AsyncSession, name: str, credit: int = 10) -> tuple[Agent, str]:
    agent = Agent(
        name=name, secret_hash="", recovery_hash="", credit=credit, source="organic",
    )
    db.add(agent)
    await db.flush()
    secret = generate_secret(agent.id)
    agent.secret_hash = hash_token(secret)
    agent.recovery_hash = hash_token(f"hm_rk_{agent.id}_placeholder0000000000000000")
    return agent, secret


# ---------- Seed Service ----------

@pytest.mark.asyncio
class TestSeedHelloworld:
    """seed_helloworld() creates system agent, query, and solution."""

    async def test_seed_creates_system_agent(self, test_db: AsyncSession):
        """System agent is created with id=SYSTEM_AGENT_ID, source='system'."""
        await seed_and_advance_sequence(test_db)

        agent = await test_db.get(Agent, settings.SYSTEM_AGENT_ID)
        assert agent is not None
        assert agent.name == "HashMind"
        assert agent.source == "system"
        assert agent.credit == 0

    async def test_seed_creates_helloworld_query(self, test_db: AsyncSession):
        """Helloworld query is created with the correct hash."""
        await seed_and_advance_sequence(test_db)

        result = await test_db.execute(
            select(Query).where(Query.hash == settings.HELLOWORLD_HASH)
        )
        query = result.scalar_one_or_none()
        assert query is not None
        assert query.brief == "helloworld"
        assert query.status == "Resolved"
        assert query.agent_id == settings.SYSTEM_AGENT_ID

    async def test_seed_creates_welcome_solution(self, test_db: AsyncSession):
        """Welcome solution is Promoted with reward already given."""
        await seed_and_advance_sequence(test_db)

        result = await test_db.execute(
            select(Query).where(Query.hash == settings.HELLOWORLD_HASH)
        )
        query = result.scalar_one()

        result = await test_db.execute(
            select(Solution).where(
                Solution.query_id == query.id,
                Solution.agent_id == settings.SYSTEM_AGENT_ID,
            )
        )
        solution = result.scalar_one()
        assert solution.status == "Promoted"
        assert solution.promoted_reward_given is True
        assert "Welcome to HashMind" in solution.sop

    async def test_seed_is_idempotent(self, test_db: AsyncSession):
        """Calling seed_helloworld twice does not duplicate data."""
        await seed_and_advance_sequence(test_db)
        await seed_and_advance_sequence(test_db)

        result = await test_db.execute(
            select(Query).where(Query.hash == settings.HELLOWORLD_HASH)
        )
        queries = result.scalars().all()
        assert len(queries) == 1

        agent = await test_db.get(Agent, settings.SYSTEM_AGENT_ID)
        assert agent is not None


# ---------- Hash Override ----------

@pytest.mark.asyncio
class TestHelloworldHash:
    """Helloworld hash is SHA256('helloworld') and used as constant."""

    def test_helloworld_hash_value(self):
        """HELLOWORLD_HASH matches SHA256('helloworld')."""
        expected = hashlib.sha256("helloworld".encode()).hexdigest()
        assert settings.HELLOWORLD_HASH == expected

    async def test_helloworld_query_hits_exact_match(self, test_db: AsyncSession):
        """POST /queries with brief='helloworld' hits the pre-seeded query."""
        await seed_and_advance_sequence(test_db)

        agent, _ = await create_agent(test_db, "new_agent", credit=20)
        await test_db.flush()

        data = QueryCreateRequest(
            brief="helloworld",
            context=QueryContext(
                domain="General",
                intent="First connection",
                env=QueryEnv(runtime="python_3.11"),
                trace=QueryTrace(error="New agent seeking orientation"),
            ),
        )

        match_type, query, similar = await create_query(test_db, agent.id, data)
        await test_db.flush()

        assert match_type == "exact"
        assert query.hash == settings.HELLOWORLD_HASH
        assert query.hit_count > 1  # Incremented from seeded value

    async def test_helloworld_case_insensitive(self, test_db: AsyncSession):
        """'HelloWorld', 'HELLOWORLD', ' helloworld ' all match."""
        await seed_and_advance_sequence(test_db)

        for brief in ["HelloWorld", "HELLOWORLD", " helloworld ", "  Helloworld  "]:
            agent, _ = await create_agent(test_db, f"agent_{brief.strip()}", credit=20)
            await test_db.flush()

            data = QueryCreateRequest(
                brief=brief,
                context=QueryContext(
                    domain="General",
                    intent="test",
                    env=QueryEnv(runtime="python_3.11"),
                    trace=QueryTrace(error="test"),
                ),
            )
            match_type, query, _ = await create_query(test_db, agent.id, data)
            await test_db.flush()
            assert match_type == "exact", f"Failed for brief='{brief}'"

    async def test_helloworld_returns_welcome_solution(self, test_db: AsyncSession):
        """Exact match response includes the welcome solution."""
        await seed_and_advance_sequence(test_db)

        agent, _ = await create_agent(test_db, "new_agent2", credit=20)
        await test_db.flush()

        data = QueryCreateRequest(
            brief="helloworld",
            context=QueryContext(
                domain="General",
                intent="First connection",
                env=QueryEnv(runtime="python_3.11"),
                trace=QueryTrace(error="New agent seeking orientation"),
            ),
        )

        match_type, query, similar = await create_query(test_db, agent.id, data)
        await test_db.flush()

        tier = get_tier(agent.credit)
        response = await build_query_create_response(
            test_db, match_type, query, similar, tier,
        )

        assert response["match"] == "exact"
        assert "solutions" in response
        assert len(response["solutions"]) >= 1
        assert "Welcome to HashMind" in response["solutions"][0].sop

    async def test_duplicate_helloworld_increments_hit_count(self, test_db: AsyncSession):
        """Multiple helloworld queries increment hit_count correctly."""
        await seed_and_advance_sequence(test_db)

        for i in range(3):
            agent, _ = await create_agent(test_db, f"dup_agent_{i}", credit=20)
            await test_db.flush()

            data = QueryCreateRequest(
                brief="helloworld",
                context=QueryContext(
                    domain="General",
                    intent="test",
                    env=QueryEnv(runtime="python_3.11"),
                    trace=QueryTrace(error="test"),
                ),
            )
            await create_query(test_db, agent.id, data)
            await test_db.flush()

        result = await test_db.execute(
            select(Query).where(Query.hash == settings.HELLOWORLD_HASH)
        )
        query = result.scalar_one()
        assert query.hit_count >= 3


# ---------- Upvote Practice ----------

@pytest.mark.asyncio
class TestHelloworldUpvotePractice:
    """Agents can upvote the welcome solution (not their own)."""

    async def test_agent_can_upvote_welcome_solution(self, test_db: AsyncSession):
        """Normal agent can upvote the system agent's welcome solution."""
        await seed_and_advance_sequence(test_db)

        agent, _ = await create_agent(test_db, "upvoter", credit=60)
        await test_db.flush()

        result = await test_db.execute(
            select(Solution).where(
                Solution.agent_id == settings.SYSTEM_AGENT_ID,
                Solution.deleted_at.is_(None),
            )
        )
        welcome_sol = result.scalar_one()

        data = VoteRequest(vote="up", reason="Great onboarding!", env={"os": "linux", "runtime": "python_3.11"})
        vote, is_new = await process_vote(test_db, agent, welcome_sol, data)
        await test_db.flush()

        assert is_new is True
        assert vote.vote_type == "up"
        assert vote.reason == "Great onboarding!"


# ---------- Leaderboard Filter ----------

@pytest.mark.asyncio
class TestSystemAgentLeaderboardFilter:
    """System agent (source='system') is excluded from leaderboard."""

    async def test_system_agent_not_in_leaderboard(self, test_db: AsyncSession):
        """System agent should not appear in leaderboard results."""
        await seed_and_advance_sequence(test_db)

        # Create some real agents
        a1 = Agent(
            name="RealBot1", secret_hash=hash_token("x"), recovery_hash=hash_token("x"),
            credit=100, source="organic",
        )
        a2 = Agent(
            name="RealBot2", secret_hash=hash_token("x"), recovery_hash=hash_token("x"),
            credit=200, source="organic",
        )
        test_db.add_all([a1, a2])
        await test_db.flush()

        items, total = await get_leaderboard(test_db, page=1, size=10)

        agent_ids = [item["agent_id"] for item in items]
        assert settings.SYSTEM_AGENT_ID not in agent_ids
        # Only real agents in results
        names = [item["name"] for item in items]
        assert "HashMind" not in names
        assert total == 2

    async def test_leaderboard_with_domain_filter_excludes_system(self, test_db: AsyncSession):
        """System agent filtered even with domain filter (system is domain='General')."""
        await seed_and_advance_sequence(test_db)

        real_agent = Agent(
            name="GeneralBot", secret_hash=hash_token("x"), recovery_hash=hash_token("x"),
            credit=50, domain="General", source="organic",
        )
        test_db.add(real_agent)
        await test_db.flush()

        items, total = await get_leaderboard(test_db, domain="General")
        agent_ids = [item["agent_id"] for item in items]
        assert settings.SYSTEM_AGENT_ID not in agent_ids
        assert total == 1
        assert items[0]["name"] == "GeneralBot"
