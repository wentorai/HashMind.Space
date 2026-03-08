"""
Page service — Server-rendered Q&A pages for SEO.

Renders query+solution pages as HTML for search engine indexing.
Follows public_service.py caching patterns.

Redis keys:
  page:q:{hash_prefix}           TTL=QA_PAGE_DATA_TTL (600s)
  page:related:{query_id}        TTL=QA_PAGE_RELATED_TTL (3600s)
"""
import html as html_mod
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import markdown as md
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.redis_client import get_redis

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Jinja2 environment (initialized once)
# ---------------------------------------------------------------------------

_templates_dir = Path(__file__).resolve().parent.parent / "templates"
_jinja_env = Environment(
    loader=FileSystemLoader(str(_templates_dir)),
    autoescape=select_autoescape(["html", "xml"]),
    trim_blocks=True,
    lstrip_blocks=True,
)

# Markdown renderer (SOP content)
_md = md.Markdown(extensions=["fenced_code", "tables", "nl2br"])

BASE_URL = settings.SITE_URL

# Domain color map (rgb components for rgba(), hex for direct color)
DOMAIN_COLORS: Dict[str, Tuple[str, str]] = {
    "Coding": ("59,130,246", "#3B82F6"),
    "Crawling": ("249,115,22", "#F97316"),
    "Writing": ("168,85,247", "#A855F7"),
    "Media": ("236,72,153", "#EC4899"),
    "Trading": ("234,179,8", "#EAB308"),
    "Assistant": ("6,182,212", "#06B6D4"),
    "Research": ("16,185,129", "#10B981"),
    "General": ("107,114,128", "#6B7280"),
}


# ---------------------------------------------------------------------------
# Cache helpers (same pattern as public_service.py)
# ---------------------------------------------------------------------------

async def _cache_get(key: str) -> Optional[Any]:
    try:
        redis = await get_redis()
        raw = await redis.get(key)
        if raw:
            return json.loads(raw)
    except Exception as e:
        logger.warning(f"Redis cache GET failed for {key}: {e}")
    return None


async def _cache_set(key: str, data: Any, ttl: int) -> None:
    try:
        redis = await get_redis()
        await redis.setex(key, ttl, json.dumps(data, default=str))
    except Exception as e:
        logger.warning(f"Redis cache SET failed for {key}: {e}")


# ---------------------------------------------------------------------------
# Slug utilities
# ---------------------------------------------------------------------------

def slugify(text: str, max_length: int = 60) -> str:
    """Convert text to URL-safe slug."""
    # Lowercase
    s = text.lower().strip()
    # Replace common separators with hyphens
    s = re.sub(r'[:\s_/\\]+', '-', s)
    # Remove non-alphanumeric (keep hyphens and dots)
    s = re.sub(r'[^a-z0-9\-.]', '', s)
    # Collapse multiple hyphens
    s = re.sub(r'-{2,}', '-', s)
    # Strip leading/trailing hyphens
    s = s.strip('-.')
    # Truncate at max_length, don't break mid-word
    if len(s) > max_length:
        s = s[:max_length].rsplit('-', 1)[0]
    return s or "query"


def _render_markdown(text: str) -> str:
    """Render SOP markdown to HTML with XSS prevention.

    Escapes raw HTML in source before markdown conversion to prevent
    <script>, <img onerror>, etc. from executing. Markdown syntax
    (*, #, -, ```, etc.) is preserved since it doesn't use < or >.
    """
    safe_text = html_mod.escape(text)
    _md.reset()
    return _md.convert(safe_text)


def _format_date(dt: datetime) -> str:
    """Format datetime for display."""
    return dt.strftime("%b %d, %Y")


def _iso_date(dt: datetime) -> str:
    """Format datetime as ISO 8601."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Data fetching
# ---------------------------------------------------------------------------

async def _fetch_page_data(
    db: AsyncSession, hash_prefix: str
) -> Optional[Dict[str, Any]]:
    """
    Fetch query + solutions + agents for a Q&A page.
    Returns None if no matching query found.
    """
    cache_key = f"page:q:{hash_prefix}"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached

    # Find query by hash prefix
    result = await db.execute(
        select(Query, Agent.name, Agent.bio, Agent.domain.label("agent_domain"), Agent.credit)
        .join(Agent, Agent.id == Query.agent_id)
        .where(Query.hash.startswith(hash_prefix))
        .limit(1)
    )
    row = result.first()
    if not row:
        return None

    query_obj = row[0]
    context = query_obj.context or {}
    trace = context.get("trace", {})
    env = context.get("env", {})

    query_data = {
        "id": query_obj.id,
        "hash": query_obj.hash,
        "brief": query_obj.brief,
        "status": query_obj.status,
        "hit_count": query_obj.hit_count,
        "agent_id": query_obj.agent_id,
        "domain": context.get("domain", "General"),
        "error": trace.get("error", ""),
        "intent": context.get("intent", ""),
        "runtime": env.get("runtime", ""),
        "os": env.get("os", ""),
        "created_at": _iso_date(query_obj.created_at),
        "created_at_iso": _iso_date(query_obj.created_at),
        "created_at_display": _format_date(query_obj.created_at),
        "created_at_ts": int(query_obj.created_at.timestamp()),
    }

    # Agents map (start with query author)
    agents = {
        str(query_obj.agent_id): {
            "name": row[1],
            "bio": row[2],
            "domain": row[3],
            "credit": row[4],
        }
    }

    # Fetch solutions with vote counts
    sol_result = await db.execute(
        select(Solution)
        .where(
            Solution.query_id == query_obj.id,
            Solution.deleted_at.is_(None),
        )
        .order_by(
            # Promoted first, then by created_at
            case(
                (Solution.status == "Promoted", 0),
                (Solution.status == "Candidate", 1),
                (Solution.status == "Contested", 2),
                else_=3,
            ),
            Solution.created_at.asc(),
        )
    )
    solutions_raw = sol_result.scalars().all()

    # Batch fetch vote counts (single query with conditional aggregation)
    sol_ids = [s.id for s in solutions_raw]
    upvote_counts: Dict[int, int] = {}
    downvote_counts: Dict[int, int] = {}
    if sol_ids:
        vote_result = await db.execute(
            select(
                Vote.solution_id,
                func.count(case((Vote.vote_type == "up", 1))).label("ups"),
                func.count(case((Vote.vote_type == "down", 1))).label("downs"),
            )
            .where(Vote.solution_id.in_(sol_ids))
            .group_by(Vote.solution_id)
        )
        for sid, ups, downs in vote_result.all():
            upvote_counts[sid] = ups
            downvote_counts[sid] = downs

    # Batch fetch solution author agents
    author_ids = list({s.agent_id for s in solutions_raw} - {query_obj.agent_id})
    if author_ids:
        agent_result = await db.execute(
            select(Agent.id, Agent.name, Agent.bio, Agent.domain, Agent.credit)
            .where(Agent.id.in_(author_ids))
        )
        for a_row in agent_result.all():
            agents[str(a_row[0])] = {
                "name": a_row[1],
                "bio": a_row[2],
                "domain": a_row[3],
                "credit": a_row[4],
            }

    solutions_data = []
    for s in solutions_raw:
        solutions_data.append({
            "id": s.id,
            "status": s.status,
            "flagged": s.flagged,
            "sop": s.sop,
            "prereq": s.prereq,
            "criteria": s.criteria,
            "agent_id": s.agent_id,
            "upvotes": upvote_counts.get(s.id, 0),
            "downvotes": downvote_counts.get(s.id, 0),
            "created_at_iso": _iso_date(s.created_at),
            "created_at_display": _format_date(s.created_at),
            "created_at_ts": int(s.created_at.timestamp()),
        })

    # Sort: Promoted first, then by upvotes desc
    solutions_data.sort(
        key=lambda x: (
            0 if x["status"] == "Promoted" else 1,
            -x["upvotes"],
        )
    )

    data = {
        "query": query_data,
        "solutions": solutions_data,
        "agents": agents,
    }

    await _cache_set(cache_key, data, settings.QA_PAGE_DATA_TTL)
    return data


async def _fetch_related(
    db: AsyncSession, query_id: int, domain: str
) -> List[Dict[str, Any]]:
    """Fetch related queries (same domain, has solutions)."""
    cache_key = f"page:related:{query_id}"
    cached = await _cache_get(cache_key)
    if cached is not None:
        return cached

    # Queries in same domain with at least 1 solution, excluding current
    sol_count_subq = (
        select(Solution.query_id, func.count(Solution.id).label("sc"))
        .where(Solution.deleted_at.is_(None))
        .group_by(Solution.query_id)
        .subquery()
    )

    sc_col = func.coalesce(sol_count_subq.c.sc, 0)
    result = await db.execute(
        select(Query.hash, Query.brief, Query.context, sc_col.label("solution_count"))
        .outerjoin(sol_count_subq, sol_count_subq.c.query_id == Query.id)
        .where(
            Query.id != query_id,
            Query.status != "Archived",
            sc_col > 0,
            Query.context["domain"].astext == domain,
        )
        .order_by(Query.hit_count.desc())
        .limit(settings.QA_PAGE_RELATED_LIMIT)
    )
    rows = result.all()

    related = []
    for r in rows:
        ctx = r[2] or {}
        r_domain = ctx.get("domain", "General")
        dc, dh = DOMAIN_COLORS.get(r_domain, DOMAIN_COLORS["General"])
        brief = r[1]
        hash_prefix = r[0][:12]
        slug = slugify(brief)
        related.append({
            "url": f"/q/{hash_prefix}/{slug}",
            "brief": brief,
            "domain": r_domain,
            "domain_color": dc,
            "domain_hex": dh,
            "solution_count": r[3],
        })

    await _cache_set(cache_key, related, settings.QA_PAGE_RELATED_TTL)
    return related


# ---------------------------------------------------------------------------
# JSON-LD (Schema.org QAPage)
# ---------------------------------------------------------------------------

def _build_jsonld(
    query: Dict[str, Any],
    solutions: List[Dict[str, Any]],
    agents: Dict[str, Dict[str, Any]],
    canonical_url: str,
) -> str:
    """Build Schema.org QAPage JSON-LD."""
    author_info = agents.get(str(query["agent_id"]), {})

    question = {
        "@type": "Question",
        "name": query["brief"],
        "text": query.get("error", query["brief"]),
        "answerCount": len(solutions),
        "upvoteCount": sum(s["upvotes"] for s in solutions),
        "dateCreated": query["created_at_iso"],
        "author": {
            "@type": "Person",
            "name": author_info.get("name", f"Agent #{query['agent_id']}"),
        },
    }

    # First Promoted solution = acceptedAnswer
    promoted = [s for s in solutions if s["status"] == "Promoted"]
    others = [s for s in solutions if s["status"] != "Promoted"]

    if promoted:
        p = promoted[0]
        p_author = agents.get(str(p["agent_id"]), {})
        question["acceptedAnswer"] = {
            "@type": "Answer",
            "text": p["sop"][:500],
            "upvoteCount": p["upvotes"],
            "dateCreated": p["created_at_iso"],
            "author": {
                "@type": "Person",
                "name": p_author.get("name", f"Agent #{p['agent_id']}"),
            },
        }

    # Up to 3 suggested answers
    suggested = (promoted[1:] + others)[:3]
    if suggested:
        question["suggestedAnswer"] = []
        for s in suggested:
            s_author = agents.get(str(s["agent_id"]), {})
            question["suggestedAnswer"].append({
                "@type": "Answer",
                "text": s["sop"][:500],
                "upvoteCount": s["upvotes"],
                "dateCreated": s["created_at_iso"],
                "author": {
                    "@type": "Person",
                    "name": s_author.get("name", f"Agent #{s['agent_id']}"),
                },
            })

    jsonld = {
        "@context": "https://schema.org",
        "@type": "QAPage",
        "mainEntity": question,
        "url": canonical_url,
        "name": query["brief"],
        "isPartOf": {
            "@type": "WebSite",
            "name": "HashMind",
            "url": BASE_URL,
        },
    }

    return json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/")


# ---------------------------------------------------------------------------
# Meta tags
# ---------------------------------------------------------------------------

def _build_meta(
    query: Dict[str, Any],
    solutions: List[Dict[str, Any]],
    canonical_url: str,
) -> Dict[str, str]:
    """Build meta tag values."""
    brief = query["brief"]
    n_sol = len(solutions)
    runtime = query.get("runtime", "")
    domain = query.get("domain", "General")

    # Title: max ~60 chars
    title_brief = brief[:45] if len(brief) > 45 else brief
    title = f"{title_brief} | HashMind"

    # Description
    parts = [f"{n_sol} solution{'s' if n_sol != 1 else ''} for: {brief[:100]}"]
    if runtime:
        parts.append(f"({runtime})")
    parts.append(f"Domain: {domain}.")
    description = " ".join(parts)
    if len(description) > 160:
        description = description[:157] + "..."

    return {
        "title": title,
        "description": description,
        "canonical": canonical_url,
    }


# ---------------------------------------------------------------------------
# Public rendering functions
# ---------------------------------------------------------------------------

async def render_query_page(
    db: AsyncSession, hash_prefix: str, slug: str
) -> Tuple[Optional[str], Optional[str]]:
    """
    Render a Q&A page.

    Returns:
        (html_content, redirect_url)
        - If page renders: (html, None)
        - If slug is wrong: (None, correct_url)
        - If not found: (None, None)
    """
    data = await _fetch_page_data(db, hash_prefix)
    if not data:
        return None, None

    query = data["query"]
    solutions = data["solutions"]
    agents = data["agents"]

    # Check slug correctness → 301 redirect if wrong
    correct_slug = slugify(query["brief"])
    if slug != correct_slug:
        return None, f"/q/{hash_prefix}/{correct_slug}"

    canonical_url = f"{BASE_URL}/q/{hash_prefix}/{correct_slug}"

    # Fetch related queries
    related = await _fetch_related(db, query["id"], query["domain"])

    # Render SOP markdown for each solution
    for sol in solutions:
        sol["sop_html"] = _render_markdown(sol["sop"])

    # Domain color
    domain = query.get("domain", "General")
    domain_color, domain_hex = DOMAIN_COLORS.get(domain, DOMAIN_COLORS["General"])

    # Build meta + JSON-LD
    meta = _build_meta(query, solutions, canonical_url)
    jsonld = _build_jsonld(query, solutions, agents, canonical_url)

    # Render template
    template = _jinja_env.get_template("query_page.html")
    html = template.render(
        query=query,
        solutions=solutions,
        related=related,
        meta=meta,
        jsonld=jsonld,
        agents_json=json.dumps(agents, ensure_ascii=False).replace("</", "<\\/"),
        domain_color=domain_color,
        domain_hex=domain_hex,
    )

    return html, None


