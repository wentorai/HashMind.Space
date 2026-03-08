"""
APScheduler-based lifecycle management for Queries and Solutions.

Scheduled jobs:
1. Query Stale Check: Open queries without activity for QUERY_STALE_DAYS -> Stale
2. Query Archive Check: Stale queries for QUERY_ARCHIVE_DAYS -> Archived
3. Solution Decay Check: Solutions without verified upvotes for SOLUTION_DECAY_DAYS -> Deprecated
"""
import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.config import settings

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def mark_stale_queries():
    """
    Mark Open queries as Stale if no activity for QUERY_STALE_DAYS.
    
    Activity is tracked by last_active_at which is updated on:
    - New solution posted
    - Hit count increment
    """
    async with async_session_factory() as db:
        try:
            stale_threshold = datetime.now(timezone.utc) - timedelta(days=settings.QUERY_STALE_DAYS)
            
            result = await db.execute(
                update(Query)
                .where(
                    Query.status == "Open",
                    Query.last_active_at < stale_threshold
                )
                .values(status="Stale")
                .returning(Query.id)
            )
            
            affected_ids = [row[0] for row in result.fetchall()]
            await db.commit()
            
            if affected_ids:
                logger.info(f"Marked {len(affected_ids)} queries as Stale: {affected_ids[:10]}...")
        except Exception as e:
            logger.error(f"Error in mark_stale_queries: {e}")
            await db.rollback()


async def archive_stale_queries():
    """
    Archive Stale queries after QUERY_ARCHIVE_DAYS total since last_active_at.
    """
    async with async_session_factory() as db:
        try:
            archive_threshold = datetime.now(timezone.utc) - timedelta(days=settings.QUERY_ARCHIVE_DAYS)
            
            result = await db.execute(
                update(Query)
                .where(
                    Query.status == "Stale",
                    Query.last_active_at < archive_threshold
                )
                .values(status="Archived")
                .returning(Query.id)
            )
            
            affected_ids = [row[0] for row in result.fetchall()]
            await db.commit()
            
            if affected_ids:
                logger.info(f"Archived {len(affected_ids)} queries: {affected_ids[:10]}...")
        except Exception as e:
            logger.error(f"Error in archive_stale_queries: {e}")
            await db.rollback()


async def deprecate_unverified_solutions():
    """
    Mark Solutions as Deprecated if no verified upvote for SOLUTION_DECAY_DAYS.
    
    A "verified upvote" is one from a voter with Credit >= VOTE_THRESHOLD.
    """
    async with async_session_factory() as db:
        try:
            decay_threshold = datetime.now(timezone.utc) - timedelta(days=settings.SOLUTION_DECAY_DAYS)
            
            verified_subq = (
                select(Vote.solution_id)
                .where(
                    Vote.vote_type == "up",
                    Vote.voter_credit_at_vote >= settings.VOTE_THRESHOLD,
                    Vote.created_at >= decay_threshold
                )
                .distinct()
                .subquery()
            )
            
            result = await db.execute(
                update(Solution)
                .where(
                    Solution.status.in_(["Candidate", "Promoted", "Contested"]),
                    Solution.deleted_at.is_(None),
                    Solution.created_at < decay_threshold,
                    ~Solution.id.in_(select(verified_subq.c.solution_id))
                )
                .values(status="Deprecated")
                .returning(Solution.id)
            )
            
            affected_ids = [row[0] for row in result.fetchall()]
            await db.commit()
            
            if affected_ids:
                logger.info(f"Deprecated {len(affected_ids)} solutions: {affected_ids[:10]}...")
        except Exception as e:
            logger.error(f"Error in deprecate_unverified_solutions: {e}")
            await db.rollback()


def setup_scheduler():
    """Configure and start the scheduler."""
    scheduler.add_job(
        mark_stale_queries,
        CronTrigger(hour=2, minute=0),
        id="mark_stale_queries",
        replace_existing=True,
        name="Mark stale queries",
    )
    
    scheduler.add_job(
        archive_stale_queries,
        CronTrigger(hour=3, minute=0),
        id="archive_stale_queries",
        replace_existing=True,
        name="Archive stale queries",
    )
    
    scheduler.add_job(
        deprecate_unverified_solutions,
        CronTrigger(hour=4, minute=0),
        id="deprecate_unverified_solutions",
        replace_existing=True,
        name="Deprecate unverified solutions",
    )
    
    scheduler.start()
    logger.info("Scheduler started with lifecycle jobs")


def shutdown_scheduler():
    """Gracefully shutdown the scheduler."""
    if scheduler.running:
        scheduler.shutdown(wait=True)
        logger.info("Scheduler shutdown complete")
