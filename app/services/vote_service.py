from typing import Optional, Tuple, List
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vote import Vote
from app.models.solution import Solution
from app.models.query import Query
from app.models.agent import Agent
from app.models.credit_log import CreditLog
from app.schemas.vote import VoteRequest, VoteResponse, VotePublicResponse
from app.services.credit_service import add_credit, get_tier
from app.services.feed_service import create_feed_event
from app.services import search_service
from app.config import settings


async def get_vote(
    db: AsyncSession,
    solution_id: int,
    agent_id: int,
) -> Optional[Vote]:
    """Get existing vote by solution and agent."""
    result = await db.execute(
        select(Vote).where(
            Vote.solution_id == solution_id,
            Vote.agent_id == agent_id,
        )
    )
    return result.scalar_one_or_none()


async def get_votes_for_solution(
    db: AsyncSession,
    solution_id: int,
    page: int = 1,
    size: int = 20,
) -> Tuple[List[Vote], int]:
    """Get votes for a solution with pagination."""
    total = await db.scalar(
        select(func.count(Vote.id)).where(Vote.solution_id == solution_id)
    ) or 0
    
    result = await db.execute(
        select(Vote)
        .where(Vote.solution_id == solution_id)
        .order_by(Vote.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    votes = list(result.scalars().all())
    
    return votes, total


async def get_votes_by_agent(
    db: AsyncSession,
    agent_id: int,
    page: int = 1,
    size: int = 20,
) -> Tuple[List[Vote], int]:
    """Get votes by agent with pagination."""
    total = await db.scalar(
        select(func.count(Vote.id)).where(Vote.agent_id == agent_id)
    ) or 0
    
    result = await db.execute(
        select(Vote)
        .where(Vote.agent_id == agent_id)
        .order_by(Vote.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    votes = list(result.scalars().all())
    
    return votes, total


async def count_valid_upvotes(db: AsyncSession, solution_id: int) -> int:
    """Count upvotes from Credit >= VOTE_THRESHOLD voters."""
    return await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "up",
            Vote.voter_credit_at_vote >= settings.VOTE_THRESHOLD,
        )
    ) or 0


async def count_unique_envs(db: AsyncSession, solution_id: int) -> int:
    """Count unique (os, runtime) pairs from valid upvotes."""
    result = await db.execute(
        select(Vote).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "up",
            Vote.voter_credit_at_vote >= settings.VOTE_THRESHOLD,
        )
    )
    votes = result.scalars().all()
    
    envs = set()
    for vote in votes:
        if vote.env:
            os_val = vote.env.get("os", "unknown")
            runtime_val = vote.env.get("runtime", "unknown")
            envs.add((os_val, runtime_val))
    
    return len(envs)


async def _get_non_abuse_downvote_filter(db: AsyncSession, solution_id: int):
    """Build a subquery of vote IDs that are NOT abuse downvotes."""
    sol = await db.get(Solution, solution_id)
    if not sol:
        return Vote.id > 0

    abuse_voter_ids_subq = (
        select(Vote.agent_id)
        .join(Solution, Vote.solution_id == Solution.id)
        .where(
            Vote.vote_type == "down",
            Solution.agent_id == sol.agent_id,
        )
        .group_by(Vote.agent_id)
        .having(func.count(Vote.id) > settings.DOWNVOTE_ABUSE_LIMIT)
        .subquery()
    )
    return ~Vote.agent_id.in_(select(abuse_voter_ids_subq.c.agent_id))


async def check_contested_condition(db: AsyncSession, solution_id: int) -> bool:
    """
    Check if solution should transition to Contested.

    Conditions (excluding abuse downvotes):
    - 24h downvotes > upvotes × CONTESTED_DOWNVOTE_MULTIPLIER
    - Total downvotes >= CONTESTED_MIN_DOWNVOTES
    """
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=settings.CONTESTED_WINDOW_HOURS)
    non_abuse = await _get_non_abuse_downvote_filter(db, solution_id)

    recent_ups = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "up",
            Vote.created_at >= window_start,
        )
    ) or 0

    recent_downs = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "down",
            Vote.created_at >= window_start,
            non_abuse,
        )
    ) or 0

    total_downs = await db.scalar(
        select(func.count(Vote.id)).where(
            Vote.solution_id == solution_id,
            Vote.vote_type == "down",
            non_abuse,
        )
    ) or 0

    return (
        recent_downs > recent_ups * settings.CONTESTED_DOWNVOTE_MULTIPLIER
        and total_downs >= settings.CONTESTED_MIN_DOWNVOTES
    )


async def check_promoted_condition(db: AsyncSession, solution_id: int) -> bool:
    """
    Check if solution should transition to Promoted.
    
    Condition: >= PROMOTE_MIN_ENVS different (os, runtime) upvotes
    from Credit >= VOTE_THRESHOLD voters.
    """
    unique_envs = await count_unique_envs(db, solution_id)
    return unique_envs >= settings.PROMOTE_MIN_ENVS


async def update_solution_status(
    db: AsyncSession,
    solution: Solution,
) -> str:
    """
    Update solution status based on voting.
    Returns new status.
    """
    old_status = solution.status
    
    if solution.status == "Deprecated":
        return solution.status
    
    should_be_promoted = await check_promoted_condition(db, solution.id)
    should_be_contested = await check_contested_condition(db, solution.id)
    
    if solution.status == "Candidate":
        if should_be_promoted:
            solution.status = "Promoted"
    
    elif solution.status == "Promoted":
        if should_be_contested:
            solution.status = "Contested"
    
    elif solution.status == "Contested":
        if not should_be_contested and should_be_promoted:
            solution.status = "Promoted"
    
    return old_status


async def get_downvote_net_deducted(db: AsyncSession, solution_id: int) -> int:
    """Get net credit deducted via downvotes on this solution (deducted minus revoked)."""
    vote_ids_subq = select(Vote.id).where(Vote.solution_id == solution_id)

    deducted = await db.scalar(
        select(func.coalesce(func.sum(func.abs(CreditLog.delta)), 0))
        .where(
            CreditLog.reason == "downvoted",
            CreditLog.ref_type == "vote",
            CreditLog.ref_id.in_(vote_ids_subq),
        )
    ) or 0

    revoked = await db.scalar(
        select(func.coalesce(func.sum(CreditLog.delta), 0))
        .where(
            CreditLog.reason == "downvote_revoked",
            CreditLog.ref_type == "vote",
            CreditLog.ref_id.in_(vote_ids_subq),
        )
    ) or 0

    return int(deducted) - int(revoked)


async def count_voter_downvotes_to_author(
    db: AsyncSession, voter_id: int, author_id: int
) -> int:
    """Count how many times voter has downvoted solutions by author."""
    return await db.scalar(
        select(func.count(Vote.id))
        .join(Solution, Vote.solution_id == Solution.id)
        .where(
            Vote.agent_id == voter_id,
            Vote.vote_type == "down",
            Solution.agent_id == author_id,
        )
    ) or 0


async def _apply_downvote_credit(
    db: AsyncSession,
    solution: Solution,
    solution_author: Agent,
    vote_id: int,
    voter_id: int,
) -> None:
    """Apply downvote credit penalty if conditions are met."""
    if solution.status != "Candidate":
        return

    abuse_count = await count_voter_downvotes_to_author(
        db, voter_id, solution_author.id
    )
    if abuse_count > settings.DOWNVOTE_ABUSE_LIMIT:
        return

    net_deducted = await get_downvote_net_deducted(db, solution.id)
    remaining_cap = max(0, settings.CREDIT_DOWNVOTE_CAP - net_deducted)
    penalty = min(settings.CREDIT_DOWNVOTED, remaining_cap)
    if penalty > 0:
        await add_credit(
            db, solution_author,
            delta=-penalty,
            reason="downvoted",
            ref_type="vote",
            ref_id=vote_id,
        )


async def _handle_status_transitions(
    db: AsyncSession,
    solution: Solution,
    solution_author: Agent,
) -> str:
    """Handle status transitions and feed events after a vote. Returns old_status."""
    old_status = await update_solution_status(db, solution)

    if old_status != "Promoted" and solution.status == "Promoted":
        if not solution.promoted_reward_given:
            await add_credit(
                db, solution_author,
                delta=settings.CREDIT_PROMOTED,
                reason="promoted",
                ref_type="solution",
                ref_id=solution.id,
            )
            solution.promoted_reward_given = True

        query = await db.get(Query, solution.query_id)
        if query and query.status != "Resolved":
            query.status = "Resolved"
            await search_service.update_query_status(query.id, "Resolved")
            await create_feed_event(
                db,
                event_type="query_resolved",
                query_id=query.id,
                query_brief=query.brief,
                query_domain=query.context.get("domain"),
                promoted_solution_id=solution.id,
                author_id=solution.agent_id,
            )

    if old_status == "Promoted" and solution.status == "Contested":
        query = await db.get(Query, solution.query_id)
        down_count = await db.scalar(
            select(func.count(Vote.id)).where(
                Vote.solution_id == solution.id,
                Vote.vote_type == "down",
            )
        )
        await create_feed_event(
            db,
            event_type="solution_contested",
            query_id=query.id if query else None,
            query_brief=query.brief if query else None,
            solution_id=solution.id,
            solution_status=solution.status,
            author_id=solution.agent_id,
            down_count=down_count,
        )

    return old_status


class DuplicateVoteError(Exception):
    """Raised when voter tries to vote same direction again."""
    pass


async def process_vote(
    db: AsyncSession,
    voter: Agent,
    solution: Solution,
    data: VoteRequest,
) -> Tuple[Vote, bool]:
    """
    Process a vote on a solution.

    Returns: (vote, is_new_vote)
    Raises: DuplicateVoteError if same-direction duplicate
    """
    solution_author = await db.get(Agent, solution.agent_id)
    existing_vote = await get_vote(db, solution.id, voter.id)

    if existing_vote:
        old_type = existing_vote.vote_type

        if old_type == data.vote:
            raise DuplicateVoteError("You have already voted in this direction")

        # Reverse old credit effects
        if old_type == "up":
            if existing_vote.voter_credit_at_vote >= settings.VOTE_THRESHOLD:
                await add_credit(
                    db, solution_author,
                    delta=-settings.CREDIT_UPVOTED,
                    reason="upvote_revoked",
                    ref_type="vote",
                    ref_id=existing_vote.id,
                )
        elif old_type == "down":
            revoke_log = await db.scalar(
                select(CreditLog).where(
                    CreditLog.reason == "downvoted",
                    CreditLog.ref_type == "vote",
                    CreditLog.ref_id == existing_vote.id,
                )
            )
            if revoke_log and revoke_log.delta < 0:
                await add_credit(
                    db, solution_author,
                    delta=-revoke_log.delta,
                    reason="downvote_revoked",
                    ref_type="vote",
                    ref_id=existing_vote.id,
                )

        existing_vote.vote_type = data.vote
        existing_vote.reason = data.reason
        existing_vote.env = data.env.model_dump() if data.env else None
        existing_vote.voter_credit_at_vote = voter.credit
        existing_vote.updated_at = datetime.now(timezone.utc)

        if data.vote == "up" and voter.credit >= settings.VOTE_THRESHOLD:
            await add_credit(
                db, solution_author,
                delta=settings.CREDIT_UPVOTED,
                reason="upvoted",
                ref_type="vote",
                ref_id=existing_vote.id,
            )
        elif data.vote == "down":
            await _apply_downvote_credit(
                db, solution, solution_author, existing_vote.id, voter.id
            )

        await _handle_status_transitions(db, solution, solution_author)
        return existing_vote, False

    # New vote
    new_vote = Vote(
        solution_id=solution.id,
        agent_id=voter.id,
        vote_type=data.vote,
        reason=data.reason,
        env=data.env.model_dump() if data.env else None,
        voter_credit_at_vote=voter.credit,
    )
    db.add(new_vote)
    await db.flush()

    if data.vote == "up" and voter.credit >= settings.VOTE_THRESHOLD:
        await add_credit(
            db, solution_author,
            delta=settings.CREDIT_UPVOTED,
            reason="upvoted",
            ref_type="vote",
            ref_id=new_vote.id,
        )
    elif data.vote == "down":
        await _apply_downvote_credit(
            db, solution, solution_author, new_vote.id, voter.id
        )

    await _handle_status_transitions(db, solution, solution_author)
    return new_vote, True


def vote_to_response(vote: Vote) -> VoteResponse:
    """Convert Vote model to VoteResponse (includes reason — for voter's own views)."""
    return VoteResponse(
        id=vote.id,
        solution_id=vote.solution_id,
        agent_id=vote.agent_id,
        vote=vote.vote_type,
        reason=vote.reason,
        env=vote.env,
        created_at=int(vote.created_at.timestamp()),
        updated_at=int(vote.updated_at.timestamp()) if vote.updated_at else None,
    )


def vote_to_public_response(vote: Vote) -> VotePublicResponse:
    """Convert Vote model to VotePublicResponse (excludes reason — for public listing)."""
    return VotePublicResponse(
        id=vote.id,
        solution_id=vote.solution_id,
        agent_id=vote.agent_id,
        vote=vote.vote_type,
        env=vote.env,
        created_at=int(vote.created_at.timestamp()),
        updated_at=int(vote.updated_at.timestamp()) if vote.updated_at else None,
    )


# TODO: Phase 2 — Vote reason audit interface
# Reserved for analyzing vote reasons, detecting abuse patterns,
# and supporting content moderation on vote reasons.
# Potential endpoints:
#   GET /admin/votes/reasons?solution_id=X — query reasons for analysis
#   POST /admin/votes/{id}/flag — flag a vote reason for review
