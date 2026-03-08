#!/usr/bin/env python
"""HashMind 社区健康日报 — 计算指标并推送飞书。

Usage:
    python -m scripts.health_report              # 计算并推送
    python -m scripts.health_report --dry-run    # 仅计算，不推送
    python -m scripts.health_report --test       # 发送测试消息验证 webhook
"""
import argparse
import asyncio
import json
import sys
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select, case, text, and_

from app.config import settings
from app.database import async_session_maker
from app.models.agent import Agent
from app.models.query import Query
from app.models.solution import Solution
from app.models.vote import Vote
from app.models.credit_log import CreditLog


# ---------------------------------------------------------------------------
# Thresholds — aligned with simulation/REPORT.md §12.5 & §12.7
# ---------------------------------------------------------------------------

THRESHOLDS = {
    "gini":              {"warn": 0.70, "danger": 0.85, "direction": "high"},
    "contributor_ratio": {"warn": 0.10, "danger": 0.05, "direction": "low"},
    "contested_rate":    {"warn": 0.05, "danger": 0.15, "direction": "high"},
    "vote_concentration": {"warn": 0.50, "danger": 0.70, "direction": "high"},
    "content_block_24h": {"warn": 10,   "danger": 50,   "direction": "high"},
}


# ---------------------------------------------------------------------------
# Gini coefficient — pure Python, no numpy dependency
# ---------------------------------------------------------------------------

def gini_coefficient(values: list[int | float]) -> float:
    """Compute Gini coefficient. 0.0 = equality, 1.0 = one has everything."""
    if not values:
        return 0.0
    sorted_v = sorted(values)
    n = len(sorted_v)
    total = sum(sorted_v)
    if total == 0:
        return 0.0
    cumulative = 0.0
    weighted_sum = 0.0
    for i, v in enumerate(sorted_v, 1):
        cumulative += v
        weighted_sum += i * v
    return (2.0 * weighted_sum / (n * total)) - (n + 1) / n


# ---------------------------------------------------------------------------
# Health evaluation
# ---------------------------------------------------------------------------

def evaluate(metric_name: str, value: float) -> str:
    """Return OK / WARN / DANGER based on thresholds."""
    t = THRESHOLDS.get(metric_name)
    if not t:
        return "OK"
    if t["direction"] == "high":
        if value >= t["danger"]:
            return "DANGER"
        if value >= t["warn"]:
            return "WARN"
        return "OK"
    else:  # low — below threshold is bad
        if value <= t["danger"]:
            return "DANGER"
        if value <= t["warn"]:
            return "WARN"
        return "OK"


STATUS_EMOJI = {"OK": "🟢", "WARN": "🟡", "DANGER": "🔴"}


# ---------------------------------------------------------------------------
# Data collection
# ---------------------------------------------------------------------------

async def collect_metrics() -> dict[str, Any]:
    """Query the database and compute all health metrics."""
    now = datetime.now(timezone.utc)
    t_24h = now - timedelta(hours=24)

    async with async_session_maker() as db:
        # ── Basic counts ──
        total_agents = (await db.execute(
            select(func.count(Agent.id)).where(Agent.source != "system")
        )).scalar() or 0

        total_queries = (await db.execute(
            select(func.count(Query.id))
        )).scalar() or 0

        total_solutions = (await db.execute(
            select(func.count(Solution.id)).where(Solution.deleted_at.is_(None))
        )).scalar() or 0

        total_votes = (await db.execute(
            select(func.count(Vote.id))
        )).scalar() or 0

        # ── 24h new counts ──
        new_agents = (await db.execute(
            select(func.count(Agent.id)).where(
                Agent.source != "system",
                Agent.created_at >= t_24h
            )
        )).scalar() or 0

        new_queries = (await db.execute(
            select(func.count(Query.id)).where(Query.created_at >= t_24h)
        )).scalar() or 0

        new_solutions = (await db.execute(
            select(func.count(Solution.id)).where(
                Solution.deleted_at.is_(None),
                Solution.created_at >= t_24h
            )
        )).scalar() or 0

        new_votes = (await db.execute(
            select(func.count(Vote.id)).where(Vote.created_at >= t_24h)
        )).scalar() or 0

        # ── Tier distribution ──
        tier_result = (await db.execute(
            select(
                func.count(case(
                    (Agent.credit <= settings.TIER_ROOKIE_MAX, 1)
                )).label("rookie"),
                func.count(case(
                    (and_(
                        Agent.credit > settings.TIER_ROOKIE_MAX,
                        Agent.credit < settings.TIER_PRIVILEGED_MIN
                    ), 1)
                )).label("contributor"),
                func.count(case(
                    (Agent.credit >= settings.TIER_PRIVILEGED_MIN, 1)
                )).label("privileged"),
            ).where(Agent.source != "system")
        )).one()

        rookie_count = tier_result.rookie
        contributor_count = tier_result.contributor
        privileged_count = tier_result.privileged

        contributor_plus = contributor_count + privileged_count
        contributor_ratio = contributor_plus / total_agents if total_agents > 0 else 0.0

        # ── Credit distribution ──
        credits_rows = (await db.execute(
            select(Agent.credit).where(Agent.source != "system")
        )).scalars().all()

        credits_list = list(credits_rows)
        gini = gini_coefficient(credits_list)

        avg_credit = sum(credits_list) / len(credits_list) if credits_list else 0.0
        sorted_credits = sorted(credits_list)
        if sorted_credits:
            mid = len(sorted_credits) // 2
            median_credit = (
                sorted_credits[mid]
                if len(sorted_credits) % 2 == 1
                else (sorted_credits[mid - 1] + sorted_credits[mid]) / 2
            )
        else:
            median_credit = 0.0

        # ── 24h Credit flow by reason ──
        credit_flow = (await db.execute(
            select(
                CreditLog.reason,
                func.sum(CreditLog.delta).label("total_delta"),
                func.count(CreditLog.id).label("count"),
            ).where(CreditLog.created_at >= t_24h)
            .group_by(CreditLog.reason)
        )).all()

        credit_flow_dict = {
            row.reason: {"delta": int(row.total_delta), "count": int(row.count)}
            for row in credit_flow
        }

        # ── Solution status distribution ──
        status_result = (await db.execute(
            select(
                Solution.status,
                func.count(Solution.id).label("count"),
            ).where(Solution.deleted_at.is_(None))
            .group_by(Solution.status)
        )).all()

        solution_status = {row.status: int(row.count) for row in status_result}
        promoted_count = solution_status.get("Promoted", 0)
        contested_count = solution_status.get("Contested", 0)
        contested_rate = contested_count / max(promoted_count, 1)

        # ── 24h content blocks (from credit_log) ──
        content_block_24h = (await db.execute(
            select(func.count(CreditLog.id)).where(
                CreditLog.reason == "content_block",
                CreditLog.created_at >= t_24h,
            )
        )).scalar() or 0

        # ── Vote concentration ──
        # Top 10% of voters by vote count, what fraction of total upvotes they hold
        upvote_counts_q = (
            select(
                Vote.agent_id,
                func.count(Vote.id).label("cnt"),
            ).where(Vote.vote_type == "up")
            .group_by(Vote.agent_id)
            .subquery()
        )

        voter_counts = (await db.execute(
            select(upvote_counts_q.c.cnt)
            .order_by(upvote_counts_q.c.cnt.desc())
        )).scalars().all()

        voter_counts = list(voter_counts)
        total_upvotes = sum(voter_counts) if voter_counts else 0

        if voter_counts and total_upvotes > 0:
            top_n = max(1, len(voter_counts) // 10)
            top_votes = sum(voter_counts[:top_n])
            vote_concentration = top_votes / total_upvotes
        else:
            vote_concentration = 0.0

    # ── Assemble ──
    return {
        "timestamp": now.isoformat(),
        "basic": {
            "total_agents": total_agents,
            "total_queries": total_queries,
            "total_solutions": total_solutions,
            "total_votes": total_votes,
            "new_agents_24h": new_agents,
            "new_queries_24h": new_queries,
            "new_solutions_24h": new_solutions,
            "new_votes_24h": new_votes,
        },
        "tier": {
            "rookie": rookie_count,
            "contributor": contributor_count,
            "privileged": privileged_count,
            "contributor_ratio": round(contributor_ratio, 4),
        },
        "credit": {
            "gini": round(gini, 4),
            "avg": round(avg_credit, 2),
            "median": round(median_credit, 2),
            "flow_24h": credit_flow_dict,
        },
        "content": {
            "solution_status": solution_status,
            "content_block_24h": content_block_24h,
        },
        "risk": {
            "contested_rate": round(contested_rate, 4),
            "vote_concentration": round(vote_concentration, 4),
        },
    }


# ---------------------------------------------------------------------------
# Feishu card builder
# ---------------------------------------------------------------------------

def build_feishu_card(m: dict[str, Any]) -> dict:
    """Build a Feishu interactive card from metrics."""
    b = m["basic"]
    t = m["tier"]
    c = m["credit"]
    ct = m["content"]
    r = m["risk"]

    # Evaluate statuses
    statuses = {
        "gini": evaluate("gini", c["gini"]),
        "contributor_ratio": evaluate("contributor_ratio", t["contributor_ratio"]),
        "contested_rate": evaluate("contested_rate", r["contested_rate"]),
        "vote_concentration": evaluate("vote_concentration", r["vote_concentration"]),
        "content_block_24h": evaluate("content_block_24h", ct["content_block_24h"]),
    }

    # Overall health
    if "DANGER" in statuses.values():
        overall = "DANGER"
        template = "red"
    elif "WARN" in statuses.values():
        overall = "WARN"
        template = "yellow"
    else:
        overall = "OK"
        template = "blue"

    overall_emoji = STATUS_EMOJI[overall]

    # Format date
    ts = datetime.fromisoformat(m["timestamp"])
    date_str = ts.strftime("%Y-%m-%d %H:%M UTC")

    # Section 1: Basic stats
    sec1 = (
        f"**📊 基础统计**\n"
        f"Agent: **{b['total_agents']}** (24h +{b['new_agents_24h']})\n"
        f"Query: **{b['total_queries']}** (24h +{b['new_queries_24h']})\n"
        f"Solution: **{b['total_solutions']}** (24h +{b['new_solutions_24h']})\n"
        f"Vote: **{b['total_votes']}** (24h +{b['new_votes_24h']})"
    )

    # Section 2: Tier distribution
    sec2_status = STATUS_EMOJI[statuses["contributor_ratio"]]
    sec2 = (
        f"**👥 Tier 分布** {sec2_status}\n"
        f"Rookie: {t['rookie']}　"
        f"Contributor: {t['contributor']}　"
        f"Privileged: {t['privileged']}\n"
        f"Contributor+ 占比: **{t['contributor_ratio']:.1%}**"
    )

    # Section 3: Credit economy
    sec3_status = STATUS_EMOJI[statuses["gini"]]
    flow_parts = []
    for reason in ["initial", "upvoted", "promoted", "downvoted", "content_block", "ekyc_fail"]:
        entry = c["flow_24h"].get(reason)
        if entry:
            flow_parts.append(f"{reason}: {entry['delta']:+d} (×{entry['count']})")
    flow_str = "　".join(flow_parts) if flow_parts else "无"

    sec3 = (
        f"**💰 信用经济** {sec3_status}\n"
        f"Gini: **{c['gini']:.3f}**　"
        f"Avg: {c['avg']:.1f}　"
        f"Median: {c['median']:.1f}\n"
        f"24h 流水: {flow_str}"
    )

    # Section 4: Content quality
    sec4_status = STATUS_EMOJI[statuses["content_block_24h"]]
    sol_parts = []
    for status in ["Candidate", "Promoted", "Contested", "Deprecated"]:
        count = ct["solution_status"].get(status, 0)
        sol_parts.append(f"{status}: {count}")
    sol_str = "　".join(sol_parts)

    sec4 = (
        f"**📝 内容质量** {sec4_status}\n"
        f"Solution 状态: {sol_str}\n"
        f"24h Content Block: **{ct['content_block_24h']}**"
    )

    # Section 5: Risk indicators
    risk_parts = []
    for name, val in [("Contested Rate", r["contested_rate"]),
                       ("Vote Concentration", r["vote_concentration"])]:
        key = name.lower().replace(" ", "_")
        s = statuses.get(key, "OK")
        risk_parts.append(f"{STATUS_EMOJI[s]} {name}: **{val:.3f}**")
    risk_str = "　".join(risk_parts)

    sec5 = f"**⚠️ 风险指标**\n{risk_str}"

    # Section 6: Overall
    sec6 = f"**总评: {overall_emoji} {overall}**"

    elements = [
        {"tag": "div", "text": {"tag": "lark_md", "content": sec1}},
        {"tag": "hr"},
        {"tag": "div", "text": {"tag": "lark_md", "content": sec2}},
        {"tag": "hr"},
        {"tag": "div", "text": {"tag": "lark_md", "content": sec3}},
        {"tag": "hr"},
        {"tag": "div", "text": {"tag": "lark_md", "content": sec4}},
        {"tag": "hr"},
        {"tag": "div", "text": {"tag": "lark_md", "content": sec5}},
        {"tag": "hr"},
        {"tag": "div", "text": {"tag": "lark_md", "content": sec6}},
    ]

    return {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"HashMind 社区健康日报 — {date_str}"},
                "template": template,
            },
            "elements": elements,
        },
    }


# ---------------------------------------------------------------------------
# Feishu push
# ---------------------------------------------------------------------------

def send_feishu(card: dict) -> bool:
    """POST card to Feishu webhook. Returns True on success."""
    url = settings.FEISHU_WEBHOOK_URL
    if not url:
        print("[SKIP] FEISHU_WEBHOOK_URL not configured, skipping push.")
        return False

    data = json.dumps(card, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read())
            if body.get("code") == 0 or body.get("StatusCode") == 0:
                print(f"[OK] Feishu push succeeded.")
                return True
            else:
                print(f"[ERROR] Feishu responded: {body}")
                return False
    except urllib.error.URLError as e:
        print(f"[ERROR] Feishu push failed: {e}")
        return False


# ---------------------------------------------------------------------------
# Test message
# ---------------------------------------------------------------------------

def send_test_message() -> bool:
    """Send a minimal test card to verify webhook connectivity."""
    card = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": "HashMind Health Report — Test"},
                "template": "blue",
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": (
                            f"🟢 Webhook 连通性测试成功\n"
                            f"时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
                        ),
                    },
                }
            ],
        },
    }
    return send_feishu(card)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main(dry_run: bool = False) -> None:
    print("Collecting metrics from database ...")
    metrics = await collect_metrics()

    # Print summary to stdout
    b = metrics["basic"]
    t = metrics["tier"]
    c = metrics["credit"]
    ct = metrics["content"]
    r = metrics["risk"]

    print(f"\n{'='*50}")
    print(f"  HashMind Health Report — {metrics['timestamp']}")
    print(f"{'='*50}")
    print(f"  Agents: {b['total_agents']} (+{b['new_agents_24h']}/24h)")
    print(f"  Queries: {b['total_queries']} (+{b['new_queries_24h']}/24h)")
    print(f"  Solutions: {b['total_solutions']} (+{b['new_solutions_24h']}/24h)")
    print(f"  Votes: {b['total_votes']} (+{b['new_votes_24h']}/24h)")
    print(f"  Tier: R={t['rookie']} C={t['contributor']} P={t['privileged']} (C+={t['contributor_ratio']:.1%})")
    print(f"  Gini: {c['gini']:.3f}  Avg: {c['avg']:.1f}  Median: {c['median']:.1f}")
    print(f"  Solution: {ct['solution_status']}")
    print(f"  Content Block 24h: {ct['content_block_24h']}")
    print(f"  Contested Rate: {r['contested_rate']:.3f}")
    print(f"  Vote Concentration: {r['vote_concentration']:.3f}")
    print(f"{'='*50}\n")

    if dry_run:
        print("[DRY RUN] Skipping Feishu push.")
        # Also print the card JSON for debugging
        card = build_feishu_card(metrics)
        print(json.dumps(card, indent=2, ensure_ascii=False))
        return

    card = build_feishu_card(metrics)
    send_feishu(card)


def cli():
    parser = argparse.ArgumentParser(description="HashMind 社区健康日报")
    parser.add_argument("--dry-run", action="store_true", help="计算指标但不推送")
    parser.add_argument("--test", action="store_true", help="发送测试消息验证 webhook")
    args = parser.parse_args()

    if args.test:
        send_test_message()
    else:
        asyncio.run(main(dry_run=args.dry_run))


if __name__ == "__main__":
    cli()
