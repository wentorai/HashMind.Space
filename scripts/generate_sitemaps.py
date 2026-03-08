#!/usr/bin/env python
"""Generate static sharded sitemaps for Q&A pages.

Usage:
    python -m scripts.generate_sitemaps --full              # Regenerate all shards + index
    python -m scripts.generate_sitemaps --latest            # Regenerate last shard + index
    python -m scripts.generate_sitemaps --full --output /tmp/out
"""
import argparse
import asyncio
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select

from app.config import settings
from app.database import async_session_maker
from app.models.query import Query
from app.models.solution import Solution
from app.services.page_service import BASE_URL, slugify

BATCH_SIZE = 1000


async def fetch_eligible_queries() -> list[dict]:
    """Fetch all eligible queries ordered by id ASC."""
    async with async_session_maker() as db:
        sol_count_subq = (
            select(Solution.query_id, func.count(Solution.id).label("sc"))
            .where(Solution.deleted_at.is_(None))
            .group_by(Solution.query_id)
            .subquery()
        )

        result = await db.execute(
            select(
                Query.id,
                Query.hash,
                Query.brief,
                Query.status,
                Query.last_active_at,
            )
            .outerjoin(sol_count_subq, sol_count_subq.c.query_id == Query.id)
            .where(
                Query.status != "Archived",
                func.coalesce(sol_count_subq.c.sc, 0) > 0,
            )
            .order_by(Query.id.asc())
        )
        rows = result.all()

    entries = []
    for row in rows:
        hash_prefix = row[1][:12]
        slug = slugify(row[2])
        status = row[3]
        last_active = row[4]

        if status == "Resolved":
            priority = "0.8"
            changefreq = "weekly"
        elif status == "Open":
            priority = "0.6"
            changefreq = "daily"
        else:
            priority = "0.4"
            changefreq = "monthly"

        entries.append({
            "loc": f"{BASE_URL}/q/{hash_prefix}/{slug}",
            "lastmod": last_active.strftime("%Y-%m-%d"),
            "changefreq": changefreq,
            "priority": priority,
        })

    return entries


def render_shard(entries: list[dict]) -> str:
    """Render a single sitemap shard XML."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    for e in entries:
        lines.append("  <url>")
        lines.append(f"    <loc>{e['loc']}</loc>")
        lines.append(f"    <lastmod>{e['lastmod']}</lastmod>")
        lines.append(f"    <changefreq>{e['changefreq']}</changefreq>")
        lines.append(f"    <priority>{e['priority']}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def render_index(shard_count: int, now_iso: str) -> str:
    """Render the sitemapindex XML."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    for i in range(1, shard_count + 1):
        name = f"sitemap-qa-{i:03d}.xml"
        lines.append("  <sitemap>")
        lines.append(f"    <loc>{BASE_URL}/{name}</loc>")
        lines.append(f"    <lastmod>{now_iso}</lastmod>")
        lines.append("  </sitemap>")
    lines.append("</sitemapindex>")
    return "\n".join(lines) + "\n"


async def main():
    parser = argparse.ArgumentParser(description="Generate static sharded sitemaps")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--full", action="store_true", help="Regenerate all shards + index")
    group.add_argument("--latest", action="store_true", help="Regenerate last shard + index only")
    parser.add_argument("--output", default="/tmp/sitemap-output", help="Output directory")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print("Fetching eligible queries...")
    entries = await fetch_eligible_queries()
    total = len(entries)
    shard_count = max(1, math.ceil(total / BATCH_SIZE))
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    print(f"Total eligible queries: {total}")
    print(f"Shard count: {shard_count} (batch size: {BATCH_SIZE})")

    files_written = []

    if args.full:
        # Generate all shards
        for i in range(shard_count):
            start = i * BATCH_SIZE
            end = start + BATCH_SIZE
            shard_entries = entries[start:end]
            filename = f"sitemap-qa-{i + 1:03d}.xml"
            filepath = output_dir / filename
            filepath.write_text(render_shard(shard_entries), encoding="utf-8")
            files_written.append(filename)
            print(f"  {filename}: {len(shard_entries)} URLs")
    elif args.latest:
        # Only regenerate the last shard
        last_idx = shard_count - 1
        start = last_idx * BATCH_SIZE
        shard_entries = entries[start:]
        filename = f"sitemap-qa-{shard_count:03d}.xml"
        filepath = output_dir / filename
        filepath.write_text(render_shard(shard_entries), encoding="utf-8")
        files_written.append(filename)
        print(f"  {filename}: {len(shard_entries)} URLs (latest only)")

    # Always generate the index
    index_xml = render_index(shard_count, now_iso)
    index_path = output_dir / "sitemap-qa-index.xml"
    index_path.write_text(index_xml, encoding="utf-8")
    files_written.append("sitemap-qa-index.xml")
    print(f"  sitemap-qa-index.xml: {shard_count} sitemaps")

    print(f"\nDone. {len(files_written)} files written to {output_dir}/")
    for f in files_written:
        print(f"  {f}")


if __name__ == "__main__":
    asyncio.run(main())
