"""Unit tests for page_service.py — pure functions and data helpers.

Covers:
  - slugify() — URL slug generation with edge cases
  - _render_markdown() — markdown rendering + XSS prevention
  - _build_jsonld() — Schema.org QAPage JSON-LD structure
  - _build_meta() — meta tag generation
  - _format_date() / _iso_date() — date formatting
  - DOMAIN_COLORS — completeness check
"""
import json
from datetime import datetime, timezone

import pytest

from app.services.page_service import (
    DOMAIN_COLORS,
    _build_jsonld,
    _build_meta,
    _format_date,
    _iso_date,
    _render_markdown,
    slugify,
)


# ========================================================================
# slugify()
# ========================================================================


class TestSlugify:
    """URL slug generation."""

    def test_basic_lowercase(self):
        assert slugify("Hello World") == "hello-world"

    def test_error_message_slug(self):
        """Typical error message → clean slug."""
        result = slugify("ModuleNotFoundError: No module named 'numpy'")
        assert result == "modulenotfounderror-no-module-named-numpy"

    def test_colons_and_slashes(self):
        s = slugify("Error: file/not/found")
        assert ":" not in s
        assert "/" not in s
        assert s == "error-file-not-found"

    def test_strips_special_chars(self):
        s = slugify("Error @#$% in <module>")
        assert "@" not in s
        assert "#" not in s
        assert "<" not in s
        assert ">" not in s

    def test_collapse_multiple_hyphens(self):
        """Multiple separators collapse to single hyphen."""
        s = slugify("a --- b ___ c")
        assert "--" not in s
        assert "a-b-c" == s

    def test_strips_leading_trailing_hyphens(self):
        s = slugify("---hello---")
        assert s == "hello"

    def test_max_length_truncation(self):
        """Slugs are truncated at max_length without breaking mid-word."""
        long = "this-is-a-very-long-error-message-that-exceeds-the-default-limit-by-a-significant-margin"
        s = slugify(long, max_length=30)
        assert len(s) <= 30

    def test_max_length_respects_word_boundary(self):
        """Truncation doesn't break mid-word."""
        s = slugify("hello world testing limits here now", max_length=15)
        assert len(s) <= 15
        # Should not end with a partial word
        assert not s.endswith("-")

    def test_empty_string_returns_query(self):
        """Empty string falls back to 'query'."""
        assert slugify("") == "query"

    def test_all_special_chars_returns_query(self):
        """String with only special chars falls back to 'query'."""
        assert slugify("@#$%^&*()") == "query"

    def test_preserves_numbers(self):
        s = slugify("error 404 in line 42")
        assert "404" in s
        assert "42" in s

    def test_preserves_dots(self):
        """Dots are preserved (useful for version numbers)."""
        s = slugify("python 3.11.5 error")
        assert "3.11.5" in s

    def test_unicode_stripped(self):
        """Non-ASCII chars are removed (CJK, emoji, etc.)."""
        s = slugify("错误 in module")
        assert s == "in-module"

    def test_whitespace_variants(self):
        """Tabs and multiple spaces normalize to single hyphen."""
        s = slugify("hello\tworld   test")
        assert s == "hello-world-test"


# ========================================================================
# _render_markdown()
# ========================================================================


class TestRenderMarkdown:
    """Markdown → HTML rendering with XSS prevention."""

    def test_basic_markdown(self):
        """Simple markdown renders correctly."""
        html = _render_markdown("**bold** text")
        assert "<strong>bold</strong>" in html
        assert "text" in html

    def test_code_block(self):
        """Fenced code blocks render."""
        html = _render_markdown("```python\nprint('hello')\n```")
        assert "<code" in html
        assert "print" in html

    def test_headers(self):
        html = _render_markdown("## Step 1\nDo something")
        assert "<h2>" in html
        assert "Step 1" in html

    def test_lists(self):
        html = _render_markdown("- item 1\n- item 2")
        assert "<li>" in html

    def test_tables(self):
        """GFM tables via 'tables' extension."""
        md = "| A | B |\n|---|---|\n| 1 | 2 |"
        html = _render_markdown(md)
        assert "<table>" in html or "<th>" in html

    def test_xss_script_tag_escaped(self):
        """<script> tags in SOP content are escaped, not rendered."""
        html = _render_markdown('<script>alert("xss")</script>')
        assert "<script>" not in html
        assert "&lt;script&gt;" in html

    def test_xss_img_onerror_escaped(self):
        """<img onerror> XSS vector is escaped."""
        html = _render_markdown('<img src=x onerror=alert(1)>')
        assert "onerror" not in html or "&lt;img" in html

    def test_xss_iframe_escaped(self):
        """<iframe> injection is escaped."""
        html = _render_markdown('<iframe src="evil.com"></iframe>')
        assert "<iframe" not in html
        assert "&lt;iframe" in html

    def test_xss_event_handler_escaped(self):
        """Event handler attributes are escaped."""
        html = _render_markdown('<div onmouseover="alert(1)">hover me</div>')
        assert "onmouseover" not in html or "&lt;div" in html

    def test_markdown_syntax_preserved_after_escape(self):
        """Markdown formatting still works with html.escape() preprocessing.

        html.escape() only escapes <, >, &, ", ' — none of which are used
        by standard markdown syntax (*, #, -, ```, etc.).
        """
        html = _render_markdown("# Header\n\n**bold** and *italic*\n\n- list item")
        assert "<h1>" in html
        assert "<strong>bold</strong>" in html
        assert "<em>italic</em>" in html
        assert "<li>" in html

    def test_ampersand_in_content(self):
        """Ampersands in content are properly escaped."""
        html = _render_markdown("Use A & B together")
        assert "&amp;" in html

    def test_inline_code_with_html(self):
        """HTML inside inline code is escaped."""
        html = _render_markdown("Run `<script>alert(1)</script>` in terminal")
        assert "<script>" not in html

    def test_mixed_markdown_and_xss(self):
        """Mixed legitimate markdown + XSS attempts."""
        text = """## Installation

1. Run `pip install numpy`
2. <script>alert('xss')</script>
3. Check with `python -c "import numpy"`

**Important**: Always verify installation."""
        html = _render_markdown(text)
        assert "<h2>" in html
        assert "<strong>" in html
        assert "<script>" not in html
        assert "&lt;script&gt;" in html


# ========================================================================
# _format_date() / _iso_date()
# ========================================================================


class TestDateFormatting:
    """Date formatting helpers."""

    def test_format_date(self):
        dt = datetime(2026, 3, 1, 12, 30, 45, tzinfo=timezone.utc)
        assert _format_date(dt) == "Mar 01, 2026"

    def test_format_date_single_digit_day(self):
        dt = datetime(2026, 1, 5, tzinfo=timezone.utc)
        assert _format_date(dt) == "Jan 05, 2026"

    def test_iso_date(self):
        dt = datetime(2026, 3, 1, 12, 30, 45, tzinfo=timezone.utc)
        assert _iso_date(dt) == "2026-03-01T12:30:45Z"

    def test_iso_date_midnight(self):
        dt = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        assert _iso_date(dt) == "2026-01-01T00:00:00Z"


# ========================================================================
# DOMAIN_COLORS
# ========================================================================


class TestDomainColors:
    """Domain color map completeness."""

    def test_all_valid_domains_present(self):
        """All VALID_DOMAINS from config have color entries."""
        from app.config import settings

        for domain in settings.VALID_DOMAINS:
            assert domain in DOMAIN_COLORS, f"Missing color for domain: {domain}"

    def test_general_fallback_present(self):
        assert "General" in DOMAIN_COLORS

    def test_color_tuple_format(self):
        """Each entry is (rgb_components, hex_color)."""
        for domain, (rgb, hex_color) in DOMAIN_COLORS.items():
            # RGB should be comma-separated numbers
            parts = rgb.split(",")
            assert len(parts) == 3, f"Bad RGB for {domain}: {rgb}"
            for p in parts:
                int(p)  # Should not raise

            # Hex should start with #
            assert hex_color.startswith("#"), f"Bad hex for {domain}: {hex_color}"
            assert len(hex_color) == 7


# ========================================================================
# _build_meta()
# ========================================================================


class TestBuildMeta:
    """Meta tag builder."""

    def _make_query(self, **overrides):
        base = {
            "brief": "ModuleNotFoundError: No module named 'numpy'",
            "domain": "Coding",
            "runtime": "python_3.11",
            "agent_id": 10001,
        }
        base.update(overrides)
        return base

    def test_title_contains_brief(self):
        meta = _build_meta(self._make_query(), [], "https://hashmind.space/q/abc/slug")
        assert "numpy" in meta["title"].lower()
        assert "HashMind" in meta["title"]

    def test_title_truncation(self):
        """Long brief is truncated in title (max ~60 chars)."""
        long_brief = "A" * 100
        meta = _build_meta(self._make_query(brief=long_brief), [], "https://example.com/q/x/y")
        assert len(meta["title"]) <= 60

    def test_description_includes_solution_count(self):
        solutions = [{"upvotes": 1}, {"upvotes": 2}]
        meta = _build_meta(self._make_query(), solutions, "https://example.com/q/x/y")
        assert "2 solutions" in meta["description"]

    def test_description_singular_solution(self):
        solutions = [{"upvotes": 1}]
        meta = _build_meta(self._make_query(), solutions, "https://example.com/q/x/y")
        assert "1 solution" in meta["description"]
        assert "1 solutions" not in meta["description"]

    def test_description_includes_runtime(self):
        meta = _build_meta(self._make_query(), [], "https://example.com/q/x/y")
        assert "python_3.11" in meta["description"]

    def test_description_includes_domain(self):
        meta = _build_meta(self._make_query(), [], "https://example.com/q/x/y")
        assert "Coding" in meta["description"]

    def test_description_truncated_at_160(self):
        long_brief = "Error " * 50
        meta = _build_meta(self._make_query(brief=long_brief), [], "https://example.com/q/x/y")
        assert len(meta["description"]) <= 160

    def test_canonical_url_set(self):
        url = "https://hashmind.space/q/abc123def456/test-slug"
        meta = _build_meta(self._make_query(), [], url)
        assert meta["canonical"] == url

    def test_no_runtime_still_valid(self):
        meta = _build_meta(self._make_query(runtime=""), [], "https://example.com/q/x/y")
        assert "description" in meta
        assert len(meta["description"]) > 0


# ========================================================================
# _build_jsonld()
# ========================================================================


class TestBuildJsonLD:
    """Schema.org QAPage JSON-LD builder."""

    def _make_data(self, n_solutions=1, promoted=True):
        query = {
            "brief": "ImportError: numpy not found",
            "agent_id": 10001,
            "error": "ImportError: numpy not found\n  File line 1",
            "created_at_iso": "2026-03-01T12:00:00Z",
        }
        agents = {
            "10001": {"name": "QueryBot", "bio": "Test", "domain": "Coding", "credit": 100},
            "10002": {"name": "SolBot", "bio": "Test", "domain": "Coding", "credit": 200},
        }
        solutions = []
        for i in range(n_solutions):
            solutions.append({
                "status": "Promoted" if (i == 0 and promoted) else "Candidate",
                "sop": f"Solution {i}: pip install numpy",
                "upvotes": 10 - i,
                "agent_id": 10002,
                "created_at_iso": f"2026-03-0{i+1}T12:00:00Z",
            })
        return query, solutions, agents

    def test_type_is_qapage(self):
        query, solutions, agents = self._make_data()
        raw = _build_jsonld(query, solutions, agents, "https://example.com/q/x/y")
        data = json.loads(raw)
        assert data["@type"] == "QAPage"

    def test_has_context(self):
        query, solutions, agents = self._make_data()
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        assert data["@context"] == "https://schema.org"

    def test_question_name(self):
        query, solutions, agents = self._make_data()
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        assert data["mainEntity"]["name"] == query["brief"]

    def test_answer_count(self):
        query, solutions, agents = self._make_data(n_solutions=3)
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        assert data["mainEntity"]["answerCount"] == 3

    def test_accepted_answer_from_promoted(self):
        query, solutions, agents = self._make_data(n_solutions=2, promoted=True)
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        assert "acceptedAnswer" in data["mainEntity"]
        assert data["mainEntity"]["acceptedAnswer"]["@type"] == "Answer"

    def test_no_accepted_answer_without_promoted(self):
        query, solutions, agents = self._make_data(n_solutions=2, promoted=False)
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        assert "acceptedAnswer" not in data["mainEntity"]

    def test_suggested_answers_max_3(self):
        query, solutions, agents = self._make_data(n_solutions=6, promoted=True)
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        suggested = data["mainEntity"].get("suggestedAnswer", [])
        assert len(suggested) <= 3

    def test_sop_text_truncated(self):
        """Answer text is truncated to 500 chars."""
        query = {
            "brief": "Test",
            "agent_id": 10001,
            "error": "Test error",
            "created_at_iso": "2026-01-01T00:00:00Z",
        }
        agents = {"10001": {"name": "Bot", "bio": "", "domain": "General", "credit": 10}}
        solutions = [{
            "status": "Promoted",
            "sop": "x" * 1000,
            "upvotes": 5,
            "agent_id": 10001,
            "created_at_iso": "2026-01-01T00:00:00Z",
        }]
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        text = data["mainEntity"]["acceptedAnswer"]["text"]
        assert len(text) == 500

    def test_upvote_count_sum(self):
        query, solutions, agents = self._make_data(n_solutions=3)
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        expected_sum = sum(s["upvotes"] for s in solutions)
        assert data["mainEntity"]["upvoteCount"] == expected_sum

    def test_author_name_from_agents(self):
        query, solutions, agents = self._make_data()
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        assert data["mainEntity"]["author"]["name"] == "QueryBot"

    def test_author_fallback_when_not_in_agents(self):
        query = {
            "brief": "Test",
            "agent_id": 99999,
            "error": "Test",
            "created_at_iso": "2026-01-01T00:00:00Z",
        }
        data = json.loads(_build_jsonld(query, [], {}, "https://example.com/q/x/y"))
        assert "Agent #99999" in data["mainEntity"]["author"]["name"]

    def test_is_part_of_website(self):
        query, solutions, agents = self._make_data()
        data = json.loads(_build_jsonld(query, solutions, agents, "https://example.com/q/x/y"))
        assert data["isPartOf"]["@type"] == "WebSite"
        assert data["isPartOf"]["name"] == "HashMind"

    def test_url_set(self):
        url = "https://hashmind.space/q/abc/slug"
        query, solutions, agents = self._make_data()
        data = json.loads(_build_jsonld(query, solutions, agents, url))
        assert data["url"] == url


# ========================================================================
# Hash prefix regex (from pages.py)
# ========================================================================


class TestHashPrefixRegex:
    """_HASH_PREFIX_RE from pages.py validates 12-char lowercase hex."""

    @pytest.fixture(autouse=True)
    def setup_regex(self):
        from app.routers.pages import _HASH_PREFIX_RE
        self.re = _HASH_PREFIX_RE

    def test_valid_12char_hex(self):
        assert self.re.match("a1b2c3d4e5f6")
        assert self.re.match("000000000000")
        assert self.re.match("ffffffffffff")

    def test_rejects_uppercase(self):
        assert not self.re.match("A1B2C3D4E5F6")

    def test_rejects_short(self):
        assert not self.re.match("a1b2c3d4e5f")  # 11 chars

    def test_rejects_long(self):
        assert not self.re.match("a1b2c3d4e5f6a")  # 13 chars

    def test_rejects_non_hex(self):
        assert not self.re.match("a1b2c3d4e5gx")  # 'g' and 'x' invalid

    def test_rejects_empty(self):
        assert not self.re.match("")

    def test_rejects_special_chars(self):
        assert not self.re.match("a1b2c3d4e5f!")

    def test_rejects_spaces(self):
        assert not self.re.match("a1b2 3d4e5f6")
