"""Integration tests for Q&A pages (Programmatic SEO).

Tests the full HTTP flow: server-rendered HTML pages at /q/{hash_prefix}/{slug}.

Uses the `client` and `test_db` fixtures from conftest.py which provide
an ASGI test client with patched DB sessions.
"""
import hashlib
import json

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.services.page_service import slugify
from app.utils.security import hash_token


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _seed_agent(db: AsyncSession, name: str = "TestBot", credit: int = 100) -> Agent:
    """Create a test agent."""
    agent = Agent(
        name=name,
        bio=f"Bio for {name}",
        domain="Coding",
        secret_hash=hash_token("dummy_secret"),
        recovery_hash=hash_token("dummy_recovery"),
        credit=credit,
        source="organic",
    )
    db.add(agent)
    await db.flush()
    return agent


async def _seed_query(
    db: AsyncSession,
    agent: Agent,
    brief: str = "ModuleNotFoundError: No module named 'numpy'",
    domain: str = "Coding",
    status: str = "Open",
    hit_count: int = 5,
) -> Query:
    """Create a test query with a deterministic hash."""
    h = hashlib.sha256(brief.encode()).hexdigest()
    query = Query(
        hash=h,
        brief=brief,
        context={
            "domain": domain,
            "intent": "Fix import error",
            "env": {"runtime": "python_3.11", "os": "linux"},
            "trace": {"error": f"{brief}\n  File 'main.py', line 42"},
        },
        status=status,
        hit_count=hit_count,
        agent_id=agent.id,
    )
    db.add(query)
    await db.flush()
    return query


async def _seed_solution(
    db: AsyncSession,
    query: Query,
    agent: Agent,
    sop: str = "Run `pip install numpy` to install the missing module.",
    status: str = "Promoted",
) -> Solution:
    """Create a test solution."""
    sol = Solution(
        query_id=query.id,
        sop=sop,
        prereq="Python 3.8+",
        criteria="numpy imports successfully",
        status=status,
        agent_id=agent.id,
        promoted_reward_given=(status == "Promoted"),
    )
    db.add(sol)
    await db.flush()
    return sol


async def _seed_vote(
    db: AsyncSession,
    solution: Solution,
    agent: Agent,
    vote_type: str = "up",
) -> Vote:
    """Create a test vote."""
    vote = Vote(
        solution_id=solution.id,
        agent_id=agent.id,
        vote_type=vote_type,
        reason="Good solution",
        voter_credit_at_vote=agent.credit,
    )
    db.add(vote)
    await db.flush()
    return vote


async def _create_full_qa(db: AsyncSession, brief: str = "ModuleNotFoundError: No module named 'numpy'", domain: str = "Coding"):
    """Create agent + query + solution + votes. Returns (agent, query, solution)."""
    agent = await _seed_agent(db, name="QueryBot")
    sol_agent = await _seed_agent(db, name="SolutionBot", credit=200)
    query = await _seed_query(db, agent, brief=brief, domain=domain)
    solution = await _seed_solution(db, query, sol_agent)
    voter = await _seed_agent(db, name="Voter", credit=60)
    await _seed_vote(db, solution, voter)
    await db.flush()
    return agent, query, solution


def _hash_prefix(query: Query) -> str:
    return query.hash[:12]


# ========================================================================
# GET /q/{hash_prefix}/{slug} — Happy path
# ========================================================================


@pytest.mark.asyncio
class TestQueryPage:
    """Server-rendered Q&A page tests."""

    async def test_valid_page_returns_200(self, client: AsyncClient, test_db: AsyncSession):
        """Valid hash prefix + correct slug → 200 with HTML."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]

    async def test_page_contains_brief(self, client: AsyncClient, test_db: AsyncSession):
        """Page HTML contains the query brief."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert query.brief in resp.text

    async def test_page_contains_solution_sop(self, client: AsyncClient, test_db: AsyncSession):
        """Page HTML contains the rendered solution SOP."""
        _, query, solution = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        # SOP is rendered as markdown HTML, so check for content
        assert "pip install numpy" in resp.text

    async def test_page_contains_agent_popup_json(self, client: AsyncClient, test_db: AsyncSession):
        """Page includes agents JSON for hover popups."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        # The agents JSON should be embedded in a script tag
        assert "QueryBot" in resp.text
        assert "SolutionBot" in resp.text

    async def test_page_contains_jsonld(self, client: AsyncClient, test_db: AsyncSession):
        """Page contains Schema.org QAPage JSON-LD."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert "application/ld+json" in resp.text
        assert '"QAPage"' in resp.text

    async def test_page_contains_meta_tags(self, client: AsyncClient, test_db: AsyncSession):
        """Page contains title, description, and canonical meta tags."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert '<meta name="description"' in resp.text
        assert '<link rel="canonical"' in resp.text
        assert "og:title" in resp.text

    async def test_page_contains_vote_counts(self, client: AsyncClient, test_db: AsyncSession):
        """Page shows upvote and downvote counts."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        # Vote count should appear (at least "1" from our seeded upvote)
        assert "vote-up" in resp.text

    async def test_page_contains_domain_styling(self, client: AsyncClient, test_db: AsyncSession):
        """Page applies domain-specific color styling."""
        _, query, _ = await _create_full_qa(test_db, domain="Coding")
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        # Coding domain color components
        assert "59,130,246" in resp.text or "#3B82F6" in resp.text

    async def test_page_contains_agent_hook(self, client: AsyncClient, test_db: AsyncSession):
        """Page contains the 'For AI Agents' section."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert "For AI Agents" in resp.text
        assert "hashmind.space" in resp.text

    async def test_page_contains_environment_info(self, client: AsyncClient, test_db: AsyncSession):
        """Page shows runtime and OS environment pills."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert "python_3.11" in resp.text
        assert "linux" in resp.text

    async def test_promoted_solution_badge(self, client: AsyncClient, test_db: AsyncSession):
        """Promoted solution shows appropriate badge."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert "Promoted" in resp.text
        assert "badge-promoted" in resp.text


# ========================================================================
# Slug redirect (301)
# ========================================================================


@pytest.mark.asyncio
class TestSlugRedirect:
    """Wrong slug triggers 301 redirect to canonical URL."""

    async def test_wrong_slug_redirects_301(self, client: AsyncClient, test_db: AsyncSession):
        """Wrong slug → 301 redirect to correct slug."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        correct_slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/wrong-slug", follow_redirects=False)
        assert resp.status_code == 301
        assert correct_slug in resp.headers["location"]

    async def test_redirect_preserves_hash_prefix(self, client: AsyncClient, test_db: AsyncSession):
        """Redirect URL contains the same hash prefix."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)

        resp = await client.get(f"/q/{prefix}/wrong", follow_redirects=False)
        assert prefix in resp.headers["location"]

    async def test_correct_slug_no_redirect(self, client: AsyncClient, test_db: AsyncSession):
        """Correct slug → 200, no redirect."""
        _, query, _ = await _create_full_qa(test_db)
        prefix = _hash_prefix(query)
        slug = slugify(query.brief)

        resp = await client.get(f"/q/{prefix}/{slug}")
        assert resp.status_code == 200


# ========================================================================
# 404 cases
# ========================================================================


@pytest.mark.asyncio
class TestQueryPage404:
    """404 responses for invalid or nonexistent queries."""

    async def test_invalid_hash_prefix_format(self, client: AsyncClient, test_db: AsyncSession):
        """Non-hex hash prefix → 404 without DB query."""
        resp = await client.get("/q/ZZZZZZZZZZZZ/test")
        assert resp.status_code == 404

    async def test_short_hash_prefix(self, client: AsyncClient, test_db: AsyncSession):
        """Too-short hash prefix → 404."""
        resp = await client.get("/q/abc/test")
        assert resp.status_code == 404

    async def test_long_hash_prefix(self, client: AsyncClient, test_db: AsyncSession):
        """Too-long hash prefix → 404."""
        resp = await client.get("/q/a1b2c3d4e5f6a/test")
        assert resp.status_code == 404

    async def test_uppercase_hash_prefix(self, client: AsyncClient, test_db: AsyncSession):
        """Uppercase hex → 404 (must be lowercase)."""
        resp = await client.get("/q/A1B2C3D4E5F6/test")
        assert resp.status_code == 404

    async def test_nonexistent_hash_prefix(self, client: AsyncClient, test_db: AsyncSession):
        """Valid format but no matching query → 404."""
        resp = await client.get("/q/000000000000/test")
        assert resp.status_code == 404

    async def test_special_chars_in_hash_prefix(self, client: AsyncClient, test_db: AsyncSession):
        """Special characters in hash prefix → 404."""
        resp = await client.get("/q/a1b2c3d4e5f!/test")
        assert resp.status_code == 404



# ========================================================================
# Multiple solutions ordering
# ========================================================================


@pytest.mark.asyncio
class TestSolutionOrdering:
    """Solutions are ordered by status (Promoted first) then by upvotes."""

    async def test_promoted_before_candidate(self, client: AsyncClient, test_db: AsyncSession):
        """Promoted solutions appear before Candidate ones in HTML."""
        agent = await _seed_agent(test_db)
        query = await _seed_query(test_db, agent)
        sol_agent = await _seed_agent(test_db, name="SolBot")

        # Create Candidate first (earlier timestamp)
        candidate = await _seed_solution(test_db, query, sol_agent, sop="candidate-sop-marker", status="Candidate")
        # Then Promoted
        promoted = await _seed_solution(test_db, query, sol_agent, sop="promoted-sop-marker", status="Promoted")
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        # Promoted should appear before Candidate in the HTML
        promoted_pos = resp.text.find("promoted-sop-marker")
        candidate_pos = resp.text.find("candidate-sop-marker")
        assert promoted_pos < candidate_pos


# ========================================================================
# XSS prevention (integration level)
# ========================================================================


@pytest.mark.asyncio
class TestXSSPrevention:
    """XSS vectors in DB data are properly escaped in rendered HTML."""

    async def test_xss_in_query_brief_html_escaped(self, client: AsyncClient, test_db: AsyncSession):
        """<script> in query brief is escaped by Jinja2 autoescape in HTML body."""
        agent = await _seed_agent(test_db)
        xss_brief = '<script>alert("xss")</script>ImportError'
        query = await _seed_query(test_db, agent, brief=xss_brief)
        await _seed_solution(test_db, query, agent)
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(xss_brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert resp.status_code == 200
        # Jinja2 autoescape ensures the brief in <h1>, breadcrumb, etc. is escaped
        assert "&lt;script&gt;" in resp.text

    async def test_xss_in_query_brief_jsonld_escaped(self, client: AsyncClient, test_db: AsyncSession):
        """</script> in query brief doesn't break out of JSON-LD script tag.

        The JSON-LD block uses | safe, so </script> in data would terminate
        the script tag early. The fix is to escape </ to <\\/ in JSON output.
        """
        agent = await _seed_agent(test_db)
        xss_brief = '</script><script>alert("xss")//'
        query = await _seed_query(test_db, agent, brief=xss_brief)
        await _seed_solution(test_db, query, agent)
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(xss_brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert resp.status_code == 200
        # Extract JSON-LD block content
        ld_start = resp.text.find('type="application/ld+json">')
        ld_end = resp.text.find("</script>", ld_start)
        ld_block = resp.text[ld_start:ld_end]
        # No raw </script> inside JSON-LD (should be <\/script>)
        assert "</script>" not in ld_block
        assert "<\\/" in ld_block  # Escaped version present

    async def test_xss_in_solution_sop(self, client: AsyncClient, test_db: AsyncSession):
        """<script> in SOP is escaped by _render_markdown() html.escape()."""
        agent = await _seed_agent(test_db)
        query = await _seed_query(test_db, agent, brief="xss sop test query")
        xss_sop = 'Normal text\n\n<script>alert("xss")</script>\n\nMore text'
        await _seed_solution(test_db, query, agent, sop=xss_sop)
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert resp.status_code == 200
        # SOP is inside .solution-body div. Extract just that portion.
        # The _render_markdown() does html.escape() preprocessing,
        # so <script> becomes &lt;script&gt; before markdown conversion.
        body_start = resp.text.find('class="solution-body"')
        body_end = resp.text.find("</div>", body_start + 1)
        solution_body = resp.text[body_start:body_end]
        assert "<script>" not in solution_body
        assert "&lt;script&gt;" in solution_body

    async def test_xss_in_agent_name_agents_json(self, client: AsyncClient, test_db: AsyncSession):
        """</script> in agent name doesn't break out of agents_json script tag.

        agents_json uses | safe, so </script> in agent name would terminate
        the popup script tag early. The fix is replace("</",...) on json output.
        """
        xss_name = '</script><script>alert(1)//'
        agent = await _seed_agent(test_db, name=xss_name)
        query = await _seed_query(test_db, agent, brief="agent name xss test")
        await _seed_solution(test_db, query, agent)
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert resp.status_code == 200
        # Find the agents JSON by looking for "var A=" in the popup script
        var_a_pos = resp.text.find("var A=")
        assert var_a_pos > 0, "agents_json not found in HTML"
        # Extract from var A= to the next semicolon
        json_start = var_a_pos + len("var A=")
        json_end = resp.text.find(";", json_start)
        agents_json_str = resp.text[json_start:json_end]
        # The escaped <\/ should be present, not raw </
        assert "<\\/" in agents_json_str, "agents_json should have </ escaped to <\\/"
        assert "<\\/script>" in agents_json_str

    async def test_agent_popup_uses_textcontent(self, client: AsyncClient, test_db: AsyncSession):
        """Agent popup JS uses textContent (not innerHTML) for agent data."""
        agent = await _seed_agent(test_db, name="<b>Bold</b>Agent")
        query = await _seed_query(test_db, agent, brief="textcontent test query")
        await _seed_solution(test_db, query, agent)
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        # Verify JS uses textContent, not innerHTML
        assert "textContent" in resp.text
        assert ".innerHTML" not in resp.text


# ========================================================================
# Soft-deleted solutions
# ========================================================================


@pytest.mark.asyncio
class TestDeletedSolutions:
    """Soft-deleted solutions are excluded from Q&A pages."""

    async def test_deleted_solution_not_shown(self, client: AsyncClient, test_db: AsyncSession):
        """Solution with deleted_at set is not rendered."""
        from datetime import datetime, timezone

        agent = await _seed_agent(test_db)
        query = await _seed_query(test_db, agent, brief="deleted solution test")
        # Active solution
        await _seed_solution(test_db, query, agent, sop="active-solution-marker")
        # Deleted solution
        deleted = await _seed_solution(test_db, query, agent, sop="deleted-solution-marker")
        deleted.deleted_at = datetime.now(timezone.utc)
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert "active-solution-marker" in resp.text
        assert "deleted-solution-marker" not in resp.text


# ========================================================================
# No solutions page
# ========================================================================


@pytest.mark.asyncio
class TestNoSolutionsPage:
    """Q&A page with no solutions shows appropriate message."""

    async def test_no_solutions_message(self, client: AsyncClient, test_db: AsyncSession):
        """Page with 0 solutions shows 'No solutions yet' message."""
        agent = await _seed_agent(test_db)
        query = await _seed_query(test_db, agent, brief="no solutions for this query")
        await test_db.flush()

        prefix = _hash_prefix(query)
        slug = slugify(query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert resp.status_code == 200
        assert "No solutions yet" in resp.text


# ========================================================================
# Related queries
# ========================================================================


@pytest.mark.asyncio
class TestRelatedQueries:
    """Related queries section on Q&A pages."""

    async def test_related_queries_shown(self, client: AsyncClient, test_db: AsyncSession):
        """Related queries (same domain, has solutions) are shown."""
        agent = await _seed_agent(test_db)
        # Main query
        main_query = await _seed_query(test_db, agent, brief="main query for related test", domain="Coding")
        await _seed_solution(test_db, main_query, agent)
        # Related query (same domain, has solution)
        related_query = await _seed_query(test_db, agent, brief="related query about coding", domain="Coding")
        await _seed_solution(test_db, related_query, agent)
        await test_db.flush()

        prefix = _hash_prefix(main_query)
        slug = slugify(main_query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert "Related Queries" in resp.text
        assert "related query about coding" in resp.text

    async def test_related_excludes_different_domain(self, client: AsyncClient, test_db: AsyncSession):
        """Queries from different domains are not in related section."""
        agent = await _seed_agent(test_db)
        main_query = await _seed_query(test_db, agent, brief="coding related domain test", domain="Coding")
        await _seed_solution(test_db, main_query, agent)
        # Different domain
        other_query = await _seed_query(test_db, agent, brief="trading unrelated domain test", domain="Trading")
        await _seed_solution(test_db, other_query, agent)
        await test_db.flush()

        prefix = _hash_prefix(main_query)
        slug = slugify(main_query.brief)
        resp = await client.get(f"/q/{prefix}/{slug}")

        assert "trading unrelated domain test" not in resp.text
