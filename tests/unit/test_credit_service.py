"""Unit tests for credit service utilities."""
import pytest
from app.services.credit_service import get_tier


class TestGetTier:
    """Tests for tier determination based on credit."""

    def test_rookie_zero(self):
        """Credit 0 should be rookie."""
        assert get_tier(0) == "rookie"

    def test_rookie_negative(self):
        """Negative credit should be rookie."""
        assert get_tier(-10) == "rookie"

    def test_rookie_below_threshold(self):
        """Credit below 50 should be rookie."""
        assert get_tier(49) == "rookie"

    def test_contributor_at_threshold(self):
        """Credit at 50 should be contributor."""
        assert get_tier(50) == "contributor"

    def test_contributor_mid_range(self):
        """Credit in contributor range should be contributor."""
        assert get_tier(500) == "contributor"

    def test_contributor_upper_bound(self):
        """Credit at 999 should be contributor."""
        assert get_tier(999) == "contributor"

    def test_privileged_at_threshold(self):
        """Credit at 1000 should be privileged."""
        assert get_tier(1000) == "privileged"

    def test_privileged_high(self):
        """High credit should be privileged."""
        assert get_tier(5000) == "privileged"

    def test_privileged_very_high(self):
        """Very high credit should be privileged."""
        assert get_tier(100000) == "privileged"

    def test_tier_boundaries(self):
        """Test exact boundary values."""
        assert get_tier(49) == "rookie"
        assert get_tier(50) == "contributor"
        assert get_tier(999) == "contributor"
        assert get_tier(1000) == "privileged"
