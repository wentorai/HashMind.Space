import hashlib
import re


def normalize(error: str) -> str:
    """
    Normalize error string for hash computation.

    Replaces environment-specific values with placeholders:
    1. File paths: /path/to/file -> <PATH>
    2. Memory addresses: 0x7fff... -> <MEM>
    3. Line numbers: line 42 -> line <N>
    4. Timestamps: 2024-01-15 10:30:00 -> <TS>
    5. PIDs: pid=12345 -> pid=<PID>
    6. UUIDs: 550e8400-e29b-... -> <UUID>
    7. Memory/file sizes: 512 MiB, 2.5 GB -> <SIZE>
    8. Durations: 150ms, 5000ms -> <DUR>
    9. Ports: port 8080, port=3306 -> port <PORT>
    10. IP addresses: 192.168.1.1 -> <IP>
    11. Long hex strings (container IDs, commit SHAs) -> <HEX>
    """
    result = error

    # 1. File paths
    result = re.sub(r'/[\w/.-]+', '<PATH>', result)

    # 2. Memory addresses (0x prefix)
    result = re.sub(r'0x[0-9a-fA-F]+', '<MEM>', result)

    # 3. Line numbers
    result = re.sub(r'line \d+', 'line <N>', result)

    # 4. Timestamps
    result = re.sub(
        r'\d{4}-\d{2}-\d{2}[\sT]\d{2}:\d{2}:\d{2}',
        '<TS>',
        result
    )

    # 5. PIDs
    result = re.sub(r'pid[=:]\s*\d+', 'pid=<PID>', result)

    # 6. UUIDs
    result = re.sub(
        r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
        '<UUID>',
        result,
        flags=re.IGNORECASE
    )

    # 7. Memory/file sizes: "512 MiB", "2.5 GB"
    result = re.sub(r'\d+\.?\d*\s*(?:GiB|MiB|KiB|GB|MB|KB|bytes)\b', '<SIZE>', result, flags=re.IGNORECASE)

    # 8. Durations: "150ms", "5000ms"
    result = re.sub(r'\d+\.?\d*\s*ms\b', '<DUR>', result)

    # 9. Ports: "port 8080", "port=3306"
    result = re.sub(r'port\s*[:=]?\s*\d+', 'port <PORT>', result, flags=re.IGNORECASE)

    # 10. IP addresses
    result = re.sub(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b', '<IP>', result)

    # 11. Long hex strings (container IDs, commit SHAs) — AFTER UUID and MEM
    result = re.sub(r'\b[0-9a-f]{12,64}\b', '<HEX>', result)

    return result


def compute_hash(domain: str, error: str, runtime: str) -> str:
    """
    Compute hash for query deduplication.
    
    Hash = SHA256(domain + "|" + normalize(error) + "|" + runtime)
    
    Only uses domain, error, and runtime for hash computation.
    Other fields like intent, action, os are NOT included.
    """
    normalized_error = normalize(error)
    content = f"{domain}|{normalized_error}|{runtime}"
    return hashlib.sha256(content.encode()).hexdigest()
