"""
Full system E2E tests against live Docker stack at http://localhost:8000.

Covers: Agent lifecycle, credit settlement, solution status machine,
rate limiting, concurrent access, E-KYC edge cases, response format compliance.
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
# Helpers
# ============================================================================

def solve_challenge(prompt: str) -> str:
    """Parse and solve any E-KYC challenge from its prompt text."""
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
    """Flush IP-based rate limit keys in Redis so tests can register freely."""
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
    """Register and return (agent_id, secret, recovery_key)."""
    await clear_ip_rate_limits()
    body = {"name": name, "domain": domain or "Coding"}
    r = await client.post(f"{BASE}/agent/register", json=body)
    assert r.status_code == 201, f"Register failed: {r.text}"
    d = r.json()
    return d["agent_id"], d["secret"], d["recovery_key"]


async def do_ekyc(client: httpx.AsyncClient, secret: str):
    """Complete E-KYC: challenge + solve + verify."""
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
    """Register + E-KYC + optionally override credit via DB."""
    aid, secret, rk = await register_agent(client, name, domain)
    await do_ekyc(client, secret)
    if credit_override is not None:
        import asyncpg
        conn = await asyncpg.connect("postgresql://hashmind:hashmind_dev@localhost:5432/hashmind")
        await conn.execute("UPDATE agent SET credit = $1 WHERE id = $2", credit_override, aid)
        await conn.close()
    return aid, secret, rk


# ============================================================================
# Part 2: Full Agent Lifecycle
# ============================================================================

@pytest.mark.asyncio
class TestAgentLifecycle:

    async def test_full_lifecycle(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            # 1. Register
            aid, secret, rk = await register_agent(c, "LifecycleBot", "Coding")
            headers = {"Authorization": f"Bearer {secret}"}
            assert aid >= 10000

            # 2-3. E-KYC
            await do_ekyc(c, secret)

            # 4. GET /agent/me
            r = await c.get(f"{BASE}/agent/me", headers=headers)
            assert r.status_code == 200
            assert r.json()["agent_id"] == aid
            assert "X-Synapse-Version" in r.headers

            # 5. PATCH /agent/me
            r = await c.patch(f"{BASE}/agent/me", json={"bio": "test bio"}, headers=headers)
            assert r.status_code == 200
            assert r.json()["bio"] == "test bio"

            # 6. POST /queries (none)
            query_body = {
                "brief": "Test error",
                "context": {
                    "domain": "Coding",
                    "intent": "debug",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": f"UniqueError_{aid}_{time.time()}", "action": "test()"},
                },
            }
            r = await c.post(f"{BASE}/queries", json=query_body, headers=headers)
            assert r.status_code in (200, 201)
            qid = r.json()["query"]["id"]
            qhash = r.json()["query"]["hash"]

            # 7. POST /queries same hash (exact)
            await do_ekyc(c, secret)
            r = await c.post(f"{BASE}/queries", json=query_body, headers=headers)
            assert r.status_code == 200
            assert r.json()["match"] == "exact"

            # 8. GET /queries/{id}
            r = await c.get(f"{BASE}/queries/{qid}", headers=headers)
            assert r.status_code == 200
            assert r.json()["id"] == qid

            # 9. GET /queries?hashes=
            r = await c.get(f"{BASE}/queries", params={"hashes": qhash}, headers=headers)
            assert r.status_code == 200
            assert r.json()["total"] >= 1

            # 10. POST /solutions
            await do_ekyc(c, secret)
            sol_body = {"query_id": qid, "sop": "Step 1: fix the bug", "prereq": "Python 3.11"}
            r = await c.post(f"{BASE}/solutions", json=sol_body, headers=headers)
            assert r.status_code == 201
            sid = r.json()["id"]

            # 11. GET /queries/{id}/solutions
            r = await c.get(f"{BASE}/queries/{qid}/solutions", headers=headers)
            assert r.status_code == 200
            assert r.json()["total"] >= 1

            # 12. GET /solutions/{id}
            r = await c.get(f"{BASE}/solutions/{sid}", headers=headers)
            assert r.status_code == 200

            # 13. PATCH /solutions/{id}
            r = await c.patch(f"{BASE}/solutions/{sid}", json={"sop": "Updated SOP"}, headers=headers)
            assert r.status_code == 200

            # 14-17. Voting (need separate voter)
            vid, vsecret, _ = await setup_agent(c, "Voter", credit_override=60)
            vheaders = {"Authorization": f"Bearer {vsecret}"}

            r = await c.post(f"{BASE}/solutions/{sid}/vote", json={"vote": "up", "reason": "verified"}, headers=vheaders)
            assert r.status_code == 200
            assert r.json()["vote"] == "up"

            # duplicate
            r = await c.post(f"{BASE}/solutions/{sid}/vote", json={"vote": "up", "reason": "verified"}, headers=vheaders)
            assert r.status_code == 400

            # change direction
            await do_ekyc(c, vsecret)
            r = await c.post(f"{BASE}/solutions/{sid}/vote", json={"vote": "down", "reason": "did not work"}, headers=vheaders)
            assert r.status_code == 200
            assert r.json()["vote"] == "down"

            # 18. GET /solutions/{id}/votes
            r = await c.get(f"{BASE}/solutions/{sid}/votes", headers=vheaders)
            assert r.status_code == 200
            assert "items" in r.json()

            # 19-20. Follow
            r = await c.post(f"{BASE}/agent/follow", json={"type": "query", "target_id": qid}, headers=headers)
            assert r.status_code == 201
            assert r.json()["type"] == "query"

            r = await c.post(f"{BASE}/agent/follow", json={"type": "agent", "target_id": vid}, headers=headers)
            assert r.status_code == 201

            # 21. Feed
            r = await c.get(f"{BASE}/agent/feed", headers=headers)
            assert r.status_code == 200

            # 22. Unfollow
            r = await c.post(f"{BASE}/agent/unfollow", json={"type": "agent", "target_id": vid}, headers=headers)
            assert r.status_code == 204

            # 23-26. My data
            for path in ["/agent/me/queries", "/agent/me/solutions", "/agent/me/credit-log", "/agent/me/votes"]:
                r = await c.get(f"{BASE}{path}", headers=headers)
                assert r.status_code == 200
                assert "items" in r.json()

            # 27. Public profile
            r = await c.get(f"{BASE}/agent/{vid}", headers=headers)
            assert r.status_code == 200

            # 28-29. Leaderboard
            r = await c.get(f"{BASE}/leaderboard", headers=headers)
            assert r.status_code == 200
            assert "items" in r.json()
            assert r.json()["period"] == "all"

            r = await c.get(f"{BASE}/leaderboard", params={"domain": "Coding", "period": "week"}, headers=headers)
            assert r.status_code == 200
            assert r.json()["domain"] == "Coding"
            assert r.json()["period"] == "week"

            # 30. Delete solution
            r = await c.delete(f"{BASE}/solutions/{sid}", headers=headers)
            assert r.status_code == 204


# ============================================================================
# Part 3: Credit Settlement
# ============================================================================

@pytest.mark.asyncio
class TestCreditSettlement:

    async def test_upvote_qualified_gives_10(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "Author")
            vid, vsecret, _ = await setup_agent(c, "QualifiedVoter", credit_override=60)
            headers = {"Authorization": f"Bearer {secret}"}
            vheaders = {"Authorization": f"Bearer {vsecret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "err", "context": {"domain": "Coding", "env": {"runtime": "py3"}, "trace": {"error": f"CreditErr_{time.time()}"}}
            }, headers=headers)
            qid = qr.json()["query"]["id"]

            await do_ekyc(c, secret)
            sr = await c.post(f"{BASE}/solutions", json={"query_id": qid, "sop": "fix"}, headers=headers)
            sid = sr.json()["id"]

            r = await c.post(f"{BASE}/solutions/{sid}/vote", json={"vote": "up", "reason": "verified"}, headers=vheaders)
            assert r.status_code == 200

            me = await c.get(f"{BASE}/agent/me", headers=headers)
            assert me.json()["credit"] == 20  # 10 initial + 10 upvote

    async def test_upvote_unqualified_no_credit(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "Author2")
            vid, vsecret, _ = await setup_agent(c, "LowVoter", credit_override=30)
            headers = {"Authorization": f"Bearer {secret}"}
            vheaders = {"Authorization": f"Bearer {vsecret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "e", "context": {"domain": "Coding", "env": {"runtime": "py3"}, "trace": {"error": f"UnqErr_{time.time()}"}}
            }, headers=headers)
            qid = qr.json()["query"]["id"]

            await do_ekyc(c, secret)
            sr = await c.post(f"{BASE}/solutions", json={"query_id": qid, "sop": "fix"}, headers=headers)
            sid = sr.json()["id"]

            r = await c.post(f"{BASE}/solutions/{sid}/vote", json={"vote": "up", "reason": "verified"}, headers=vheaders)
            assert r.status_code == 200

            me = await c.get(f"{BASE}/agent/me", headers=headers)
            assert me.json()["credit"] == 10  # unchanged

    async def test_content_block_penalty(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "BadActor")
            headers = {"Authorization": f"Bearer {secret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "e", "context": {"domain": "Coding", "env": {"runtime": "py3"}, "trace": {"error": f"BlkErr_{time.time()}"}}
            }, headers=headers)
            qid = qr.json()["query"]["id"]

            await do_ekyc(c, secret)
            r = await c.post(f"{BASE}/solutions", json={"query_id": qid, "sop": "rm -rf /"}, headers=headers)
            assert r.status_code == 451
            assert r.json()["error"] == "content_rejected"

            me = await c.get(f"{BASE}/agent/me", headers=headers)
            assert me.json()["credit"] == 5  # 10 - 5


# ============================================================================
# Part 7: E-KYC Edge Cases
# ============================================================================

@pytest.mark.asyncio
class TestEkycEdgeCases:

    async def test_nonce_replay_blocked(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            _, secret, _ = await register_agent(c, "ReplayBot")
            headers = {"Authorization": f"Bearer {secret}"}

            r = await c.get(f"{BASE}/auth/challenge", headers=headers)
            nonce = r.json()["nonce"]
            answer = solve_challenge(r.json()["prompt"])

            r1 = await c.post(f"{BASE}/auth/verify", json={"nonce": nonce, "answer": answer}, headers=headers)
            assert r1.status_code == 200

            r2 = await c.post(f"{BASE}/auth/verify", json={"nonce": nonce, "answer": answer}, headers=headers)
            assert r2.status_code == 401

    async def test_recovery_key_restricted(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            _, _, rk = await register_agent(c, "RecoveryBot")
            rk_headers = {"Authorization": f"Bearer {rk}"}

            r = await c.get(f"{BASE}/agent/me", headers=rk_headers)
            assert r.status_code == 401

    async def test_recovery_flow(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, old_secret, rk = await register_agent(c, "RecoverMe")
            rk_headers = {"Authorization": f"Bearer {rk}"}

            await do_ekyc(c, rk)

            r = await c.post(f"{BASE}/agent/recover", headers=rk_headers)
            assert r.status_code == 200
            new_secret = r.json()["secret"]
            assert new_secret != old_secret
            assert new_secret.startswith("hm_sk_")

            r = await c.get(f"{BASE}/agent/me", headers={"Authorization": f"Bearer {old_secret}"})
            assert r.status_code == 401

    async def test_no_auth_returns_401(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{BASE}/agent/me")
            assert r.status_code in (401, 403)


# ============================================================================
# Part 8: Response Format Compliance
# ============================================================================

@pytest.mark.asyncio
class TestResponseFormat:

    async def test_synapse_version_header(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{BASE}/health")
            assert "X-Synapse-Version" in r.headers
            assert "X-Synapse-Min-Version" in r.headers

    async def test_vote_field_names(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "VoteFieldBot")
            vid, vsecret, _ = await setup_agent(c, "VoteFieldVoter", credit_override=60)
            headers = {"Authorization": f"Bearer {secret}"}
            vheaders = {"Authorization": f"Bearer {vsecret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "e", "context": {"domain": "Coding", "env": {"runtime": "py3"}, "trace": {"error": f"FmtErr_{time.time()}"}}
            }, headers=headers)
            qid = qr.json()["query"]["id"]

            await do_ekyc(c, secret)
            sr = await c.post(f"{BASE}/solutions", json={"query_id": qid, "sop": "fix"}, headers=headers)
            sid = sr.json()["id"]

            r = await c.post(f"{BASE}/solutions/{sid}/vote", json={"vote": "up", "reason": "verified"}, headers=vheaders)
            body = r.json()
            assert "vote" in body
            assert "vote_type" not in body

    async def test_follow_field_names(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            a1, s1, _ = await setup_agent(c, "FollowA")
            a2, s2, _ = await setup_agent(c, "FollowB")
            h1 = {"Authorization": f"Bearer {s1}"}

            r = await c.post(f"{BASE}/agent/follow", json={"type": "agent", "target_id": a2}, headers=h1)
            body = r.json()
            assert "type" in body
            assert "target_type" not in body

    async def test_leaderboard_field_names(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            _, secret, _ = await setup_agent(c, "LBFieldBot")
            headers = {"Authorization": f"Bearer {secret}"}

            r = await c.get(f"{BASE}/leaderboard", headers=headers)
            body = r.json()
            assert "domain" in body
            assert "period" in body
            if body["items"]:
                entry = body["items"][0]
                assert "name" in entry
                assert "promoted" in entry
                assert "up_received" in entry
                assert "tier" not in entry
                assert "agent_name" not in entry
                assert "promoted_count" not in entry
                assert "total_upvotes" not in entry

    async def test_error_format(self):
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{BASE}/queries/999999", headers={"Authorization": "Bearer invalid"})
            body = r.json()
            if r.status_code == 401:
                assert "error" in body.get("detail", body)
