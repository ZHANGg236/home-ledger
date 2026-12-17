"""轻量 Agent 后台任务：单进程内定时扫描 + 周一复盘提醒。

SQLite 部署本来就只有 1 个 worker，所以不需要 Celery；多副本前应先迁 PostgreSQL。
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone

from ..config import AGENT_SCHEDULER_ENABLED, AGENT_SCHEDULER_INTERVAL_HOURS
from ..db import db
from . import dashboard, reminders


def _family_context(conn, family_id: int) -> dict | None:
    members = conn.execute(
        """SELECT u.id, u.name, u.avatar_color, fm.role, fm.default_visibility
           FROM family_members fm JOIN users u ON u.id = fm.user_id
           WHERE fm.family_id = ? ORDER BY fm.id""",
        (family_id,),
    ).fetchall()
    if not members:
        return None
    family = conn.execute("SELECT * FROM families WHERE id = ?", (family_id,)).fetchone()
    owner = members[0]
    return {
        "family_id": family_id,
        "family_name": family["name"] if family else "",
        "user": {"id": owner["id"], "name": owner["name"]},
        "members": [dict(row) for row in members],
        "role": owner["role"],
    }


def _weekly_review(conn, family: dict) -> None:
    today = date.today()
    if today.weekday() != 0:
        return
    summary = dashboard.get_dashboard(conn, family=family)
    budget = summary["budget"]
    body = (
        f"上周账本已汇总：本月支出 ¥{summary['totals']['expense_cents'] / 100:,.0f}，"
        f"结余 ¥{summary['totals']['balance_cents'] / 100:,.0f}。"
    )
    if budget["budget_cents"]:
        body += f"预算使用 {budget['pct']}%。"
    body += "点开 Agent 做一次 5 分钟复盘。"
    year, week, _ = today.isocalendar()
    reminders._insert(
        conn,
        family_id=family["family_id"],
        user_id=None,
        type_="insight",
        title="本周财务复盘已生成",
        body=body,
        dedup_key=f"weekly_review:{family['family_id']}:{year}-W{week:02d}",
        severity="normal",
        action_url="/ask",
        meta={"agent": "weekly_review", "week": f"{year}-W{week:02d}"},
    )


def tick() -> dict:
    scanned = 0
    reviews = 0
    with db() as conn:
        families = conn.execute("SELECT id FROM families").fetchall()
        for row in families:
            family_id = row["id"]
            try:
                reminders.scan_all(conn, family_id=family_id, user_id=None)
                scanned += 1
                family = _family_context(conn, family_id)
                if family:
                    before = conn.total_changes
                    _weekly_review(conn, family)
                    if conn.total_changes > before:
                        reviews += 1
            except Exception:
                continue
    return {"families": scanned, "weekly_reviews": reviews, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


async def scheduler_loop(stop: asyncio.Event) -> None:
    if not AGENT_SCHEDULER_ENABLED:
        return
    await asyncio.sleep(20)
    interval = max(AGENT_SCHEDULER_INTERVAL_HOURS, 1) * 3600
    while not stop.is_set():
        try:
            await asyncio.to_thread(tick)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
