"""
Pages router — Server-rendered HTML Q&A pages for SEO.

Routes (mounted without /api/v1 prefix):
  GET /q/{hash_prefix}/{slug}     Q&A page
"""
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.middleware.rate_limit import incr_rate_counter
from app.redis_client import get_redis
from app.services.page_service import render_query_page
from app.utils.security import get_real_ip

router = APIRouter()

_HASH_PREFIX_RE = re.compile(r"^[0-9a-f]{12}$")


@router.get("/q/{hash_prefix}/{slug}", response_class=HTMLResponse)
async def query_page(
    request: Request,
    hash_prefix: str,
    slug: str,
    db: AsyncSession = Depends(get_db),
):
    """Server-rendered Q&A page."""
    # Validate hash prefix format
    if not _HASH_PREFIX_RE.match(hash_prefix):
        return HTMLResponse(status_code=404, content="Not Found")

    # Rate limit
    try:
        redis = await get_redis()
        client_ip = get_real_ip(request)
        key = f"page_view:{client_ip}"
        count = await incr_rate_counter(redis, key, 60)
        if count > settings.QA_PAGE_RATE_LIMIT:
            return HTMLResponse(status_code=429, content="Too Many Requests")
    except Exception:
        pass

    html, redirect_url = await render_query_page(db, hash_prefix, slug)

    if redirect_url:
        return RedirectResponse(url=redirect_url, status_code=301)

    if html is None:
        return HTMLResponse(status_code=404, content="Not Found")

    return HTMLResponse(content=html)
