"""Unit tests for Stage 4 solution reranking formula."""
import math
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock

import pytest
from app.services.query_service import _compute_solution_score, _extract_language


class FakeMetrics:
    """Minimal stand-in for SolutionMetrics."""
    def __init__(self, up=0, down=0, envs=0, verified_at=None):
        self.up = up
        self.down = down
        self.envs = envs
        self.verified_at = verified_at


def _make_solution(status="Candidate", flagged=False, created_at=None):
    s = MagicMock()
    s.status = status
    s.flagged = flagged
    s.created_at = created_at or datetime.now(timezone.utc)
    return s


class TestZeroPropagationFix:
    """Verify that log(2+x) prevents zero-propagation."""

    def test_zero_votes_nonzero_score(self):
        """A solution with 0 votes and 0 envs should still have a positive score."""
        sol = _make_solution()
        metrics = FakeMetrics(up=0, down=0, envs=0)
        score = _compute_solution_score(sol, metrics, None, None)
        assert score > 0, "Score must be positive even with zero votes/envs"

    def test_zero_envs_nonzero_score(self):
        """Zero envs should not zero out the score."""
        sol = _make_solution()
        metrics = FakeMetrics(up=5, down=0, envs=0)
        score = _compute_solution_score(sol, metrics, None, None)
        assert score > 0

    def test_log2_baseline(self):
        """log(2+0) should give baseline of ~0.693."""
        val = math.log(2 + 0)
        assert abs(val - 0.693) < 0.01

    def test_more_votes_higher_score(self):
        """More votes should increase score monotonically."""
        sol = _make_solution()
        s1 = _compute_solution_score(sol, FakeMetrics(up=0, envs=1), None, None)
        s5 = _compute_solution_score(sol, FakeMetrics(up=5, envs=1), None, None)
        s20 = _compute_solution_score(sol, FakeMetrics(up=20, envs=1), None, None)
        assert s1 < s5 < s20


class TestStatusWeights:
    """Promoted should rank higher than Candidate, which ranks higher than Contested."""

    def test_promoted_above_candidate(self):
        metrics = FakeMetrics(up=5, down=0, envs=3)
        sp = _compute_solution_score(_make_solution("Promoted"), metrics, None, None)
        sc = _compute_solution_score(_make_solution("Candidate"), metrics, None, None)
        assert sp > sc

    def test_candidate_above_contested(self):
        metrics = FakeMetrics(up=5, down=0, envs=3)
        sc = _compute_solution_score(_make_solution("Candidate"), metrics, None, None)
        sx = _compute_solution_score(_make_solution("Contested"), metrics, None, None)
        assert sc > sx


class TestFlaggedWeight:
    """Flagged solutions should be ranked lower."""

    def test_flagged_lower_than_unflagged(self):
        metrics = FakeMetrics(up=5, down=0, envs=3)
        s_clean = _compute_solution_score(_make_solution(flagged=False), metrics, None, None)
        s_flag = _compute_solution_score(_make_solution(flagged=True), metrics, None, None)
        assert s_flag < s_clean

    def test_flagged_weight_ratio(self):
        """Flagged score should be exactly RECALL_FLAGGED_WEIGHT × clean score."""
        from app.config import settings
        metrics = FakeMetrics(up=5, down=0, envs=3)
        s_clean = _compute_solution_score(_make_solution(flagged=False), metrics, None, None)
        s_flag = _compute_solution_score(_make_solution(flagged=True), metrics, None, None)
        expected = s_clean * settings.RECALL_FLAGGED_WEIGHT
        assert abs(s_flag - expected) < 1e-9


class TestRuntimeBoost:
    """Runtime matching should affect score."""

    def test_exact_match_boost(self):
        metrics = FakeMetrics(up=5, envs=3)
        s_exact = _compute_solution_score(
            _make_solution(), metrics, "python_3.11", "python_3.11"
        )
        s_same_lang = _compute_solution_score(
            _make_solution(), metrics, "python_3.10", "python_3.11"
        )
        assert s_exact > s_same_lang

    def test_same_lang_above_diff_lang(self):
        metrics = FakeMetrics(up=5, envs=3)
        s_same = _compute_solution_score(
            _make_solution(), metrics, "python_3.10", "python_3.11"
        )
        s_diff = _compute_solution_score(
            _make_solution(), metrics, "node_18", "python_3.11"
        )
        assert s_same > s_diff


class TestDecay:
    """Older solutions should decay in score."""

    def test_recent_higher_than_old(self):
        metrics = FakeMetrics(up=5, envs=3)
        recent = _make_solution(created_at=datetime.now(timezone.utc))
        old = _make_solution(created_at=datetime.now(timezone.utc) - timedelta(days=60))
        s_recent = _compute_solution_score(recent, metrics, None, None)
        s_old = _compute_solution_score(old, metrics, None, None)
        assert s_recent > s_old


class TestExtractLanguage:
    """Tests for _extract_language helper."""

    def test_python(self):
        assert _extract_language("python_3.11") == "python"

    def test_node(self):
        assert _extract_language("node_18") == "node"

    def test_none(self):
        assert _extract_language(None) is None

    def test_no_version(self):
        assert _extract_language("python") == "python"
