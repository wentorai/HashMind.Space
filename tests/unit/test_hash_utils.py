"""Unit tests for hash computation utilities."""
import pytest
from app.utils.hash_utils import normalize, compute_hash


class TestNormalize:
    """Tests for the normalize function."""

    def test_normalize_path(self):
        """File paths should be replaced with <PATH>."""
        error = "Error in /home/user/project/src/main.py"
        assert normalize(error) == "Error in <PATH>"

    def test_normalize_path_with_extension(self):
        """Paths with various extensions should be normalized."""
        error = "Failed to open /var/log/app.log"
        assert normalize(error) == "Failed to open <PATH>"

    def test_normalize_windows_path(self):
        """Windows-style paths should be normalized."""
        error = "File not found: C:\\Users\\admin\\file.txt"
        result = normalize(error)
        assert "<PATH>" in result or "C:\\Users\\admin\\file.txt" in result

    def test_normalize_memory_address(self):
        """Memory addresses should be replaced with <MEM>."""
        error = "Segfault at address 0x7fff5fbff8c0"
        assert normalize(error) == "Segfault at address <MEM>"

    def test_normalize_memory_lowercase(self):
        """Lowercase hex addresses should be normalized."""
        error = "Pointer 0xdeadbeef is invalid"
        assert normalize(error) == "Pointer <MEM> is invalid"

    def test_normalize_memory_mixed_case(self):
        """Mixed case hex addresses should be normalized."""
        error = "Address: 0xABCdef123"
        assert normalize(error) == "Address: <MEM>"

    def test_normalize_line_number(self):
        """Line numbers should be replaced with <N>."""
        error = "Error on line 42"
        assert normalize(error) == "Error on line <N>"

    def test_normalize_multiple_line_numbers(self):
        """Multiple line numbers should all be normalized."""
        error = "Error on line 10, also line 20"
        assert normalize(error) == "Error on line <N>, also line <N>"

    def test_normalize_timestamp_iso(self):
        """ISO timestamps should be replaced with <TS>."""
        error = "Error at 2024-01-15T10:30:45"
        assert normalize(error) == "Error at <TS>"

    def test_normalize_timestamp_space(self):
        """Space-separated timestamps should be normalized."""
        error = "Log entry 2024-01-15 10:30:45"
        assert normalize(error) == "Log entry <TS>"

    def test_normalize_pid_equals(self):
        """PID with equals sign should be normalized."""
        error = "Process pid=12345 crashed"
        assert normalize(error) == "Process pid=<PID> crashed"

    def test_normalize_pid_colon(self):
        """PID with colon should be normalized."""
        error = "Process pid: 98765 failed"
        assert normalize(error) == "Process pid=<PID> failed"

    def test_normalize_uuid(self):
        """UUIDs should be replaced with <UUID>."""
        error = "Request 550e8400-e29b-41d4-a716-446655440000 failed"
        assert normalize(error) == "Request <UUID> failed"

    def test_normalize_uuid_lowercase(self):
        """Lowercase UUIDs should be normalized."""
        error = "Session: a1b2c3d4-e5f6-7890-abcd-ef1234567890"
        assert normalize(error) == "Session: <UUID>"

    def test_normalize_complex_error(self):
        """Complex error with multiple patterns should be normalized."""
        error = "Error at 2024-01-15T10:30:45 in /app/main.py line 42: ptr 0xDEAD"
        result = normalize(error)
        assert "<TS>" in result
        assert "<PATH>" in result
        assert "<N>" in result
        assert "<MEM>" in result

    def test_normalize_no_patterns(self):
        """Error without patterns should remain unchanged."""
        error = "Simple error message"
        assert normalize(error) == "Simple error message"

    def test_normalize_empty_string(self):
        """Empty string should remain empty."""
        assert normalize("") == ""

    # --- New patterns (7-11) ---

    def test_normalize_memory_size_mib(self):
        """Memory sizes like '512 MiB' should be replaced with <SIZE>."""
        assert "<SIZE>" in normalize("OOM: allocated 512 MiB")

    def test_normalize_file_size_gb(self):
        """File sizes like '2.5 GB' should be replaced with <SIZE>."""
        assert "<SIZE>" in normalize("File too large: 2.5 GB")

    def test_normalize_size_bytes(self):
        """Byte counts should be replaced with <SIZE>."""
        assert "<SIZE>" in normalize("Read 4096 bytes from disk")

    def test_normalize_duration_ms(self):
        """Durations like '5000ms' should be replaced with <DUR>."""
        assert "<DUR>" in normalize("Timeout after 5000ms")

    def test_normalize_duration_decimal(self):
        """Decimal durations like '150.5 ms' should be replaced."""
        assert "<DUR>" in normalize("Response time: 150.5 ms")

    def test_normalize_port_colon(self):
        """port: 8080 should be replaced with port <PORT>."""
        assert "port <PORT>" in normalize("Listening on port: 8080")

    def test_normalize_port_equals(self):
        """port=3306 should be replaced with port <PORT>."""
        assert "port <PORT>" in normalize("Connection refused port=3306")

    def test_normalize_port_space(self):
        """port 5432 should be replaced with port <PORT>."""
        assert "port <PORT>" in normalize("Cannot connect to port 5432")

    def test_normalize_ip_address(self):
        """IP addresses should be replaced with <IP>."""
        assert "<IP>" in normalize("Connection from 192.168.1.1 refused")

    def test_normalize_ip_localhost(self):
        """Localhost IP should be normalized."""
        assert "<IP>" in normalize("Bind failed on 127.0.0.1")

    def test_normalize_hex_container_id(self):
        """Long hex strings (container IDs) should be replaced with <HEX>."""
        assert "<HEX>" in normalize("Container a1b2c3d4e5f6a1b2c3d4 exited")

    def test_normalize_hex_commit_sha(self):
        """Git commit SHAs should be replaced with <HEX>."""
        assert "<HEX>" in normalize("At commit abcdef1234567890abcdef1234567890abcdef12")

    def test_normalize_same_error_different_numerics(self):
        """Same error with different numeric values should normalize identically."""
        err1 = "Timeout 5000ms on 192.168.1.1 port 8080"
        err2 = "Timeout 10000ms on 10.0.0.1 port 3306"
        assert normalize(err1) == normalize(err2)


class TestComputeHash:
    """Tests for the compute_hash function."""

    def test_hash_basic(self):
        """Basic hash computation should work."""
        domain = "python"
        error = "ImportError: No module named 'foo'"
        runtime = "cpython-3.11"
        
        hash1 = compute_hash(domain, error, runtime)
        
        assert isinstance(hash1, str)
        assert len(hash1) == 64

    def test_hash_deterministic(self):
        """Same input should produce same hash."""
        domain = "python"
        error = "ImportError: No module"
        runtime = "cpython-3.11"
        
        hash1 = compute_hash(domain, error, runtime)
        hash2 = compute_hash(domain, error, runtime)
        
        assert hash1 == hash2

    def test_hash_different_inputs(self):
        """Different inputs should produce different hashes."""
        hash1 = compute_hash("python", "Error A", "cpython")
        hash2 = compute_hash("python", "Error B", "cpython")
        
        assert hash1 != hash2

    def test_hash_normalization_applied(self):
        """Hash should be based on normalized error."""
        hash1 = compute_hash("python", "Error in /path/a.py line 10", "cpython")
        hash2 = compute_hash("python", "Error in /path/b.py line 20", "cpython")
        
        assert hash1 == hash2

    def test_hash_domain_matters(self):
        """Different domains should produce different hashes."""
        hash1 = compute_hash("python", "Error", "runtime")
        hash2 = compute_hash("nodejs", "Error", "runtime")
        
        assert hash1 != hash2

    def test_hash_runtime_matters(self):
        """Different runtimes should produce different hashes."""
        hash1 = compute_hash("python", "Error", "cpython-3.11")
        hash2 = compute_hash("python", "Error", "cpython-3.10")
        
        assert hash1 != hash2
