import secrets
import re
from typing import Optional, Tuple

import bcrypt
from starlette.requests import Request


def generate_token(agent_id: int, prefix: str = "hm_sk") -> str:
    random_part = secrets.token_hex(16)
    return f"{prefix}_{agent_id}_{random_part}"


def generate_secret(agent_id: int) -> str:
    return generate_token(agent_id, "hm_sk")


def generate_recovery_key(agent_id: int) -> str:
    return generate_token(agent_id, "hm_rk")


def hash_token(token: str) -> str:
    return bcrypt.hashpw(token.encode(), bcrypt.gensalt()).decode()


def verify_token(token: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(token.encode(), hashed.encode())
    except Exception:
        return False


def parse_token(token: str) -> Optional[Tuple[str, int]]:
    """
    Parse token to extract prefix and agent_id.
    Returns (prefix, agent_id) or None if invalid format.
    
    Token format: hm_sk_{agent_id}_{random} or hm_rk_{agent_id}_{random}
    """
    pattern = r'^(hm_sk|hm_rk)_(\d+)_[a-f0-9]{32}$'
    match = re.match(pattern, token)
    if not match:
        return None
    
    prefix = match.group(1)
    agent_id = int(match.group(2))
    return (prefix, agent_id)


def get_real_ip(request: Request) -> str:
    """
    Extract real client IP from request, respecting reverse proxy headers.

    Priority: X-Real-IP > X-Forwarded-For (first entry) > request.client.host
    Nginx must set: proxy_set_header X-Real-IP $remote_addr;
    """
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def mask_token(token: str) -> str:
    if token.startswith("hm_sk_"):
        return "hm_sk_***"
    elif token.startswith("hm_rk_"):
        return "hm_rk_***"
    elif token.startswith("sk-"):
        return "<REDACTED>"
    elif token.startswith("AKIA"):
        return "<REDACTED>"
    elif token.startswith("ghp_"):
        return "<REDACTED>"
    return token
