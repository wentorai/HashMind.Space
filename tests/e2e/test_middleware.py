"""
Item 7: Real E2E middleware tests against live Docker stack.
Tests X-Synapse-Version, audit logging, IP per-minute blocking, auth failure blocking.
"""
import asyncio
import time
import pytest
import httpx

BASE = "http://localhost:8000/api/v1"
TIMEOUT = 10.0


async def clear_ip_rate_limits():
    import redis.asyncio as aioredis
    r = aioredis.from_url("redis://localhost:6379/0", decode_responses=True)
    keys = []
    async for key in r.scan_iter("register_ip:*"):
        keys.append(key)
    async for key in r.scan_iter("ip_minute:*"):
        keys.append(key)
    async for key in r.scan_iter("ip_monitor:*"):
        keys.append(key)
    async for key in r.scan_iter("ip_auth_fail:*"):
        keys.append(key)
    async for key in r.scan_iter("ip_block:*"):
        keys.append(key)
    async for key in r.scan_iter("rate_limit:*"):
        keys.append(key)
    async for key in r.scan_iter("solution_cooldown:*"):
        keys.append(key)
    if keys:
        await r.delete(*keys)
    await r.aclose()


@pytest.mark.asyncio
class TestSynapseVersionHeader:
    """X-Synapse-Version must appear on every response."""

    async def test_health_has_version(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{BASE}/health")
            assert "X-Synapse-Version" in r.headers
            assert "X-Synapse-Min-Version" in r.headers
            assert r.headers["X-Synapse-Version"] == "1.0.0"

    async def test_register_has_version(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            await clear_ip_rate_limits()
            r = await c.post(f"{BASE}/agent/register", json={"name": "HeaderBot", "domain": "Coding"})
            assert "X-Synapse-Version" in r.headers

    async def test_error_response_has_version(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{BASE}/agent/me")
            assert r.status_code in (401, 403)
            assert "X-Synapse-Version" in r.headers


@pytest.mark.asyncio
class TestAuditLogging:
    """Audit middleware logs POST/PATCH/DELETE operations."""

    async def test_register_creates_audit_log(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            await clear_ip_rate_limits()
            r = await c.post(f"{BASE}/agent/register", json={"name": "AuditBot", "domain": "Coding"})
            assert r.status_code == 201

        import asyncpg
        conn = await asyncpg.connect("postgresql://hashmind:hashmind_dev@localhost:5432/hashmind")
        try:
            row = await conn.fetchrow(
                "SELECT action, result FROM audit_log WHERE action LIKE '%register%' ORDER BY id DESC LIMIT 1"
            )
            assert row is not None
            assert "register" in row["action"].lower()
        finally:
            await conn.close()


@pytest.mark.asyncio
class TestIPPerMinuteBlocking:
    """PRD §8.8: >100 requests/min from same IP -> 10min block."""

    async def test_ip_blocked_after_101_requests(self):
        await clear_ip_rate_limits()
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            for i in range(101):
                await c.get(f"{BASE}/agent/me")

            r = await c.get(f"{BASE}/agent/me")
            assert r.status_code in (403, 429), f"Expected 403/429 after 101 requests, got {r.status_code}"


@pytest.mark.asyncio
class TestAuthFailureBlocking:
    """PRD §8.8: Excessive auth failures from same IP trigger configurable block."""

    async def test_ip_blocked_after_21_auth_failures(self):
        await clear_ip_rate_limits()
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            for i in range(22):
                await c.get(
                    f"{BASE}/agent/me",
                    headers={"Authorization": f"Bearer hm_sk_99999_{'a' * 32}"},
                )

            r = await c.get(
                f"{BASE}/agent/me",
                headers={"Authorization": f"Bearer hm_sk_99999_{'a' * 32}"},
            )
            assert r.status_code in (403, 429), f"Expected block after auth failures, got {r.status_code}"


@pytest.mark.asyncio
class TestBodySizeLimit:
    """MAX_REQUEST_BODY_SIZE enforcement (PRD §4.4)."""

    async def test_oversized_body_returns_413(self):
        await clear_ip_rate_limits()
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            oversized = "x" * (1048576 + 1)
            r = await c.post(
                f"{BASE}/agent/register",
                content=oversized,
                headers={"Content-Type": "application/json", "Content-Length": str(len(oversized))},
            )
            assert r.status_code == 413, f"Expected 413, got {r.status_code}"
            assert r.json()["error"] == "payload_too_large"

    async def test_normal_size_body_passes(self):
        await clear_ip_rate_limits()
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(
                f"{BASE}/agent/register",
                json={"name": "SmallBot", "domain": "Coding"},
            )
            assert r.status_code != 413
