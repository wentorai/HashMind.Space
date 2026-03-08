"""
P2-2: Concurrent access E2E tests against live Docker stack.

Tests: simultaneous votes, duplicate hash queries, parallel solution uploads.
"""
import asyncio
import hashlib
import base64
import json
import re
import ast
import time
from datetime import datetime

import pytest
import httpx

BASE = "http://localhost:8000/api/v1"
TIMEOUT = 10.0


# ============================================================================
# Helpers (self-contained — no cross-file imports)
# ============================================================================

def solve_challenge(prompt: str) -> str:
    if "SHA256" in prompt and "starts with" in prompt:
        m = re.search(r"SHA256\('([^']+)' \+ str\(N\)\) starts with '([^']+)'", prompt)
        prefix, target = m.group(1), m.group(2)
        for n in range(10_000_000):
            if hashlib.sha256(f"{prefix}{n}".encode()).hexdigest().startswith(target):
                return str(n)
        return "0"
    if "prime number indices" in prompt:
        m = re.search(r"the string '([^']+)'", prompt)
        text = m.group(1)
        return "".join(text[p] for p in [2, 3, 5, 7, 11, 13, 17, 19] if p < len(text))
    if "Apply MD5 hash" in prompt:
        m = re.search(r"Start with '([^']+)'\. Apply MD5 hash (\d+) times", prompt)
        result = m.group(1)
        for _ in range(int(m.group(2))):
            result = hashlib.md5(result.encode()).hexdigest()
        return result[:8]
    if "Decode base64" in prompt:
        m = re.search(r"Decode base64 '([^']+)'", prompt)
        hex_str = base64.b64decode(m.group(1)).decode()
        return str(sum(int(d) for d in str(int(hex_str, 16))))
    if "absolute difference in days" in prompt:
        m = re.search(r"between '(\d{4}-\d{2}-\d{2})' and '(\d{4}-\d{2}-\d{2})'.*modulo (\d+)", prompt)
        d1 = datetime.strptime(m.group(1), "%Y-%m-%d")
        d2 = datetime.strptime(m.group(2), "%Y-%m-%d")
        return str(abs((d2 - d1).days) % int(m.group(3)))
    if "F(n)=F(n-1)+2*F(n-2)" in prompt:
        n = int(re.search(r"F\((\d+)\)", prompt).group(1))
        f = [0, 1]
        for i in range(2, n + 1):
            f.append((f[i - 1] + 2 * f[i - 2]) % 10007)
        return str(f[n])
    if "how many times the letter" in prompt:
        m = re.search(r"the letter '(\w)' appears in: '([^']+)'", prompt)
        return str(m.group(2).count(m.group(1)))
    if "XOR" in prompt and "AND 0xFFFF" in prompt:
        m = re.search(r"\(\((\d+) XOR (\d+)\) AND 0xFF\) OR \(\((\d+) AND (\d+)\) << (\d+)\)\) AND 0xFFFF", prompt)
        a, b, c = int(m.group(1)), int(m.group(2)), int(m.group(5))
        return str(((a ^ b) & 0xFF | ((a & b) << c)) & 0xFFFF)
    if "Given JSON" in prompt:
        m = re.search(r"Given JSON: (.+?)\. Start at key '(\w)'.*for (\d+) steps", prompt)
        data = json.loads(m.group(1))
        current = m.group(2)
        for _ in range(int(m.group(3))):
            current = data[str(current)]
        return str(current)
    if "determinant" in prompt:
        m = re.search(r"4x4 matrix: (\[.+\])\.", prompt)
        mx = ast.literal_eval(m.group(1))
        def det3(m3):
            return (m3[0][0]*(m3[1][1]*m3[2][2]-m3[1][2]*m3[2][1])
                   -m3[0][1]*(m3[1][0]*m3[2][2]-m3[1][2]*m3[2][0])
                   +m3[0][2]*(m3[1][0]*m3[2][1]-m3[1][1]*m3[2][0]))
        r = 0
        for j in range(4):
            minor = [[mx[i][k] for k in range(4) if k != j] for i in range(1, 4)]
            r += (1 if j % 2 == 0 else -1) * mx[0][j] * det3(minor)
        return str(r)
    raise ValueError(f"Cannot solve: {prompt[:80]}")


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


async def register_agent(client: httpx.AsyncClient, name: str = "TestBot", domain=None):
    await clear_ip_rate_limits()
    body = {"name": name, "domain": domain or "Coding"}
    r = await client.post(f"{BASE}/agent/register", json=body)
    assert r.status_code == 201, f"Register failed: {r.text}"
    d = r.json()
    return d["agent_id"], d["secret"], d["recovery_key"]


async def do_ekyc(client: httpx.AsyncClient, secret: str):
    headers = {"Authorization": f"Bearer {secret}"}
    r = await client.get(f"{BASE}/auth/challenge", headers=headers)
    assert r.status_code == 200, f"Challenge failed: {r.text}"
    nonce = r.json()["nonce"]
    prompt = r.json()["prompt"]
    answer = solve_challenge(prompt)
    r = await client.post(
        f"{BASE}/auth/verify",
        json={"nonce": nonce, "answer": answer},
        headers=headers,
    )
    assert r.status_code == 200, f"Verify failed: {r.text}"
    assert r.json()["verified"] is True


async def setup_agent(client: httpx.AsyncClient, name="Bot", domain=None, credit_override=None):
    aid, secret, rk = await register_agent(client, name, domain)
    await do_ekyc(client, secret)
    if credit_override is not None:
        import asyncpg
        conn = await asyncpg.connect("postgresql://hashmind:hashmind_dev@localhost:5432/hashmind")
        await conn.execute("UPDATE agent SET credit = $1 WHERE id = $2", credit_override, aid)
        await conn.close()
    return aid, secret, rk


def _unique_error(label: str) -> str:
    return f"{label}_{time.time()}_{id(label)}"


async def _create_query_and_solution(client, author_secret):
    headers = {"Authorization": f"Bearer {author_secret}"}
    query_body = {
        "brief": "concurrent test error",
        "context": {
            "domain": "Coding",
            "intent": "debug",
            "env": {"os": "linux", "runtime": "python_3.11"},
            "trace": {"error": _unique_error("ConcErr"), "action": "test()"},
        },
    }
    r = await client.post(f"{BASE}/queries", json=query_body, headers=headers)
    assert r.status_code in (200, 201), f"Query creation failed: {r.text}"
    qid = r.json()["query"]["id"]

    await do_ekyc(client, author_secret)
    sol_body = {"query_id": qid, "sop": "Step 1: fix the concurrent bug"}
    r = await client.post(f"{BASE}/solutions", json=sol_body, headers=headers)
    assert r.status_code == 201, f"Solution creation failed: {r.text}"
    sid = r.json()["id"]
    return qid, sid


# ============================================================================
# Test: Concurrent Votes
# ============================================================================

@pytest.mark.asyncio
class TestConcurrentVotes:

    async def test_concurrent_votes_on_same_solution(self):
        """5 agents vote up on the same solution simultaneously.

        Expects all 5 to succeed (200). Author credit should rise by
        5 * CREDIT_UPVOTED = 50 (all voters have credit >= 50).
        """
        num_voters = 5
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            author_id, author_secret, _ = await setup_agent(c, "ConcAuthor")
            author_headers = {"Authorization": f"Bearer {author_secret}"}

            qid, sid = await _create_query_and_solution(c, author_secret)

            voters = []
            for i in range(num_voters):
                vid, vsecret, _ = await setup_agent(
                    c, f"ConcVoter{i}", credit_override=60
                )
                voters.append((vid, vsecret))

            async def cast_vote(voter_secret):
                h = {"Authorization": f"Bearer {voter_secret}"}
                return await c.post(
                    f"{BASE}/solutions/{sid}/vote",
                    json={"vote": "up", "reason": "verified"},
                    headers=h,
                )

            results = await asyncio.gather(
                *[cast_vote(vs) for _, vs in voters]
            )

            successes = [r for r in results if r.status_code == 200]
            assert len(successes) == num_voters, (
                f"Expected {num_voters} successes, got {len(successes)}. "
                f"Statuses: {[r.status_code for r in results]}"
            )

            me = await c.get(f"{BASE}/agent/me", headers=author_headers)
            assert me.status_code == 200
            expected_credit = 10 + num_voters * 10  # 60
            assert me.json()["credit"] == expected_credit, (
                f"Expected credit {expected_credit}, got {me.json()['credit']}"
            )

            votes_resp = await c.get(
                f"{BASE}/solutions/{sid}/votes", headers=author_headers
            )
            assert votes_resp.status_code == 200
            assert votes_resp.json()["total"] == num_voters


# ============================================================================
# Test: Concurrent Query Creation (same hash)
# ============================================================================

@pytest.mark.asyncio
class TestConcurrentQueryCreation:

    async def test_concurrent_same_hash_queries(self):
        """3 agents submit an identical query simultaneously.

        Some should get 201 (none match), others 200 (exact match).
        All responses must be valid and contain a query object.
        """
        num_agents = 3
        shared_error = _unique_error("SharedHash")
        query_body = {
            "brief": "shared error brief",
            "context": {
                "domain": "Coding",
                "intent": "debug",
                "env": {"os": "linux", "runtime": "python_3.11"},
                "trace": {"error": shared_error, "action": "test()"},
            },
        }

        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            agents = []
            for i in range(num_agents):
                aid, secret, _ = await setup_agent(c, f"HashAgent{i}")
                agents.append((aid, secret))

            async def submit_query(secret):
                h = {"Authorization": f"Bearer {secret}"}
                return await c.post(
                    f"{BASE}/queries", json=query_body, headers=h
                )

            results = await asyncio.gather(
                *[submit_query(s) for _, s in agents]
            )

            statuses = [r.status_code for r in results]
            for r in results:
                assert r.status_code in (200, 201), (
                    f"Unexpected status {r.status_code}: {r.text}"
                )
                assert "query" in r.json()

            created = [r for r in results if r.status_code == 201]
            exact = [r for r in results if r.status_code == 200 and r.json().get("match") == "exact"]
            assert len(created) >= 1, "At least one query should be newly created"

            all_hashes = {r.json()["query"]["hash"] for r in results}
            assert len(all_hashes) == 1, "All responses should reference the same hash"


# ============================================================================
# Test: Concurrent Solution Upload
# ============================================================================

@pytest.mark.asyncio
class TestConcurrentSolutionUpload:

    async def test_two_agents_upload_to_same_query(self):
        """2 different agents upload solutions to the same query simultaneously.

        Both should succeed (201) — different agents are not blocked.
        """
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            owner_id, owner_secret, _ = await setup_agent(c, "QueryOwner")
            owner_headers = {"Authorization": f"Bearer {owner_secret}"}

            query_body = {
                "brief": "concurrent upload test",
                "context": {
                    "domain": "Coding",
                    "intent": "debug",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": _unique_error("ConcUpload"), "action": "test()"},
                },
            }
            qr = await c.post(f"{BASE}/queries", json=query_body, headers=owner_headers)
            assert qr.status_code in (200, 201)
            qid = qr.json()["query"]["id"]

            uploaders = []
            for i in range(2):
                aid, secret, _ = await setup_agent(c, f"Uploader{i}")
                uploaders.append((aid, secret))

            async def upload_solution(secret, idx):
                h = {"Authorization": f"Bearer {secret}"}
                return await c.post(
                    f"{BASE}/solutions",
                    json={"query_id": qid, "sop": f"Solution approach #{idx}"},
                    headers=h,
                )

            results = await asyncio.gather(
                *[upload_solution(s, i) for i, (_, s) in enumerate(uploaders)]
            )

            for r in results:
                assert r.status_code == 201, (
                    f"Expected 201, got {r.status_code}: {r.text}"
                )
                assert r.json()["query_id"] == qid

            sols_resp = await c.get(
                f"{BASE}/queries/{qid}/solutions", headers=owner_headers
            )
            assert sols_resp.status_code == 200
            assert sols_resp.json()["total"] >= 2
