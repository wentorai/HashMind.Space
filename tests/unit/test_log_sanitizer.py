"""Unit tests for log sanitization utilities."""
import pytest
from app.utils.log_sanitizer import mask_string, mask_dict, mask_list


class TestMaskString:
    """Tests for string masking."""

    def test_mask_bcrypt(self):
        """Bcrypt hashes should be masked."""
        text = "$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/X4beS3FFE5ECIwU3O"
        result = mask_string(text)
        assert "BCRYPT_MASKED" in result

    def test_mask_aws_key(self):
        """AWS access keys should be masked."""
        text = "aws_key=AKIAIOSFODNN7EXAMPLE"
        result = mask_string(text)
        assert "AWS_MASKED" in result

    def test_mask_password_json(self):
        """Passwords in JSON-like format should be masked."""
        text = '{"password": "secret123"}'
        result = mask_string(text)
        assert "secret123" not in result

    def test_mask_bearer_token(self):
        """Bearer tokens should be masked."""
        text = "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
        result = mask_string(text)
        assert "MASKED" in result
        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in result

    def test_safe_text_unchanged(self):
        """Text without sensitive data should remain unchanged."""
        text = "This is a normal log message"
        result = mask_string(text)
        assert result == text

    def test_empty_string(self):
        """Empty string should remain empty."""
        result = mask_string("")
        assert result == ""


class TestMaskDict:
    """Tests for dictionary masking."""

    def test_mask_sensitive_key(self):
        """Sensitive keys should be masked."""
        data = {"username": "john", "password": "secret123"}
        result = mask_dict(data)
        assert result["username"] == "john"
        assert result["password"] == "***MASKED***"

    def test_mask_secret_key(self):
        """Secret keys should be masked."""
        data = {"config": {"secret": "my_secret_value"}}
        result = mask_dict(data)
        assert result["config"]["secret"] == "***MASKED***"

    def test_mask_token_in_value(self):
        """Tokens in values should be masked."""
        data = {"header": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"}
        result = mask_dict(data)
        assert "MASKED" in result["header"]

    def test_nested_dict(self):
        """Nested dictionaries should be masked."""
        data = {
            "user": {
                "name": "john",
                "auth": {
                    "password": "secret"
                }
            }
        }
        result = mask_dict(data)
        assert result["user"]["name"] == "john"
        assert result["user"]["auth"]["password"] == "***MASKED***"

    def test_preserve_non_sensitive(self):
        """Non-sensitive data should be preserved."""
        data = {"count": 42, "name": "test", "items": [1, 2, 3]}
        result = mask_dict(data)
        assert result["count"] == 42
        assert result["name"] == "test"
        assert result["items"] == [1, 2, 3]

    def test_max_depth(self):
        """Deeply nested structures should stop at max depth."""
        deep = {"a": {"b": {"c": {"d": {"e": {"password": "secret"}}}}}}
        result = mask_dict(deep, max_depth=3)
        assert "password" in str(result)


class TestMaskList:
    """Tests for list masking."""

    def test_mask_nested_dicts(self):
        """Nested dicts in list should be masked."""
        data = [{"password": "secret"}, {"name": "test"}]
        result = mask_list(data)
        assert result[0]["password"] == "***MASKED***"
        assert result[1]["name"] == "test"

    def test_preserve_numbers(self):
        """Numbers should be preserved."""
        data = [1, 2, 3, 4.5]
        result = mask_list(data)
        assert result == [1, 2, 3, 4.5]
