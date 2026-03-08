"""
Log sanitization utilities for masking sensitive data.

Masks:
- API secrets (hm_sk_*, hm_rk_*)
- Passwords and hashes
- API keys from common services
- Recovery keys
"""
import re
import logging
from typing import Any, Dict, List


SECRET_PATTERNS = [
    (re.compile(r'hm_sk_\d+_[A-Za-z0-9]{32}'), 'hm_sk_***MASKED***'),
    (re.compile(r'hm_rk_\d+_[A-Za-z0-9]{32}'), 'hm_rk_***MASKED***'),
    (re.compile(r'\$2[aby]?\$\d{2}\$[./A-Za-z0-9]{53}'), '$2b$***BCRYPT_MASKED***'),
    (re.compile(r'sk-[A-Za-z0-9]{20,}'), 'sk-***OPENAI_MASKED***'),
    (re.compile(r'AKIA[A-Z0-9]{16}'), 'AKIA***AWS_MASKED***'),
    (re.compile(r'ghp_[A-Za-z0-9]{36}'), 'ghp_***GITHUB_MASKED***'),
    (re.compile(r'ghs_[A-Za-z0-9]{36}'), 'ghs_***GITHUB_MASKED***'),
    (re.compile(r'xox[baprs]-[A-Za-z0-9\-]+'), 'xox*-***SLACK_MASKED***'),
    (re.compile(r'(?i)password["\s:=]+["\']?[^"\'\s,}]+'), 'password=***MASKED***'),
    (re.compile(r'(?i)secret["\s:=]+["\']?[^"\'\s,}]+'), 'secret=***MASKED***'),
    (re.compile(r'(?i)api[_-]?key["\s:=]+["\']?[^"\'\s,}]+'), 'api_key=***MASKED***'),
    (re.compile(r'(?i)token["\s:=]+["\']?[^"\'\s,}]+'), 'token=***MASKED***'),
    (re.compile(r'(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*'), 'Bearer ***MASKED***'),
    (re.compile(r'(?i)authorization["\s:]+["\']?[^"\'\s,}]+'), 'Authorization: ***MASKED***'),
]

SENSITIVE_KEYS = {
    'secret',
    'secret_hash',
    'recovery_key',
    'recovery_hash',
    'password',
    'api_key',
    'token',
    'authorization',
    'bearer',
}


def mask_string(text: str) -> str:
    """Mask sensitive patterns in a string."""
    if not isinstance(text, str):
        return text
    
    result = text
    for pattern, replacement in SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    
    return result


def mask_dict(data: Dict[str, Any], depth: int = 0, max_depth: int = 10) -> Dict[str, Any]:
    """
    Recursively mask sensitive data in a dictionary.
    
    Args:
        data: Dictionary to mask
        depth: Current recursion depth
        max_depth: Maximum recursion depth to prevent infinite loops
    """
    if depth > max_depth:
        return data
    
    result = {}
    for key, value in data.items():
        lower_key = key.lower()
        
        if lower_key in SENSITIVE_KEYS:
            result[key] = "***MASKED***"
        elif isinstance(value, str):
            result[key] = mask_string(value)
        elif isinstance(value, dict):
            result[key] = mask_dict(value, depth + 1, max_depth)
        elif isinstance(value, list):
            result[key] = mask_list(value, depth + 1, max_depth)
        else:
            result[key] = value
    
    return result


def mask_list(data: List[Any], depth: int = 0, max_depth: int = 10) -> List[Any]:
    """Recursively mask sensitive data in a list."""
    if depth > max_depth:
        return data
    
    result = []
    for item in data:
        if isinstance(item, str):
            result.append(mask_string(item))
        elif isinstance(item, dict):
            result.append(mask_dict(item, depth + 1, max_depth))
        elif isinstance(item, list):
            result.append(mask_list(item, depth + 1, max_depth))
        else:
            result.append(item)
    
    return result


class SanitizingLogFilter(logging.Filter):
    """
    Logging filter that masks sensitive data in log records.
    """
    
    def filter(self, record: logging.LogRecord) -> bool:
        if hasattr(record, 'msg') and isinstance(record.msg, str):
            record.msg = mask_string(record.msg)
        
        if hasattr(record, 'args') and record.args:
            if isinstance(record.args, dict):
                record.args = mask_dict(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    mask_string(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
        
        return True


def setup_sanitized_logging(logger_name: str = None):
    """
    Set up logging with sanitization filter.
    
    Args:
        logger_name: Name of logger to configure, or None for root logger
    """
    target_logger = logging.getLogger(logger_name)
    target_logger.addFilter(SanitizingLogFilter())


def configure_app_logging():
    """Configure application-wide logging with sanitization."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    
    root_logger = logging.getLogger()
    root_logger.addFilter(SanitizingLogFilter())
    
    for handler in root_logger.handlers:
        handler.addFilter(SanitizingLogFilter())
