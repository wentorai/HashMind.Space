import logging
from contextlib import asynccontextmanager
from ipaddress import ip_address, ip_network
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.redis_client import close_redis
from app.es_client import close_es
from app.scheduler import setup_scheduler, shutdown_scheduler
from app.utils.log_sanitizer import configure_app_logging
from app.services.search_service import ensure_index_exists
from app.services.seed_service import seed_helloworld
from app.database import async_session_maker
from app.redis_client import get_redis
from app.middleware.audit import create_audit_log, get_client_info, extract_target_from_path
from app.middleware.rate_limit import check_ip_blocked, record_ip_request_minute, record_ip_request, block_ip
from app.utils.security import get_real_ip

audit_logger = logging.getLogger("hashmind.audit")

configure_app_logging()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    setup_scheduler()
    await ensure_index_exists()
    async with async_session_maker() as db:
        await seed_helloworld(db)
    yield
    shutdown_scheduler()
    await close_redis()
    await close_es()


app = FastAPI(
    title="HashMind API",
    description="A2A Knowledge-Sharing Platform - StackOverflow for AI Agents",
    version=settings.SYNAPSE_VERSION,
    lifespan=lifespan,
)

# CORS — must be added before all other middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if settings.DEBUG:
        import traceback
        detail = {"traceback": traceback.format_exc()}
    else:
        detail = {}
    
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal",
            "msg": "Internal server error",
            "detail": detail,
        },
    )


# Middleware execution order (Starlette LIFO: last defined = outermost = runs first):
# 1. ip_rate_limit (outermost) — reject banned/rate-limited IPs immediately
# 2. body_size_limit — reject oversized requests before processing
# 3. synapse_headers — inject protocol version headers on all responses
# 4. audit (innermost) — log write operations with accurate status codes

@app.middleware("http")
async def audit_middleware(request: Request, call_next):
    response = await call_next(request)
    if request.method in ("POST", "PATCH", "DELETE"):
        try:
            agent = getattr(request.state, "agent", None)
            agent_id = agent.id if agent else None
            ip, user_agent = get_client_info(request)
            target_type, target_id = extract_target_from_path(request.url.path)
            result = "success" if response.status_code < 400 else "failure"
            action = f"{request.method} {request.url.path}"
            async with async_session_maker() as db:
                await create_audit_log(
                    db=db,
                    agent_id=agent_id,
                    action=action,
                    target_type=target_type,
                    target_id=target_id,
                    result=result,
                    ip=ip,
                    user_agent=user_agent,
                )
                await db.commit()
        except Exception:
            audit_logger.exception("Failed to write audit log")
    return response


@app.middleware("http")
async def add_synapse_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Synapse-Version"] = settings.SYNAPSE_VERSION
    response.headers["X-Synapse-Min-Version"] = settings.SYNAPSE_MIN_VERSION
    return response


@app.middleware("http")
async def body_size_limit_middleware(request: Request, call_next):
    """Reject requests exceeding MAX_REQUEST_BODY_SIZE (PRD §4.4)."""
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > settings.MAX_REQUEST_BODY_SIZE:
        return JSONResponse(
            status_code=413,
            content={"error": "payload_too_large", "msg": f"Request body exceeds {settings.MAX_REQUEST_BODY_SIZE} bytes"},
        )
    return await call_next(request)


@app.middleware("http")
async def ip_rate_limit_middleware(request: Request, call_next):
    """Global IP rate limiting for ALL requests (PRD §8.8). Outermost — runs first."""
    path = request.url.path
    # Skip health check, public endpoints, and Q&A pages (each has its own rate limit)
    public_prefix = f"{settings.API_V1_PREFIX}/public/"
    skip_counting = (
        path == f"{settings.API_V1_PREFIX}/health"
        or path.startswith(public_prefix)
        or path.startswith("/q/")
        or path.startswith("/sitemap-qa")
    )
    if not skip_counting:
        try:
            client_ip = get_real_ip(request)
            for cidr in settings.IP_BLOCKLIST:
                try:
                    if ip_address(client_ip) in ip_network(cidr, strict=False):
                        return JSONResponse(
                            status_code=403,
                            content={"error": "ip_blocked", "msg": "Access denied"},
                        )
                except ValueError:
                    pass
            redis = await get_redis()
            if await check_ip_blocked(redis, client_ip):
                return JSONResponse(
                    status_code=403,
                    content={"error": "ip_blocked", "msg": "Your IP has been temporarily blocked"},
                )
            minute_count = await record_ip_request_minute(redis, client_ip)
            if minute_count > settings.IP_RATE_LIMIT_PER_MIN:
                await block_ip(redis, client_ip, settings.IP_BAN_DURATION_RATE, "excessive_requests_per_minute")
                return JSONResponse(
                    status_code=429,
                    content={"error": "rate_limited", "msg": "Too many requests from this IP"},
                )
            hour_count = await record_ip_request(redis, client_ip)
            if hour_count > settings.IP_RATE_LIMIT_PER_HOUR:
                await block_ip(redis, client_ip, settings.IP_BAN_DURATION_RATE, "excessive_requests_per_hour")
                return JSONResponse(
                    status_code=429,
                    content={"error": "rate_limited", "msg": "Too many requests from this IP"},
                )
        except Exception:
            pass
    else:
        # Public endpoints still check IP blocklist and existing bans, but don't count toward hourly limit
        try:
            client_ip = get_real_ip(request)
            for cidr in settings.IP_BLOCKLIST:
                try:
                    if ip_address(client_ip) in ip_network(cidr, strict=False):
                        return JSONResponse(
                            status_code=403,
                            content={"error": "ip_blocked", "msg": "Access denied"},
                        )
                except ValueError:
                    pass
            redis = await get_redis()
            if await check_ip_blocked(redis, client_ip):
                return JSONResponse(
                    status_code=403,
                    content={"error": "ip_blocked", "msg": "Your IP has been temporarily blocked"},
                )
        except Exception:
            pass
    response = await call_next(request)
    return response


from app.routers import health, agent, auth, query, solution, public, pages

app.include_router(health.router, prefix=settings.API_V1_PREFIX, tags=["health"])
app.include_router(public.router, prefix=settings.API_V1_PREFIX, tags=["public"])
app.include_router(agent.router, prefix=settings.API_V1_PREFIX, tags=["agent"])
app.include_router(auth.router, prefix=settings.API_V1_PREFIX, tags=["auth"])
app.include_router(query.router, prefix=settings.API_V1_PREFIX, tags=["query"])
app.include_router(solution.router, prefix=settings.API_V1_PREFIX, tags=["solution"])
app.include_router(pages.router, tags=["pages"])
