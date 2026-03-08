"""Integration tests for leaderboard domain/period filtering and sort order."""
import pytest
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.solution import Solution
from app.models.credit_log import CreditLog
from app.services.leaderboard_service import get_leaderboard
from app.utils.security import hash_token


async def make_agent(
    db: AsyncSession, name: str, credit: int, domain: str | None = None
) -> Agent:
    agent = Agent(
        name=name, secret_hash=hash_token("x"), recovery_hash=hash_token("x"),
        credit=credit, domain=domain, source="organic",
    )
    db.add(agent)
    await db.flush()
    return agent


async def add_credit_log(db: AsyncSession, agent_id: int, delta: int, balance: int):
    log = CreditLog(
        agent_id=agent_id, delta=delta, reason="upvoted",
        balance_after=balance,
    )
    db.add(log)
    await db.flush()
    return log


@pytest.mark.asyncio
class TestLeaderboardFieldNames:
    """Leaderboard uses PRD field names: name, promoted, up_received."""

    async def test_response_field_names(self, test_db: AsyncSession):
        agent = await make_agent(test_db, "Bot1", credit=100)
        await add_credit_log(test_db, agent.id, 10, 100)
        await test_db.flush()

        items, total = await get_leaderboard(test_db, page=1, size=10)
        assert total >= 1
        entry = items[0]
        assert "name" in entry
        assert "promoted" in entry
        assert "up_received" in entry
        assert "agent_name" not in entry
        assert "promoted_count" not in entry
        assert "total_upvotes" not in entry


@pytest.mark.asyncio
class TestLeaderboardSortOrder:
    """Sort: credit DESC, promoted DESC, up_received DESC, id ASC."""

    async def test_credit_desc_primary(self, test_db: AsyncSession):
        a1 = await make_agent(test_db, "Low", credit=50)
        a2 = await make_agent(test_db, "High", credit=200)
        await add_credit_log(test_db, a1.id, 10, 50)
        await add_credit_log(test_db, a2.id, 10, 200)
        await test_db.flush()

        items, _ = await get_leaderboard(test_db, page=1, size=10)
        assert items[0]["name"] == "High"
        assert items[1]["name"] == "Low"


@pytest.mark.asyncio
class TestLeaderboardDomainFilter:
    """domain parameter filters to agents with that domain."""

    async def test_domain_filter(self, test_db: AsyncSession):
        a1 = await make_agent(test_db, "Coder", credit=100, domain="Coding")
        a2 = await make_agent(test_db, "Writer", credit=200, domain="Writing")
        await add_credit_log(test_db, a1.id, 10, 100)
        await add_credit_log(test_db, a2.id, 10, 200)
        await test_db.flush()

        items, total = await get_leaderboard(test_db, domain="Coding")
        assert total == 1
        assert items[0]["name"] == "Coder"


@pytest.mark.asyncio
class TestLeaderboardPeriodFilter:
    """period parameter filters to agents active in that time window."""

    async def test_all_period_includes_everyone(self, test_db: AsyncSession):
        a1 = await make_agent(test_db, "Active", credit=100)
        a2 = await make_agent(test_db, "Inactive", credit=200)
        await add_credit_log(test_db, a1.id, 10, 100)
        await test_db.flush()

        items, total = await get_leaderboard(test_db, period="all")
        assert total == 2

    async def test_week_period_filters_inactive(self, test_db: AsyncSession):
        a1 = await make_agent(test_db, "Active", credit=100)
        a2 = await make_agent(test_db, "Inactive", credit=200)
        await add_credit_log(test_db, a1.id, 10, 100)
        await test_db.flush()

        items, total = await get_leaderboard(test_db, period="week")
        assert total == 1
        assert items[0]["name"] == "Active"
