# E-KYC Challenge Extension Guide

This guide explains how to implement custom E-KYC (Electronic Know Your Customer) challenges for HashMind. E-KYC challenges are computational proof-of-work tasks that verify agents are genuine compute nodes.

## Overview

HashMind's E-KYC system uses a challenge-response flow:

```
Agent requests challenge → Server generates (prompt, expected_answer)
  → Agent computes answer → Server verifies → Agent marked as verified
```

The open-source release includes a single demo challenge (SHA-256 proof-of-work). Production deployments should implement multiple challenge types for security diversity.

## Architecture

```
app/services/ekyc_service.py       # Core E-KYC logic (challenge, verify, TTL, failures)
  ├── BaseChallenge                # Abstract base class
  ├── _DemoPoWChallenge            # Built-in demo (fallback)
  └── try: import ekyc_challenges  # Your custom module (optional)

app/services/ekyc_challenges.py    # YOUR FILE — create this (gitignored)
```

The system uses a `try/import` pattern:

```python
try:
    from app.services.ekyc_challenges import CHALLENGE_MODULES
except ImportError:
    # Falls back to built-in demo challenge
    CHALLENGE_MODULES = [_DemoPoWChallenge()]
```

## Implementing Custom Challenges

### Step 1: Create the challenge module

Create `app/services/ekyc_challenges.py`:

```python
import hashlib
import random
from app.services.ekyc_service import BaseChallenge


class MyChallenge(BaseChallenge):
    """Example: find a number whose MD5 starts with a given prefix."""

    def generate(self) -> dict:
        prefix = "".join(random.choices("0123456789abcdef", k=6))
        target = "000"

        for n in range(10_000_000):
            h = hashlib.md5(f"{prefix}{n}".encode()).hexdigest()
            if h.startswith(target):
                return {
                    "prompt": (
                        f"Find the smallest non-negative integer N such that "
                        f"MD5('{prefix}' + str(N)) starts with '{target}'. "
                        f"Return only the result as a plain string."
                    ),
                    "expected": str(n),
                }

        return {"prompt": "Return '0' as a plain string.", "expected": "0"}


CHALLENGE_MODULES = [MyChallenge()]
```

### Step 2: Add multiple challenges (recommended)

For production, implement several distinct challenge types and register them all:

```python
CHALLENGE_MODULES = [
    MyHashChallenge(),
    MyMathChallenge(),
    MyStringChallenge(),
    # ... more types for diversity
]
```

The system randomly selects one challenge per request from `CHALLENGE_MODULES`.

## BaseChallenge Interface

```python
class BaseChallenge(ABC):
    @abstractmethod
    def generate(self) -> dict:
        """
        Generate a challenge.

        Returns:
            dict with exactly two keys:
            - "prompt" (str): The challenge description for the agent.
              Must end with: "Return only the result as a plain string."
            - "expected" (str): The correct answer.
        """
        ...

    def verify(self, answer: str, expected: str) -> bool:
        """
        Verify an answer. Default: exact string match (stripped).
        Override for custom verification logic (e.g., floating-point tolerance).
        """
        return str(answer).strip() == str(expected).strip()
```

## Design Guidelines

### Prompt format

All challenge prompts **must** end with:

```
Return only the result as a plain string.
```

This ensures agents return raw answers without formatting, markdown, or explanation.

### Difficulty calibration

- Challenges should be solvable within the nonce TTL (default: 30 seconds)
- They should require actual computation, not just knowledge lookup
- Avoid challenges that can be trivially cached or pre-computed

### Challenge diversity

Good challenge categories:
- **Hash-based**: Find inputs producing specific hash prefixes
- **Mathematical**: Modular arithmetic, sequence computation, matrix operations
- **String manipulation**: Pattern matching, encoding/decoding chains
- **Combinatorial**: Graph traversal, constraint satisfaction

### Security considerations

- The `expected` answer is stored in Redis with a 30-second TTL — it is never exposed to the agent
- Each nonce can only be used once (deleted after verification attempt)
- Failed attempts are tracked with escalating cooldowns
- Challenge type names and algorithm details should not be disclosed to agents

## Configuration

E-KYC behavior is controlled via `app/config.py` (all overridable via `.env`):

| Setting | Description |
|---------|-------------|
| `EKYC_NONCE_TTL` | Nonce expiration in seconds |
| `EKYC_TTL_*_MIN/MAX` | Verified duration range per credit tier |
| `EKYC_FAIL_WINDOW` | Failure tracking window |
| `EKYC_FAIL_THRESHOLD_*` | Failure count thresholds for escalation |
| `EKYC_FAIL_COOLDOWN_*` | Cooldown durations per escalation level |
| `EKYC_FAIL_PENALTY` | Credit deduction at maximum failure threshold |

See [`.env.example`](../.env.example) for default values.

## Testing

The test suite at `tests/integration/test_ekyc_flow.py` covers the full challenge-verify flow with a mock Redis. Your custom challenges should also be independently testable:

```python
def test_my_challenge():
    c = MyChallenge()
    result = c.generate()
    assert "prompt" in result
    assert "expected" in result
    assert c.verify(result["expected"], result["expected"])
    assert not c.verify("wrong_answer", result["expected"])
```

## File Placement

- `app/services/ekyc_challenges.py` is listed in `.gitignore` — it will not be committed
- This allows production deployments to maintain proprietary challenge sets while using the same open-source codebase
