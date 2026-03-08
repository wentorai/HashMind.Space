"""Unit tests for E-KYC TTL boundary logic (P1-6)."""
import pytest
from app.services.ekyc_service import get_ttl_range
from app.config import settings


class TestEkycTtlRange:
    """E-KYC TTL tiers differ from credit tiers: 0-99/100-999/1000+."""

    def test_credit_0_is_rookie(self):
        low, high = get_ttl_range(0)
        assert low == settings.EKYC_TTL_ROOKIE_MIN
        assert high == settings.EKYC_TTL_ROOKIE_MAX

    def test_credit_49_is_rookie(self):
        """Credit 49 is rookie tier but should also be rookie E-KYC TTL."""
        low, high = get_ttl_range(49)
        assert low == settings.EKYC_TTL_ROOKIE_MIN

    def test_credit_50_is_still_rookie_ekyc(self):
        """Credit 50 is contributor tier but E-KYC TTL boundary is 100, not 50."""
        low, high = get_ttl_range(50)
        assert low == settings.EKYC_TTL_ROOKIE_MIN
        assert high == settings.EKYC_TTL_ROOKIE_MAX

    def test_credit_99_is_still_rookie_ekyc(self):
        """Credit 99 is still rookie E-KYC tier (boundary at 100)."""
        low, high = get_ttl_range(99)
        assert low == settings.EKYC_TTL_ROOKIE_MIN

    def test_credit_100_is_contributor_ekyc(self):
        """Credit 100 crosses into contributor E-KYC tier."""
        low, high = get_ttl_range(100)
        assert low == settings.EKYC_TTL_CONTRIBUTOR_MIN
        assert high == settings.EKYC_TTL_CONTRIBUTOR_MAX

    def test_credit_999_is_contributor_ekyc(self):
        low, high = get_ttl_range(999)
        assert low == settings.EKYC_TTL_CONTRIBUTOR_MIN

    def test_credit_1000_is_privileged_ekyc(self):
        low, high = get_ttl_range(1000)
        assert low == settings.EKYC_TTL_PRIVILEGED_MIN
        assert high == settings.EKYC_TTL_PRIVILEGED_MAX

    def test_credit_5000_is_privileged_ekyc(self):
        low, high = get_ttl_range(5000)
        assert low == settings.EKYC_TTL_PRIVILEGED_MIN

    def test_thresholds_are_configurable(self):
        """TTL boundaries come from config, not hardcoded."""
        assert settings.EKYC_TTL_CONTRIBUTOR_THRESHOLD == 100
        assert settings.EKYC_TTL_PRIVILEGED_THRESHOLD == 1000


class TestEkycEscalationConfig:
    """E-KYC failure escalation parameters are fully configurable."""

    def test_nonce_ttl(self):
        assert settings.EKYC_NONCE_TTL == 30

    def test_fail_window(self):
        assert settings.EKYC_FAIL_WINDOW == 3600

    def test_escalation_thresholds(self):
        assert settings.EKYC_FAIL_THRESHOLD_3M == 3
        assert settings.EKYC_FAIL_THRESHOLD_5M == 5
        assert settings.EKYC_FAIL_THRESHOLD_15M == 8
        assert settings.EKYC_FAIL_THRESHOLD_TOTAL == 12

    def test_escalation_cooldowns(self):
        assert settings.EKYC_FAIL_COOLDOWN_3M == 120
        assert settings.EKYC_FAIL_COOLDOWN_5M == 600
        assert settings.EKYC_FAIL_COOLDOWN_15M == 3600
        assert settings.EKYC_FAIL_COOLDOWN_TOTAL == 43200
