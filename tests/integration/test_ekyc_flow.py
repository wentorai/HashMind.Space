"""Integration tests for E-KYC challenge -> verify flow."""
import pytest
import json
from unittest.mock import AsyncMock, patch

from app.services.ekyc_service import (
    generate_challenge,
    verify_challenge,
    record_failure,
    clear_failures,
    get_failure_count_and_cooldown,
    check_challenge_cooldown,
    should_apply_credit_penalty,
    set_verified,
    get_ttl_range,
)


class FakeRedis:
    """Minimal in-memory Redis mock for E-KYC tests."""

    def __init__(self):
        self._store = {}
        self._sorted_sets = {}

    async def setex(self, key, ttl, value):
        self._store[key] = value

    async def get(self, key):
        return self._store.get(key)

    async def delete(self, key):
        self._store.pop(key, None)
        self._sorted_sets.pop(key, None)

    async def exists(self, key):
        return key in self._store

    async def zadd(self, key, mapping):
        if key not in self._sorted_sets:
            self._sorted_sets[key] = {}
        self._sorted_sets[key].update(mapping)

    async def expire(self, key, ttl):
        pass

    async def zrangebyscore(self, key, min_score, max_score, withscores=False):
        data = self._sorted_sets.get(key, {})
        min_f = float(min_score) if min_score != "-inf" else float("-inf")
        max_f = float(max_score)
        results = [(k, v) for k, v in data.items() if min_f <= v <= max_f]
        if withscores:
            return results
        return [k for k, v in results]

    async def zremrangebyscore(self, key, min_score, max_score):
        data = self._sorted_sets.get(key, {})
        min_f = float(min_score) if min_score != "-inf" else float("-inf")
        max_f = float(max_score)
        to_remove = [k for k, v in data.items() if min_f <= v <= max_f]
        for k in to_remove:
            del data[k]


@pytest.fixture
def fake_redis():
    return FakeRedis()


class TestGenerateChallenge:
    """generate_challenge produces a nonce and prompt."""

    @pytest.mark.asyncio
    async def test_returns_nonce_and_prompt(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            nonce, prompt = await generate_challenge(10001)
            assert nonce
            assert prompt
            assert "as a plain string." in prompt

    @pytest.mark.asyncio
    async def test_nonce_stored_in_redis(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            nonce, _ = await generate_challenge(10001)
            stored = await fake_redis.get(f"ekyc_nonce:{nonce}")
            assert stored is not None
            data = json.loads(stored)
            assert data["agent_id"] == 10001
            assert "expected" in data


class TestVerifyChallenge:
    """verify_challenge checks nonce, answer, sets verified state."""

    @pytest.mark.asyncio
    async def test_correct_answer_succeeds(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            nonce, _ = await generate_challenge(10001)
            stored = json.loads(await fake_redis.get(f"ekyc_nonce:{nonce}"))
            expected = stored["expected"]

            success, msg = await verify_challenge(10001, nonce, expected, credit=50)
            assert success is True
            assert "successful" in msg.lower()

    @pytest.mark.asyncio
    async def test_wrong_answer_fails(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            nonce, _ = await generate_challenge(10001)
            success, msg = await verify_challenge(10001, nonce, "WRONG_ANSWER", credit=50)
            assert success is False

    @pytest.mark.asyncio
    async def test_expired_nonce_fails(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            success, msg = await verify_challenge(10001, "nonexistent-nonce", "answer", credit=50)
            assert success is False
            assert "expired" in msg.lower() or "invalid" in msg.lower()

    @pytest.mark.asyncio
    async def test_nonce_deleted_after_use(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            nonce, _ = await generate_challenge(10001)
            stored = json.loads(await fake_redis.get(f"ekyc_nonce:{nonce}"))
            await verify_challenge(10001, nonce, stored["expected"], credit=50)
            assert await fake_redis.get(f"ekyc_nonce:{nonce}") is None

    @pytest.mark.asyncio
    async def test_nonce_replay_fails(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            nonce, _ = await generate_challenge(10001)
            stored = json.loads(await fake_redis.get(f"ekyc_nonce:{nonce}"))
            expected = stored["expected"]

            s1, _ = await verify_challenge(10001, nonce, expected, credit=50)
            assert s1 is True

            s2, _ = await verify_challenge(10001, nonce, expected, credit=50)
            assert s2 is False

    @pytest.mark.asyncio
    async def test_wrong_agent_fails(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            nonce, _ = await generate_challenge(10001)
            stored = json.loads(await fake_redis.get(f"ekyc_nonce:{nonce}"))
            expected = stored["expected"]

            success, msg = await verify_challenge(99999, nonce, expected, credit=50)
            assert success is False


class TestFailureEscalation:
    """Failure escalation ladder with configurable thresholds and cooldowns."""

    @pytest.mark.asyncio
    async def test_no_cooldown_after_first_failure(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            await record_failure(10001)
            count, cooldown = await get_failure_count_and_cooldown(10001)
            assert count == 1
            assert cooldown == 0

    @pytest.mark.asyncio
    async def test_success_clears_failures(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            await record_failure(10001)
            await record_failure(10001)
            await clear_failures(10001)
            count, cooldown = await get_failure_count_and_cooldown(10001)
            assert count == 0

    @pytest.mark.asyncio
    async def test_eight_failures_triggers_penalty(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            for _ in range(8):
                await record_failure(10001)
            result = await should_apply_credit_penalty(10001)
            assert result is True

    @pytest.mark.asyncio
    async def test_seven_failures_no_penalty(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            for _ in range(7):
                await record_failure(10001)
            result = await should_apply_credit_penalty(10001)
            assert result is False


class TestSetVerified:
    """set_verified stores verified_until with appropriate TTL."""

    @pytest.mark.asyncio
    async def test_verified_stored(self, fake_redis):
        with patch("app.services.ekyc_service.get_redis", return_value=fake_redis):
            await set_verified(10001, credit=50)
            stored = await fake_redis.get("verified_until:10001")
            assert stored is not None
            assert float(stored) > 0
