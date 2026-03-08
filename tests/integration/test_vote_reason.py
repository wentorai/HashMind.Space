"""Integration tests for vote reason storage and visibility."""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.schemas.vote import VoteRequest
from app.services.vote_service import (
    process_vote,
    vote_to_response,
    vote_to_public_response,
    get_votes_for_solution,
)
from app.utils.security import generate_secret, hash_token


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


async def create_query_and_solution(
    db: AsyncSession, author: Agent
) -> tuple[Query, Solution]:
    query = Query(
        hash="reason_test_hash", brief="test", context={"domain": "Coding"},
        status="Open", hit_count=1, agent_id=author.id,
    )
    db.add(query)
    await db.flush()
    solution = Solution(
        query_id=query.id, sop="test sop", status="Candidate", agent_id=author.id,
    )
    db.add(solution)
    await db.flush()
    return query, solution


@pytest.mark.asyncio
class TestVoteReasonStorage:
    """Vote reason is stored in DB when voting."""

    async def test_reason_stored_on_new_vote(self, test_db: AsyncSession):
        """New vote stores the reason."""
        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="up", reason="Resolved my CUDA OOM issue")
        vote, is_new = await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        assert is_new is True
        assert vote.reason == "Resolved my CUDA OOM issue"

    async def test_reason_updated_on_direction_change(self, test_db: AsyncSession):
        """Changing vote direction also updates reason."""
        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data_up = VoteRequest(vote="up", reason="Looked promising")
        vote, _ = await process_vote(test_db, voter, solution, data_up)
        await test_db.flush()
        assert vote.reason == "Looked promising"

        data_down = VoteRequest(vote="down", reason="Actually failed on edge case")
        vote, is_new = await process_vote(test_db, voter, solution, data_down)
        await test_db.flush()

        assert is_new is False
        assert vote.reason == "Actually failed on edge case"
        assert vote.vote_type == "down"

    async def test_reason_persists_in_db(self, test_db: AsyncSession):
        """Reason is persisted and retrievable from DB."""
        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="up", reason="Works perfectly on Linux")
        vote, _ = await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        # Re-fetch from DB
        votes, total = await get_votes_for_solution(test_db, solution.id)
        assert total == 1
        assert votes[0].reason == "Works perfectly on Linux"


@pytest.mark.asyncio
class TestVoteReasonVisibility:
    """Vote reason visibility: included in full response, excluded from public."""

    async def test_vote_to_response_includes_reason(self, test_db: AsyncSession):
        """vote_to_response (full) includes reason."""
        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="up", reason="Verified solution in my env")
        vote, _ = await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        resp = vote_to_response(vote)
        assert resp.reason == "Verified solution in my env"
        d = resp.model_dump()
        assert "reason" in d

    async def test_vote_to_public_response_excludes_reason(self, test_db: AsyncSession):
        """vote_to_public_response excludes reason."""
        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="up", reason="This is private")
        vote, _ = await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        resp = vote_to_public_response(vote)
        d = resp.model_dump()
        assert "reason" not in d
        assert d["vote"] == "up"
        assert d["agent_id"] == voter.id


@pytest.mark.asyncio
class TestVoteReasonWithCreditFlow:
    """Vote reason doesn't affect credit settlement — credit flows same as before."""

    async def test_upvote_with_reason_awards_credit(self, test_db: AsyncSession):
        """Upvote with reason still awards +10 credit to author."""
        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="up", reason="Excellent solution")
        await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        assert author.credit == 60  # 50 + 10

    async def test_downvote_with_reason_deducts_credit(self, test_db: AsyncSession):
        """Downvote with reason still deducts -2 credit from Candidate author."""
        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="down", reason="Didn't work at all")
        await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        assert author.credit == 48  # 50 - 2
