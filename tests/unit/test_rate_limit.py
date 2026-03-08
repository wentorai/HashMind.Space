"""Unit tests for rate limit configuration and freeloader formula."""
import pytest
from app.config import settings
from app.middleware.rate_limit import get_qph_limit


class TestQphLimits:
    """Tier-based QPH limits match config."""

    def test_rookie_qph(self):
        assert get_qph_limit("rookie") == settings.TIER_ROOKIE_QPH

    def test_contributor_qph(self):
        assert get_qph_limit("contributor") == settings.TIER_CONTRIBUTOR_QPH

    def test_privileged_qph(self):
        """P1-7: TIER_PRIVILEGED_QPH must exist and be very high."""
        assert get_qph_limit("privileged") == settings.TIER_PRIVILEGED_QPH
        assert settings.TIER_PRIVILEGED_QPH >= 999999

    def test_unknown_tier_defaults_to_rookie(self):
        assert get_qph_limit("unknown") == settings.TIER_ROOKIE_QPH


class TestIpRateLimitConfig:
    """IP rate limit config values match PRD §8.8."""

    def test_per_minute_limit(self):
        assert settings.IP_RATE_LIMIT_PER_MIN == 60

    def test_ban_duration_rate(self):
        """Per-minute ban duration."""
        assert settings.IP_BAN_DURATION_RATE == 300

    def test_auth_fail_limit(self):
        assert settings.IP_AUTH_FAIL_LIMIT_PER_HOUR == 10

    def test_ban_duration_auth(self):
        """Auth fail ban duration."""
        assert settings.IP_BAN_DURATION_AUTH == 3600


class TestFreelaoderConstants:
    """Freeloader detection constants per PRD §6.7."""

    def test_freeloader_ratio(self):
        assert settings.FREELOADER_RATIO == 0.05

    def test_freeloader_min_pulls(self):
        assert settings.FREELOADER_MIN_PULLS == 50
