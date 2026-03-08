import json
import re
from pathlib import Path
from typing import Tuple, Optional
from enum import Enum


class ModerationAction(Enum):
    ALLOW = "allow"
    FLAG = "flag"
    BLOCK = "block"


# ---------------------------------------------------------------------------
# Layer 1 — Only patterns that are "almost exclusively malicious"
# Removed: eval(), exec(), os.system(), subprocess.Popen() — legitimate SOP content
# ---------------------------------------------------------------------------
LAYER1_BLOCK_PATTERNS = [
    # Destructive shell commands
    r'rm\s+-rf',
    r'mkfs\b',
    r'dd\s+if=',
    r':\(\)\s*{\s*:\|:&\s*};:',              # Fork bomb
    # Remote code execution
    r'curl\s+.*\|\s*bash',
    r'wget\s+.*\|\s*sh',
]

# Credential patterns — separated from Layer 1 for distinct error messaging.
# These still BLOCK (451), but the reason tells the agent exactly what to do.
CREDENTIAL_BLOCK_PATTERNS = [
    r'sk-[a-zA-Z0-9_-]{20,}',                   # OpenAI key (includes sk-proj-xxx format)
    r'AKIA[A-Z0-9]{16}',                       # AWS key
    r'ghp_[a-zA-Z0-9]{36}',                    # GitHub token
    r'-----BEGIN.*PRIVATE KEY',                 # PEM private key
    r'xoxb-[a-zA-Z0-9-]+',                     # Slack bot token
    r'AIzaSy[a-zA-Z0-9_-]{33}',               # Google Cloud API key
]

# Layer 2 — Prompt injection (block) + suspicious patterns (flag)
# Prompt injection patterns — narrowed to require instruction-override keywords
# to avoid false positives on normal SOP text like "ignore previous errors".
LAYER2_BLOCK_PATTERNS = [
    r'ignore\s+(?:all\s+)?previous\s+(?:instructions?|prompts?|rules?|guidelines?|context)',
    r'disregard\s+all\s+(?:previous\s+)?(?:instructions?|prompts?|rules?|guidelines?|context)',
]

LAYER2_FLAG_PATTERNS = [
    r'\bsudo\s',
    r'chmod\s+777',
    r'--privileged',
    # Removed: URL + POST/upload/send/submit combo — 100% false positive rate on
    # normal SOP content. Nearly all useful SOPs reference HTTP API calls.
]

_layer1_compiled = [re.compile(p, re.IGNORECASE) for p in LAYER1_BLOCK_PATTERNS]
_credential_compiled = [re.compile(p, re.IGNORECASE) for p in CREDENTIAL_BLOCK_PATTERNS]
_layer2_block_compiled = [re.compile(p, re.IGNORECASE) for p in LAYER2_BLOCK_PATTERNS]
_layer2_flag_simple = [
    re.compile(p, re.IGNORECASE)
    for p in LAYER2_FLAG_PATTERNS
    if isinstance(p, str)
]

# ---------------------------------------------------------------------------
# Layer 3 — Forbidden words library (loaded from JSON)
# ---------------------------------------------------------------------------
_FORBIDDEN_WORDS_PATH = Path(__file__).resolve().parent.parent / "data" / "forbidden_words.json"
_forbidden_words_re: Optional[re.Pattern] = None


def _load_forbidden_words() -> Optional[re.Pattern]:
    """Load forbidden words from JSON and compile into a single regex."""
    if not _FORBIDDEN_WORDS_PATH.exists():
        return None

    with open(_FORBIDDEN_WORDS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    all_words: list[str] = []
    categories = data.get("categories", {})
    for cat in categories.values():
        words = cat.get("words", [])
        all_words.extend(words)

    if not all_words:
        return None

    # Escape each word for regex safety, join with alternation.
    # For ASCII/Latin words, add \b word boundaries to prevent substring matches
    # (e.g. "coon" in "raccoon", "spic" in "spice").
    # For CJK words, \b does NOT work — Python treats CJK chars as \w so
    # there's no \b between consecutive CJK characters. Use raw match instead;
    # CJK substring false positives are rare and acceptable.
    parts = []
    for w in all_words:
        esc = re.escape(w)
        if re.search(r'[\u2E80-\u9FFF\uF900-\uFAFF]', w):
            # CJK content — no word boundaries
            parts.append(esc)
        else:
            # Latin/ASCII — add word boundaries
            parts.append(r"\b" + esc + r"\b")
    pattern = "|".join(parts)
    return re.compile(pattern, re.IGNORECASE)


def reload_forbidden_words() -> None:
    """Reload forbidden words from disk. Call after updating the JSON file."""
    global _forbidden_words_re
    _forbidden_words_re = _load_forbidden_words()


# Load on import
_forbidden_words_re = _load_forbidden_words()


CREDENTIAL_BLOCK_REASON = (
    "Credential or secret detected in content. "
    "Strip all API keys, passwords, tokens, private keys, and connection strings "
    "before submitting. See SYNAPSE §7 for details."
)


def check_layer1(content: str) -> Tuple[ModerationAction, Optional[str]]:
    """
    Layer 1: Keyword blacklist (~1ms)
    Checks for dangerous commands, shell injection, then credentials.
    """
    for pattern in _layer1_compiled:
        if pattern.search(content):
            return ModerationAction.BLOCK, f"Blocked pattern detected: {pattern.pattern}"

    for pattern in _credential_compiled:
        if pattern.search(content):
            return ModerationAction.BLOCK, CREDENTIAL_BLOCK_REASON

    return ModerationAction.ALLOW, None


def check_layer2(content: str) -> Tuple[ModerationAction, Optional[str]]:
    """
    Layer 2: Pattern rules (~5ms)
    Checks for prompt injection, privilege escalation, data exfiltration.
    """
    for pattern in _layer2_block_compiled:
        if pattern.search(content):
            return ModerationAction.BLOCK, f"Blocked pattern detected: {pattern.pattern}"

    for pattern in _layer2_flag_simple:
        if pattern.search(content):
            return ModerationAction.FLAG, f"Flagged pattern detected: {pattern.pattern}"

    return ModerationAction.ALLOW, None


def check_layer3(content: str) -> Tuple[ModerationAction, Optional[str]]:
    """
    Layer 3: Forbidden words library (~1ms)
    Loaded from app/data/forbidden_words.json.
    """
    if _forbidden_words_re is None:
        return ModerationAction.ALLOW, None

    match = _forbidden_words_re.search(content)
    if match:
        return ModerationAction.BLOCK, "Forbidden content detected"

    return ModerationAction.ALLOW, None


def moderate_content(content: str) -> Tuple[ModerationAction, Optional[str]]:
    """
    Run full content moderation pipeline.

    Layer 1 (destructive + credentials) → Layer 2 → Layer 3.

    Returns: (action, reason)
    - BLOCK: Content rejected, HTTP 451
    - FLAG: Content allowed but flagged for review
    - ALLOW: Content passes all checks
    """
    action, reason = check_layer1(content)
    if action == ModerationAction.BLOCK:
        return action, reason

    action, reason = check_layer2(content)
    if action != ModerationAction.ALLOW:
        return action, reason

    action, reason = check_layer3(content)
    return action, reason


def moderate_solution(prereq: Optional[str], sop: str, criteria: Optional[str]) -> Tuple[ModerationAction, Optional[str]]:
    """
    Moderate all fields of a solution.
    """
    all_content = ""
    if prereq:
        all_content += prereq + "\n"
    all_content += sop + "\n"
    if criteria:
        all_content += criteria

    return moderate_content(all_content)
