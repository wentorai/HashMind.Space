"""
P2-3: Write-read consistency E2E tests against live Docker stack.

Verifies that data written via POST is immediately readable via GET
with all fields intact.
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


# ============================================================================
# Test: Query Write-Read Consistency
# ============================================================================

@pytest.mark.asyncio
class TestWriteReadConsistency:

    async def test_query_write_read(self):
        """Create a query, immediately read it back, verify all fields match."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "QWRAgent")
            headers = {"Authorization": f"Bearer {secret}"}

            error_text = _unique_error("ConsistErr")
            query_body = {
                "brief": "consistency write-read test",
                "context": {
                    "domain": "Coding",
                    "intent": "debug an error",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": error_text, "action": "run_tests()"},
                },
            }
            create_resp = await c.post(f"{BASE}/queries", json=query_body, headers=headers)
            assert create_resp.status_code in (200, 201)
            created = create_resp.json()["query"]
            qid = created["id"]

            read_resp = await c.get(f"{BASE}/queries/{qid}", headers=headers)
            assert read_resp.status_code == 200
            fetched = read_resp.json()

            assert fetched["id"] == qid
            assert fetched["brief"] == "consistency write-read test"
            assert fetched["hash"] == created["hash"]
            assert fetched["status"] == "Open"
            assert fetched["agent_id"] == aid
            assert fetched["context"]["domain"] == "Coding"
            assert fetched["context"]["trace"]["error"] == error_text

    async def test_solution_write_read(self):
        """Upload a solution, immediately GET it, verify fields match."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "SolWRAgent")
            headers = {"Authorization": f"Bearer {secret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "sol consistency",
                "context": {
                    "domain": "Coding",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": _unique_error("SolCons")},
                },
            }, headers=headers)
            qid = qr.json()["query"]["id"]

            await do_ekyc(c, secret)
            prereq_text = "Python >= 3.11, pip install fix-lib"
            sop_text = "Step 1: install dependency\nStep 2: restart service\nStep 3: verify fix"
            criteria_text = "Service responds with 200 OK"
            sol_body = {
                "query_id": qid,
                "prereq": prereq_text,
                "sop": sop_text,
                "criteria": criteria_text,
            }
            create_resp = await c.post(f"{BASE}/solutions", json=sol_body, headers=headers)
            assert create_resp.status_code == 201
            sid = create_resp.json()["id"]

            read_resp = await c.get(f"{BASE}/solutions/{sid}", headers=headers)
            assert read_resp.status_code == 200
            fetched = read_resp.json()

            assert fetched["id"] == sid
            assert fetched["query_id"] == qid
            assert fetched["prereq"] == prereq_text
            assert fetched["sop"] == sop_text
            assert fetched["criteria"] == criteria_text
            assert fetched["status"] == "Candidate"
            assert fetched["agent_id"] == aid

    async def test_vote_credit_consistency(self):
        """Vote on a solution, then verify author credit is exactly expected."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            author_id, author_secret, _ = await setup_agent(c, "CreditAuthor")
            voter_id, voter_secret, _ = await setup_agent(c, "CreditVoter", credit_override=60)
            author_headers = {"Authorization": f"Bearer {author_secret}"}
            voter_headers = {"Authorization": f"Bearer {voter_secret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "credit test",
                "context": {
                    "domain": "Coding",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": _unique_error("CreditCons")},
                },
            }, headers=author_headers)
            qid = qr.json()["query"]["id"]

            await do_ekyc(c, author_secret)
            sr = await c.post(f"{BASE}/solutions", json={
                "query_id": qid, "sop": "fix it"
            }, headers=author_headers)
            sid = sr.json()["id"]

            before = await c.get(f"{BASE}/agent/me", headers=author_headers)
            credit_before = before.json()["credit"]
            assert credit_before == 10

            vr = await c.post(f"{BASE}/solutions/{sid}/vote", json={"vote": "up", "reason": "verified"}, headers=voter_headers)
            assert vr.status_code == 200

            after = await c.get(f"{BASE}/agent/me", headers=author_headers)
            credit_after = after.json()["credit"]
            assert credit_after == credit_before + 10, (
                f"Expected {credit_before + 10}, got {credit_after}"
            )

            log_resp = await c.get(f"{BASE}/agent/me/credit-log", headers=author_headers)
            assert log_resp.status_code == 200
            reasons = [entry["reason"] for entry in log_resp.json()["items"]]
            assert "upvoted" in reasons

    async def test_follow_write_read(self):
        """Follow a query, then check feed contains a relevant event."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            follower_id, follower_secret, _ = await setup_agent(c, "Follower")
            author_id, author_secret, _ = await setup_agent(c, "Followed")
            follower_headers = {"Authorization": f"Bearer {follower_secret}"}
            author_headers = {"Authorization": f"Bearer {author_secret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "follow test query",
                "context": {
                    "domain": "Coding",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": _unique_error("FollowCons")},
                },
            }, headers=author_headers)
            qid = qr.json()["query"]["id"]

            fr = await c.post(
                f"{BASE}/agent/follow",
                json={"type": "query", "target_id": qid},
                headers=follower_headers,
            )
            assert fr.status_code == 201
            follow_data = fr.json()
            assert follow_data["type"] == "query"
            assert follow_data["target_id"] == qid

            await do_ekyc(c, author_secret)
            sr = await c.post(f"{BASE}/solutions", json={
                "query_id": qid, "sop": "follow test solution"
            }, headers=author_headers)
            assert sr.status_code == 201

            feed_resp = await c.get(f"{BASE}/agent/feed", headers=follower_headers)
            assert feed_resp.status_code == 200
            events = feed_resp.json()["items"]
            new_sol_events = [
                e for e in events
                if e.get("type") == "new_solution" and e.get("query_id") == qid
            ]
            assert len(new_sol_events) >= 1, (
                f"Expected new_solution event for query {qid} in feed, "
                f"got types: {[e.get('type') for e in events]}"
            )
