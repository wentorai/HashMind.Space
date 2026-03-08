from typing import Optional
from elasticsearch import AsyncElasticsearch

from app.config import settings

_es_client: Optional[AsyncElasticsearch] = None


async def get_es() -> AsyncElasticsearch:
    global _es_client
    if _es_client is None:
        _es_client = AsyncElasticsearch(
            [settings.es_url],
            basic_auth=(settings.ES_USER, settings.ES_PASSWORD) if settings.ES_PASSWORD else None,
            verify_certs=settings.ES_VERIFY_CERTS,
        )
    return _es_client


async def close_es() -> None:
    global _es_client
    if _es_client is not None:
        await _es_client.close()
        _es_client = None
