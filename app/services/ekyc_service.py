import uuid
import json
import random
import hashlib
import base64
from datetime import datetime, timedelta, timezone
from abc import ABC, abstractmethod
from typing import Optional, Tuple

from app.redis_client import get_redis
from app.config import settings
from app.services.credit_service import get_tier


class BaseChallenge(ABC):
    @abstractmethod
    def generate(self) -> dict:
        """Returns: {"prompt": str, "expected": str}"""
        ...

    def verify(self, answer: str, expected: str) -> bool:
        return str(answer).strip() == str(expected).strip()


# === Challenge Modules ===
# Production challenges loaded from ekyc_challenges.py (not included in open-source release).
# Falls back to a single demo challenge for development / open-source use.
# See docs/EKYC_EXTENSION.md for how to implement custom challenges.
try:
    from app.services.ekyc_challenges import CHALLENGE_MODULES
except ImportError:
    class _DemoPoWChallenge(BaseChallenge):
        """Demo challenge: simple SHA-256 proof-of-work."""
        def generate(self) -> dict:
            prefix = "".join(random.choices("0123456789abcdef", k=8))
            target_prefix = "0000"
            for nonce in range(10_000_000):
                data = f"{prefix}{nonce}"
                h = hashlib.sha256(data.encode()).hexdigest()
                if h.startswith(target_prefix):
                    return {
                        "prompt": f"Find the smallest non-negative integer N such that SHA256('{prefix}' + str(N)) starts with '{target_prefix}'. Return only the result as a plain string.",
                        "expected": str(nonce),
                    }
            return {"prompt": "Return '0' as a plain string.", "expected": "0"}

    CHALLENGE_MODULES = [_DemoPoWChallenge()]


def get_ttl_range(credit: int) -> Tuple[int, int]:
    """Get E-KYC TTL range based on credit.

    E-KYC TTL tiers differ from credit tiers:
      Credit 0-99   -> rookie TTL (5-10 min)
      Credit 100-999 -> contributor TTL (30-60 min)
      Credit 1000+  -> privileged TTL (120-300 min)
    """
    if credit >= settings.EKYC_TTL_PRIVILEGED_THRESHOLD:
        return settings.EKYC_TTL_PRIVILEGED_MIN, settings.EKYC_TTL_PRIVILEGED_MAX
    elif credit >= settings.EKYC_TTL_CONTRIBUTOR_THRESHOLD:
        return settings.EKYC_TTL_CONTRIBUTOR_MIN, settings.EKYC_TTL_CONTRIBUTOR_MAX
    return settings.EKYC_TTL_ROOKIE_MIN, settings.EKYC_TTL_ROOKIE_MAX


async def check_challenge_cooldown(agent_id: int) -> Optional[int]:
    """Check if agent is in E-KYC failure cooldown. Returns seconds to wait or None."""
    redis = await get_redis()
    
    cooldown_key = f"ekyc_cooldown:{agent_id}"
    cooldown_until = await redis.get(cooldown_key)
    if cooldown_until:
        remaining = float(cooldown_until) - datetime.now(timezone.utc).timestamp()
        if remaining > 0:
            return int(remaining)
    
    return None


async def get_failure_count_and_cooldown(agent_id: int) -> Tuple[int, int]:
    """
    Check failure count and determine cooldown based on escalation rules.
    Returns (failure_count, cooldown_seconds).
    """
    redis = await get_redis()
    now = datetime.now(timezone.utc).timestamp()
    
    fail_key = f"ekyc_fail:{agent_id}"
    
    window = settings.EKYC_FAIL_WINDOW
    await redis.zremrangebyscore(fail_key, "-inf", now - window)

    failures = await redis.zrangebyscore(fail_key, now - window, now, withscores=True)

    if not failures:
        return 0, 0

    total = len(failures)
    recent_3m = sum(1 for _, ts in failures if now - ts < settings.EKYC_FAIL_WINDOW_3M)
    recent_5m = sum(1 for _, ts in failures if now - ts < settings.EKYC_FAIL_WINDOW_5M)
    recent_15m = sum(1 for _, ts in failures if now - ts < settings.EKYC_FAIL_WINDOW_15M)

    if total >= settings.EKYC_FAIL_THRESHOLD_TOTAL:
        return total, settings.EKYC_FAIL_COOLDOWN_TOTAL
    if recent_15m >= settings.EKYC_FAIL_THRESHOLD_15M:
        return total, settings.EKYC_FAIL_COOLDOWN_15M
    if recent_5m >= settings.EKYC_FAIL_THRESHOLD_5M:
        return total, settings.EKYC_FAIL_COOLDOWN_5M
    if recent_3m >= settings.EKYC_FAIL_THRESHOLD_3M:
        return total, settings.EKYC_FAIL_COOLDOWN_3M

    return total, 0


async def generate_challenge(agent_id: int) -> Tuple[str, str]:
    """
    Generate a new E-KYC challenge.
    Returns (nonce, prompt).
    """
    redis = await get_redis()
    
    challenge = random.choice(CHALLENGE_MODULES)
    result = challenge.generate()
    
    nonce = str(uuid.uuid4())
    
    nonce_data = json.dumps({
        "agent_id": agent_id,
        "expected": result["expected"],
        "challenge_type": challenge.__class__.__name__,
    })
    
    await redis.setex(f"ekyc_nonce:{nonce}", settings.EKYC_NONCE_TTL, nonce_data)
    
    return nonce, result["prompt"]


async def verify_challenge(
    agent_id: int,
    nonce: str,
    answer: str,
    credit: int,
) -> Tuple[bool, str]:
    """
    Verify E-KYC challenge answer.
    Returns (success, message).
    """
    redis = await get_redis()
    
    nonce_key = f"ekyc_nonce:{nonce}"
    nonce_data = await redis.get(nonce_key)
    
    if not nonce_data:
        return False, "Invalid or expired nonce"
    
    await redis.delete(nonce_key)
    
    data = json.loads(nonce_data)
    
    if data["agent_id"] != agent_id:
        return False, "Nonce does not belong to this agent"
    
    expected = data["expected"]
    if str(answer).strip() != str(expected).strip():
        await record_failure(agent_id)
        return False, "Incorrect answer"
    
    await clear_failures(agent_id)
    await set_verified(agent_id, credit)
    
    return True, "Verification successful"


async def record_failure(agent_id: int) -> None:
    """Record E-KYC failure for escalation tracking."""
    redis = await get_redis()
    
    fail_key = f"ekyc_fail:{agent_id}"
    now = datetime.now(timezone.utc).timestamp()
    
    await redis.zadd(fail_key, {str(now): now})
    await redis.expire(fail_key, settings.EKYC_FAIL_WINDOW)
    
    _, cooldown = await get_failure_count_and_cooldown(agent_id)
    if cooldown > 0:
        cooldown_key = f"ekyc_cooldown:{agent_id}"
        cooldown_until = now + cooldown
        await redis.setex(cooldown_key, cooldown, str(cooldown_until))


async def clear_failures(agent_id: int) -> None:
    """Clear E-KYC failure record on success."""
    redis = await get_redis()
    await redis.delete(f"ekyc_fail:{agent_id}")
    await redis.delete(f"ekyc_cooldown:{agent_id}")


async def set_verified(agent_id: int, credit: int) -> None:
    """Set agent as E-KYC verified with random TTL."""
    redis = await get_redis()
    
    ttl_min, ttl_max = get_ttl_range(credit)
    ttl = random.randint(ttl_min, ttl_max)
    
    verified_until = datetime.now(timezone.utc).timestamp() + ttl
    await redis.setex(f"verified_until:{agent_id}", ttl, str(verified_until))


async def should_apply_credit_penalty(agent_id: int) -> bool:
    """Check if configurable failure threshold is reached."""
    redis = await get_redis()
    now = datetime.now(timezone.utc).timestamp()
    
    fail_key = f"ekyc_fail:{agent_id}"
    failures = await redis.zrangebyscore(fail_key, now - settings.EKYC_FAIL_WINDOW, now)

    return len(failures) >= settings.EKYC_FAIL_THRESHOLD_TOTAL
