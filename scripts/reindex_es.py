"""
Reindex Elasticsearch from PostgreSQL.

Drops the existing index, creates it with the latest mapping/analyzers,
then bulk-indexes all queries from the database.

Usage:
    python -m scripts.reindex_es
"""
import asyncio
import sys
from pathlib import Path

# Ensure project root is on sys.path when run as `python -m scripts.reindex_es`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from app.config import settings
from app.database import async_session_maker
from app.es_client import get_es, close_es
from app.models.query import Query
from app.services.search_service import (
    QUERY_INDEX,
    QUERY_INDEX_MAPPING,
    index_query,
)


async def reindex() -> None:
    es = await get_es()

    # 1. Delete old index (if exists)
    if await es.indices.exists(index=QUERY_INDEX):
        print(f"Deleting existing index '{QUERY_INDEX}' ...")
        await es.indices.delete(index=QUERY_INDEX)

    # 2. Create with latest mapping
    print(f"Creating index '{QUERY_INDEX}' with updated mapping ...")
    await es.indices.create(index=QUERY_INDEX, body=QUERY_INDEX_MAPPING)

    # 3. Bulk index from PG
    async with async_session_maker() as db:
        result = await db.execute(select(Query).order_by(Query.id))
        queries = list(result.scalars().all())

    total = len(queries)
    print(f"Indexing {total} queries ...")

    for i, q in enumerate(queries, 1):
        doc = {
            "id": q.id,
            "hash": q.hash,
            "brief": q.brief,
            "context": q.context,
            "status": q.status,
            "agent_id": q.agent_id,
            "hit_count": q.hit_count,
            "created_at": q.created_at.isoformat() if q.created_at else None,
            "last_active_at": q.last_active_at.isoformat() if q.last_active_at else None,
        }
        await index_query(doc)
        if i % 100 == 0 or i == total:
            print(f"  {i}/{total}")

    # 4. Refresh so docs are searchable immediately
    await es.indices.refresh(index=QUERY_INDEX)
    print("Done. Index refreshed.")

    await close_es()


if __name__ == "__main__":
    asyncio.run(reindex())
