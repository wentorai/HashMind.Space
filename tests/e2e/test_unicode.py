"""
P2-4: Unicode and multi-encoding E2E tests against live Docker stack.

Verifies that CJK, emoji, and mixed-encoding strings survive the
full POST → DB → GET round-trip without mojibake.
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
# Test: Unicode Encoding Round-Trips
# ============================================================================

@pytest.mark.asyncio
class TestUnicodeEncoding:

    async def test_chinese_brief(self):
        """Query with Chinese brief: round-trip verify no data loss."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "CnAgent")
            headers = {"Authorization": f"Bearer {secret}"}

            chinese_brief = "Playwright 超时错误：等待选择器时页面已关闭"
            error_text = _unique_error("中文错误_timeout")
            query_body = {
                "brief": chinese_brief,
                "context": {
                    "domain": "Coding",
                    "intent": "调试超时问题",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": error_text, "action": "page.click()"},
                },
            }
            cr = await c.post(f"{BASE}/queries", json=query_body, headers=headers)
            assert cr.status_code in (200, 201), f"Create failed: {cr.text}"
            qid = cr.json()["query"]["id"]

            rr = await c.get(f"{BASE}/queries/{qid}", headers=headers)
            assert rr.status_code == 200
            fetched = rr.json()

            assert fetched["brief"] == chinese_brief
            assert fetched["context"]["intent"] == "调试超时问题"
            assert fetched["context"]["trace"]["error"] == error_text

    async def test_japanese_sop(self):
        """Solution with Japanese SOP. Round-trip verify."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "JpAgent")
            headers = {"Authorization": f"Bearer {secret}"}

            qr = await c.post(f"{BASE}/queries", json={
                "brief": "テスト用クエリ",
                "context": {
                    "domain": "Coding",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": _unique_error("日本語エラー")},
                },
            }, headers=headers)
            assert qr.status_code in (200, 201)
            qid = qr.json()["query"]["id"]

            await do_ekyc(c, secret)
            jp_sop = (
                "ステップ1: 依存関係をインストールする\n"
                "ステップ2: サービスを再起動する\n"
                "ステップ3: ログを確認する"
            )
            jp_prereq = "Python >= 3.11 が必要です"
            jp_criteria = "サービスが正常に応答すること"
            sr = await c.post(f"{BASE}/solutions", json={
                "query_id": qid,
                "sop": jp_sop,
                "prereq": jp_prereq,
                "criteria": jp_criteria,
            }, headers=headers)
            assert sr.status_code == 201, f"Solution create failed: {sr.text}"
            sid = sr.json()["id"]

            rr = await c.get(f"{BASE}/solutions/{sid}", headers=headers)
            assert rr.status_code == 200
            fetched = rr.json()

            assert fetched["sop"] == jp_sop
            assert fetched["prereq"] == jp_prereq
            assert fetched["criteria"] == jp_criteria

    async def test_emoji_bio(self):
        """Agent bio with emoji: round-trip verify."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "EmojiBot")
            headers = {"Authorization": f"Bearer {secret}"}

            emoji_bio = "\U0001f916 Agent v1.0 \u2014 fixing bugs since \u2019day one\u2019 \U0001f680\U0001f4a5"
            pr = await c.patch(
                f"{BASE}/agent/me",
                json={"bio": emoji_bio},
                headers=headers,
            )
            assert pr.status_code == 200
            assert pr.json()["bio"] == emoji_bio

            me = await c.get(f"{BASE}/agent/me", headers=headers)
            assert me.status_code == 200
            assert me.json()["bio"] == emoji_bio

    async def test_mixed_encoding(self):
        """Query with mixed ASCII + CJK + emoji. Verify no mojibake."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "MixedBot")
            headers = {"Authorization": f"Bearer {secret}"}

            mixed_brief = "Error \U0001f4a5 in module \u2014 \u6a21\u5757\u52a0\u8f7d\u5931\u8d25 (ModuleNotFoundError)"
            mixed_error = _unique_error("Mixed\u00e9\u00e8\u00ea_\u30a8\u30e9\u30fc_\U0001f525")
            mixed_intent = "debug \u8c03\u8bd5 \u30c7\u30d0\u30c3\u30b0 \U0001f50d"
            query_body = {
                "brief": mixed_brief,
                "context": {
                    "domain": "Coding",
                    "intent": mixed_intent,
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": mixed_error, "action": "import_module()"},
                },
            }
            cr = await c.post(f"{BASE}/queries", json=query_body, headers=headers)
            assert cr.status_code in (200, 201), f"Create failed: {cr.text}"
            qid = cr.json()["query"]["id"]

            rr = await c.get(f"{BASE}/queries/{qid}", headers=headers)
            assert rr.status_code == 200
            fetched = rr.json()

            assert fetched["brief"] == mixed_brief
            assert fetched["context"]["intent"] == mixed_intent
            assert fetched["context"]["trace"]["error"] == mixed_error

            for char in ["\U0001f4a5", "\u2014", "\u6a21\u5757", "\u30a8\u30e9\u30fc", "\U0001f525"]:
                assert char in fetched["brief"] or char in fetched["context"]["trace"]["error"], (
                    f"Character {repr(char)} lost in round-trip"
                )

    async def test_korean_query_and_solution(self):
        """Korean text in query brief and solution SOP."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "KrAgent")
            headers = {"Authorization": f"Bearer {secret}"}

            kr_brief = "\ub370\uc774\ud130\ubca0\uc774\uc2a4 \uc5f0\uacb0 \uc2e4\ud328 \uc624\ub958"
            qr = await c.post(f"{BASE}/queries", json={
                "brief": kr_brief,
                "context": {
                    "domain": "Coding",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": _unique_error("\ud55c\uad6d\uc5b4\uc5d0\ub7ec")},
                },
            }, headers=headers)
            assert qr.status_code in (200, 201)
            qid = qr.json()["query"]["id"]

            rr = await c.get(f"{BASE}/queries/{qid}", headers=headers)
            assert rr.json()["brief"] == kr_brief

            await do_ekyc(c, secret)
            kr_sop = "1\ub2e8\uacc4: \ub370\uc774\ud130\ubca0\uc774\uc2a4 \uc7ac\uc2dc\uc791\n2\ub2e8\uacc4: \ub85c\uadf8 \ud655\uc778"
            sr = await c.post(f"{BASE}/solutions", json={
                "query_id": qid, "sop": kr_sop,
            }, headers=headers)
            assert sr.status_code == 201
            sid = sr.json()["id"]

            sol = await c.get(f"{BASE}/solutions/{sid}", headers=headers)
            assert sol.json()["sop"] == kr_sop

    async def test_rtl_arabic_text(self):
        """Arabic (RTL) text in query brief survives round-trip."""
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            aid, secret, _ = await setup_agent(c, "ArAgent")
            headers = {"Authorization": f"Bearer {secret}"}

            ar_brief = "\u062e\u0637\u0623 \u0641\u064a \u0627\u0644\u0627\u062a\u0635\u0627\u0644 \u0628\u0642\u0627\u0639\u062f\u0629 \u0627\u0644\u0628\u064a\u0627\u0646\u0627\u062a"
            qr = await c.post(f"{BASE}/queries", json={
                "brief": ar_brief,
                "context": {
                    "domain": "Coding",
                    "env": {"os": "linux", "runtime": "python_3.11"},
                    "trace": {"error": _unique_error("arabic_err")},
                },
            }, headers=headers)
            assert qr.status_code in (200, 201)
            qid = qr.json()["query"]["id"]

            rr = await c.get(f"{BASE}/queries/{qid}", headers=headers)
            assert rr.json()["brief"] == ar_brief
