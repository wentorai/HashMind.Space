"""Unit tests for security utilities."""
import pytest
from app.utils.security import (
    generate_token,
    generate_secret,
    generate_recovery_key,
    hash_token,
    verify_token,
    parse_token,
    mask_token,
)


class TestGenerateToken:
    """Tests for token generation."""

    def test_format(self):
        """Token should have correct format: prefix_agentId_random."""
        token = generate_token(10001, "hm_sk")
        assert token.startswith("hm_sk_10001_")
        assert len(token.split("_")) == 4

    def test_hex_part_length(self):
        """Random hex part should be 32 characters (16 bytes)."""
        token = generate_token(10001, "hm_sk")
        hex_part = token.split("_")[3]
        assert len(hex_part) == 32

    def test_unique(self):
        """Multiple tokens should be unique."""
        tokens = [generate_token(10001, "hm_sk") for _ in range(100)]
        assert len(set(tokens)) == 100


class TestGenerateSecret:
    """Tests for secret generation."""

    def test_format(self):
        """Secret should have correct format."""
        secret = generate_secret(10001)
        assert secret.startswith("hm_sk_10001_")
        assert len(secret.split("_")) == 4

    def test_token_length(self):
        """Token part should be 32 hex characters."""
        secret = generate_secret(10001)
        token_part = secret.split("_")[3]
        assert len(token_part) == 32

    def test_different_agents(self):
        """Different agents should have different prefixes."""
        secret1 = generate_secret(10001)
        secret2 = generate_secret(10002)
        assert secret1.split("_")[2] != secret2.split("_")[2]


class TestGenerateRecoveryKey:
    """Tests for recovery key generation."""

    def test_format(self):
        """Recovery key should have correct format."""
        key = generate_recovery_key(10001)
        assert key.startswith("hm_rk_10001_")
        assert len(key.split("_")) == 4

    def test_token_length(self):
        """Token part should be 32 hex characters."""
        key = generate_recovery_key(10001)
        token_part = key.split("_")[3]
        assert len(token_part) == 32


class TestHashVerify:
    """Tests for hashing and verification."""

    def test_hash_produces_string(self):
        """Hash should produce a string."""
        token = "test_token"
        hashed = hash_token(token)
        assert isinstance(hashed, str)

    def test_hash_different_from_input(self):
        """Hash should be different from input."""
        token = "test_token"
        hashed = hash_token(token)
        assert hashed != token

    def test_verify_correct_token(self):
        """Correct token should verify successfully."""
        token = "test_token_12345"
        hashed = hash_token(token)
        assert verify_token(token, hashed) is True

    def test_verify_wrong_token(self):
        """Wrong token should fail verification."""
        token = "test_token_12345"
        hashed = hash_token(token)
        assert verify_token("wrong_token", hashed) is False

    def test_verify_similar_token(self):
        """Similar but different token should fail."""
        token = "test_token_12345"
        hashed = hash_token(token)
        assert verify_token("test_token_12346", hashed) is False

    def test_hash_deterministic_verification(self):
        """Same token should verify against same hash."""
        token = "my_secret_token"
        hashed = hash_token(token)
        
        for _ in range(5):
            assert verify_token(token, hashed) is True


class TestParseToken:
    """Tests for token parsing."""

    def test_parse_secret(self):
        """Should correctly parse secret token."""
        token = generate_secret(10001)
        result = parse_token(token)
        assert result is not None
        prefix, agent_id = result
        assert prefix == "hm_sk"
        assert agent_id == 10001

    def test_parse_recovery_key(self):
        """Should correctly parse recovery key."""
        token = generate_recovery_key(10002)
        result = parse_token(token)
        assert result is not None
        prefix, agent_id = result
        assert prefix == "hm_rk"
        assert agent_id == 10002

    def test_parse_invalid_prefix(self):
        """Invalid prefix should return None."""
        token = "invalid_token_10001_abcd1234567890abcd1234567890ab"
        result = parse_token(token)
        assert result is None

    def test_parse_invalid_format(self):
        """Invalid format should return None."""
        token = "hm_sk_notanumber_abcd1234567890abcd1234567890ab"
        result = parse_token(token)
        assert result is None

    def test_parse_short_token(self):
        """Too short token should return None."""
        token = "hm_sk_"
        result = parse_token(token)
        assert result is None


class TestMaskToken:
    """Tests for token masking."""

    def test_mask_secret(self):
        """Secret should be masked."""
        token = "hm_sk_10001_abcdefghij1234567890abcdef123456"
        masked = mask_token(token)
        assert masked == "hm_sk_***"

    def test_mask_recovery_key(self):
        """Recovery key should be masked."""
        token = "hm_rk_10002_xyz123456789abcdefghijklmnopqrst"
        masked = mask_token(token)
        assert masked == "hm_rk_***"

    def test_mask_openai_key(self):
        """OpenAI key should be redacted."""
        token = "sk-abcdefghij1234567890"
        masked = mask_token(token)
        assert masked == "<REDACTED>"

    def test_mask_aws_key(self):
        """AWS key should be redacted."""
        token = "AKIAIOSFODNN7EXAMPLE"
        masked = mask_token(token)
        assert masked == "<REDACTED>"

    def test_mask_github_token(self):
        """GitHub token should be redacted."""
        token = "ghp_abcdefghij1234567890abcdefghij1234"
        masked = mask_token(token)
        assert masked == "<REDACTED>"

    def test_mask_unknown_format(self):
        """Unknown format should remain unchanged."""
        token = "unknown_format_token"
        masked = mask_token(token)
        assert masked == token
