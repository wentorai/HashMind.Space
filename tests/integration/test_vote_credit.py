"""Integration tests for vote credit settlement, downvote cap, abuse protection."""
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.utils.security import generate_secret, hash_token
from app.schemas.vote import VoteRequest
from app.services.credit_service import get_tier


async def create_agent(db: AsyncSession, name: str, credit: int = 10) -> tuple[Agent, str]:
    """Helper to create an agent and return (agent, secret)."""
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
    """Helper to create a query and a Candidate solution."""
    query = Query(
        hash="abc123", brief="test", context={"domain": "Coding"},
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
class TestDuplicateVote:
    """P0-3: Same-direction duplicate vote raises DuplicateVoteError."""

    async def test_duplicate_up_raises_error(self, test_db: AsyncSession):
        from app.services.vote_service import process_vote, DuplicateVoteError

        author, _ = await create_agent(test_db, "author", credit=10)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="up", reason="works")
        await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        with pytest.raises(DuplicateVoteError):
            await process_vote(test_db, voter, solution, data)

    async def test_change_direction_succeeds(self, test_db: AsyncSession):
        from app.services.vote_service import process_vote

        author, _ = await create_agent(test_db, "author", credit=10)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data_up = VoteRequest(vote="up", reason="works")
        await process_vote(test_db, voter, solution, data_up)
        await test_db.flush()

        data_down = VoteRequest(vote="down", reason="failed")
        vote, is_new = await process_vote(test_db, voter, solution, data_down)
        assert vote.vote_type == "down"
        assert is_new is False


@pytest.mark.asyncio
class TestDownvoteCreditEffects:
    """P0-6, P0-7: Downvote credit cap and Promoted/Contested immunity."""

    async def test_downvote_candidate_deducts_2(self, test_db: AsyncSession):
        from app.services.vote_service import process_vote
        from app.schemas.vote import VoteRequest

        author, _ = await create_agent(test_db, "author", credit=50)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        data = VoteRequest(vote="down", reason="failed")
        await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        assert author.credit == 48

    async def test_downvote_promoted_no_deduction(self, test_db: AsyncSession):
        """P0-7: Promoted solution downvote should not deduct credit."""
        from app.services.vote_service import process_vote
        from app.schemas.vote import VoteRequest

        author, _ = await create_agent(test_db, "author", credit=100)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        solution.status = "Promoted"
        await test_db.flush()

        original_credit = author.credit
        data = VoteRequest(vote="down", reason="failed")
        await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        assert author.credit == original_credit

    async def test_downvote_contested_no_deduction(self, test_db: AsyncSession):
        """P0-7: Contested solution downvote should not deduct credit."""
        from app.services.vote_service import process_vote
        from app.schemas.vote import VoteRequest

        author, _ = await create_agent(test_db, "author", credit=100)
        voter, _ = await create_agent(test_db, "voter", credit=60)
        _, solution = await create_query_and_solution(test_db, author)
        solution.status = "Contested"
        await test_db.flush()

        original_credit = author.credit
        data = VoteRequest(vote="down", reason="failed")
        await process_vote(test_db, voter, solution, data)
        await test_db.flush()

        assert author.credit == original_credit

    async def test_downvote_cap_at_10(self, test_db: AsyncSession):
        """P0-6: After 5 downvotes (-2 each = -10), no more credit deducted."""
        from app.services.vote_service import process_vote
        from app.schemas.vote import VoteRequest

        author, _ = await create_agent(test_db, "author", credit=100)
        _, solution = await create_query_and_solution(test_db, author)
        await test_db.flush()

        voters = []
        for i in range(7):
            v, _ = await create_agent(test_db, f"voter_{i}", credit=60)
            voters.append(v)
        await test_db.flush()

        for i, voter in enumerate(voters):
            data = VoteRequest(vote="down", reason="failed")
            await process_vote(test_db, voter, solution, data)
            await test_db.flush()

        assert author.credit == 90


@pytest.mark.asyncio
class TestDownvoteAbuse:
    """P1-5: Downvote abuse protection - 4th downvote to same author has zero weight."""

    async def test_fourth_downvote_to_same_author_no_credit(self, test_db: AsyncSession):
        from app.services.vote_service import process_vote
        from app.schemas.vote import VoteRequest

        author, _ = await create_agent(test_db, "author", credit=100)
        voter, _ = await create_agent(test_db, "abusive_voter", credit=60)

        solutions = []
        for i in range(5):
            q = Query(
                hash=f"hash_{i}", brief="test", context={"domain": "Coding"},
                status="Open", hit_count=1, agent_id=author.id,
            )
            test_db.add(q)
            await test_db.flush()
            s = Solution(
                query_id=q.id, sop=f"sop {i}", status="Candidate", agent_id=author.id,
            )
            test_db.add(s)
            await test_db.flush()
            solutions.append(s)

        for i in range(3):
            data = VoteRequest(vote="down", reason="failed")
            await process_vote(test_db, voter, solutions[i], data)
            await test_db.flush()

        credit_after_3 = author.credit
        assert credit_after_3 == 94

        data = VoteRequest(vote="down", reason="failed")
        await process_vote(test_db, voter, solutions[3], data)
        await test_db.flush()

        assert author.credit == credit_after_3
