"""
反馈转内容补充任务: 把「资料缺口聚类」与「用户点踩聚类」变成可领取、可完成的后台任务。

流程:
1. generate_tasks(days) 从 chat_history.get_query_analytics().gaps 与
   chat_history.get_feedback_analytics().candidates / negative_clusters 生成任务
   - 去重键 task_key = 归一化代表提问前 32 字; 已有任务只更新次数/示例/原因/最近出现时间
   - 同一问题同时来自缺口与点踩 -> source = mixed
2. 后台领取(claim) -> 进行中(claimed) -> 完成(complete, 填备注) / 重新打开(reopen) / 忽略(drop)
3. 完成后由运营在 data/ 新增或修改文档 -> 知识库页入库 -> 补评测题

状态: open 待处理 / claimed 进行中 / done 已完成 / dropped 已忽略
"""
import json

from utils import chat_history
from utils.analytics import normalize

SOURCE_LABELS = {"gap": "资料缺口", "feedback": "用户点踩", "mixed": "缺口+点踩"}
STATUS_LABELS = {"open": "待处理", "claimed": "进行中", "done": "已完成", "dropped": "已忽略"}
PRIORITY_LABELS = {"high": "高", "normal": "普通"}

# 点踩原因 -> 补充建议(告诉运营先动哪个文件)
_REASON_HINTS = {
    "信息有误": "先核对 data/ 对应文档与 data/attractions.json，更正错误口径并注明更新时间",
    "信息过时": "更新 data/attractions.json 的开放时间/票价/电话与 updated_at，再补充对应文档",
    "资料里没有答案": "在 data/ 新增或补充该主题文档，入库后在 tests/golden_set.json 加一道评测题",
    "没回答我的问题": "检查资料是否答非所问，补充直接相关的内容并调整提示词",
    "表达混乱/太啰嗦": "属于表达问题，无需补资料，记录后调整提示词或回答结构",
}


def _now() -> str:
    return chat_history._now()


def _key(question: str) -> str:
    return normalize(question)[:32]


def _loads(raw, default):
    if not raw:
        return default
    try:
        val = json.loads(raw)
    except Exception:
        return default
    return val if isinstance(val, type(default)) else default


def _suggest(topics: list[str], reasons: list[str], source: str) -> str:
    parts: list[str] = []
    for r in reasons:
        hint = _REASON_HINTS.get(r)
        if hint and hint not in parts:
            parts.append(hint)
    if topics:
        parts.append(f"围绕「{topics[0]}」补充官方资料（开放时间/票价/预约/交通/玩法），写完到知识库页入库")
    elif source in ("gap", "mixed"):
        parts.append("按用户原话补充相应主题的资料，写入 data/ 后在知识库页入库")
    return "；".join(parts) if parts else "核对是否属于资料缺失，必要时补充 data/ 文档"


def _row_to_task(row) -> dict:
    return {
        "id": row["id"],
        "taskKey": row["task_key"],
        "title": row["title"],
        "topic": row["topic"] or "",
        "source": row["source"],
        "sourceLabel": SOURCE_LABELS.get(row["source"], row["source"]),
        "status": row["status"],
        "statusLabel": STATUS_LABELS.get(row["status"], row["status"]),
        "priority": row["priority"],
        "priorityLabel": PRIORITY_LABELS.get(row["priority"], row["priority"]),
        "question": row["question"] or "",
        "examples": _loads(row["examples"], []),
        "count": row["count"],
        "reasons": _loads(row["reasons"], []),
        "suggestedSource": row["suggested_source"] or "",
        "assignee": row["assignee"] or "",
        "note": row["note"] or "",
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "lastSeen": row["last_seen"] or "",
    }


def _collect_candidates(days: int) -> list[dict]:
    """从缺口聚类与点踩候选里整理出待建/待更新任务清单(两个数据源本身已按 days 窗口取数)"""
    out: dict[str, dict] = {}

    analytics = chat_history.get_query_analytics(days=days) or {}
    for g in analytics.get("gaps") or []:
        q = (g.get("question") or "").strip()
        if not q:
            continue
        key = _key(q)
        if not key:
            continue
        item = out.setdefault(key, {
            "key": key, "question": q, "count": 0, "strict": 0,
            "examples": [], "topics": [], "reasons": [], "comments": [],
            "sources": set(), "lastSeen": "",
        })
        item["count"] = max(item["count"], int(g.get("count") or 1))
        item["strict"] = max(item["strict"], int(g.get("strict_count") or 0))
        for e in g.get("examples") or []:
            if e and e not in item["examples"] and e != q:
                item["examples"].append(e)
        for t in g.get("topics") or []:
            if t and t not in item["topics"]:
                item["topics"].append(t)
        item["sources"].add("gap")
        item["lastSeen"] = max(item["lastSeen"], g.get("last_seen") or "")

    fb = chat_history.get_feedback_analytics(days=days) or {}
    cluster_by_q = {c.get("question"): c for c in (fb.get("negative_clusters") or []) if c.get("question")}
    for c in fb.get("candidates") or []:
        q = (c.get("question") or "").strip()
        if not q:
            continue
        key = _key(q)
        if not key:
            continue
        cluster = cluster_by_q.get(q) or {}
        item = out.setdefault(key, {
            "key": key, "question": q, "count": 0, "strict": 0,
            "examples": [], "topics": [], "reasons": [], "comments": [],
            "sources": set(), "lastSeen": "",
        })
        item["count"] = max(item["count"], int(cluster.get("count") or 1))
        item["strict"] = max(item["strict"], int(cluster.get("strict_count") or 0))
        for e in cluster.get("examples") or []:
            if e and e not in item["examples"] and e != q:
                item["examples"].append(e)
        for t in cluster.get("topics") or []:
            if t and t not in item["topics"]:
                item["topics"].append(t)
        for r in c.get("reasons") or []:
            if r and r not in item["reasons"]:
                item["reasons"].append(r)
        if c.get("comment") and c["comment"] not in item["comments"]:
            item["comments"].append(c["comment"])
        item["sources"].add("feedback")
        item["lastSeen"] = max(item["lastSeen"], c.get("createdAt") or "")

    return list(out.values())


def _title_for(item: dict) -> str:
    topic = item["topics"][0] if item["topics"] else ""
    q = item["question"]
    short = q if len(q) <= 22 else q[:22] + "…"
    return f"{topic}：{short}" if topic else short


def generate_tasks(days: int = 30) -> dict:
    """
    生成/更新补资料任务。幂等: 同一问题重复生成只累加计数与示例, 不重复插入。
    返回 {created, updated, total, summary}
    """
    days = max(1, min(int(days), 180))
    candidates = _collect_candidates(days)
    now = _now()
    created = updated = 0
    conn = chat_history._connect()
    try:
        with conn:
            for item in candidates:
                source = "mixed" if len(item["sources"]) > 1 else next(iter(item["sources"]))
                has_error_reason = any(r in ("信息有误", "信息过时", "资料里没有答案") for r in item["reasons"])
                high = (item["count"] >= 3 or item["strict"] >= 2 or has_error_reason)
                priority = "high" if high else "normal"
                topic = item["topics"][0] if item["topics"] else ""
                title = _title_for(item)
                suggested = _suggest(item["topics"], item["reasons"], source)
                last_seen = item["lastSeen"] or now
                existing = conn.execute("SELECT * FROM kb_tasks WHERE task_key = ?", (item["key"],)).fetchone()
                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO kb_tasks
                            (task_key, title, topic, source, status, priority, question, examples,
                             count, reasons, suggested_source, assignee, note, created_at, updated_at, last_seen)
                        VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, '', '', ?, ?, ?)
                        """,
                        (
                            item["key"], title, topic, source, priority, item["question"],
                            json.dumps(item["examples"][:5], ensure_ascii=False),
                            max(1, int(item["count"])),
                            json.dumps(item["reasons"], ensure_ascii=False),
                            suggested, now, now, last_seen,
                        ),
                    )
                    created += 1
                    continue

                # 已有任务: 计数取大、示例与原因合并; 已忽略/已完成的不改状态, 只补证据
                old_examples = _loads(existing["examples"], [])
                merged_examples = old_examples[:]
                for e in item["examples"]:
                    if e not in merged_examples and e != existing["question"]:
                        merged_examples.append(e)
                old_reasons = _loads(existing["reasons"], [])
                merged_reasons = old_reasons[:]
                for r in item["reasons"]:
                    if r not in merged_reasons:
                        merged_reasons.append(r)
                merged_sources = {existing["source"].replace("mixed", "gap")} if existing["source"] in ("gap", "feedback", "mixed") else set()
                if existing["source"] == "mixed":
                    merged_sources |= {"gap", "feedback"}
                merged_sources |= item["sources"]
                new_source = "mixed" if len(merged_sources) > 1 else next(iter(merged_sources))
                new_priority = "high" if existing["priority"] == "high" else priority
                new_count = max(int(existing["count"] or 1), int(item["count"] or 1))
                conn.execute(
                    """
                    UPDATE kb_tasks SET
                        title = ?, topic = ?, source = ?, priority = ?, question = ?,
                        examples = ?, count = ?, reasons = ?, suggested_source = ?,
                        updated_at = ?, last_seen = ?
                    WHERE id = ?
                    """,
                    (
                        existing["title"] or title, existing["topic"] or topic, new_source, new_priority,
                        existing["question"] or item["question"],
                        json.dumps(merged_examples[:5], ensure_ascii=False), new_count,
                        json.dumps(merged_reasons, ensure_ascii=False),
                        existing["suggested_source"] or suggested, now,
                        max(existing["last_seen"] or "", last_seen), existing["id"],
                    ),
                )
                updated += 1
    finally:
        conn.close()
    return {"created": created, "updated": updated, "total": created + updated, "summary": summary()}


def list_tasks(status: str | None = None, keyword: str = "") -> list[dict]:
    """任务列表: 待处理/进行中排前, 高优先级与次数多的排前; status 过滤与关键词过滤在 Python 侧做"""
    conn = chat_history._connect()
    try:
        rows = conn.execute("SELECT * FROM kb_tasks").fetchall()
    finally:
        conn.close()
    tasks = [_row_to_task(r) for r in rows]
    if status and status in STATUS_LABELS:
        tasks = [t for t in tasks if t["status"] == status]
    kw = (keyword or "").strip().lower()
    if kw:
        tasks = [t for t in tasks if kw in (t["title"] + t["question"] + t["topic"] + t["suggestedSource"]).lower()]
    order = {"open": 0, "claimed": 1, "done": 2, "dropped": 3}
    tasks.sort(key=lambda t: (order.get(t["status"], 9), 0 if t["priority"] == "high" else 1, -t["count"], t["title"]))
    return tasks


def summary() -> dict:
    conn = chat_history._connect()
    try:
        rows = conn.execute("SELECT status, COUNT(*) AS n FROM kb_tasks GROUP BY status").fetchall()
    finally:
        conn.close()
    out = {s: 0 for s in STATUS_LABELS}
    for r in rows:
        if r["status"] in out:
            out[r["status"]] = r["n"]
    out["total"] = sum(out.values())
    return out


def get_task(task_id: int) -> dict | None:
    conn = chat_history._connect()
    try:
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
    finally:
        conn.close()
    return _row_to_task(row) if row else None


def claim_task(task_id: int, assignee: str = "") -> dict | None:
    """领取任务: 待处理 -> 进行中; 已完成/已忽略的不允许领取(抛 ValueError)"""
    conn = chat_history._connect()
    try:
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return None
        if row["status"] in ("done", "dropped"):
            raise ValueError(f"任务{STATUS_LABELS[row['status']]}，不能领取")
        with conn:
            conn.execute(
                "UPDATE kb_tasks SET status = 'claimed', assignee = ?, updated_at = ? WHERE id = ?",
                ((assignee or row["assignee"] or "管理员").strip()[:40], _now(), task_id),
            )
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_task(row)
    finally:
        conn.close()


def complete_task(task_id: int, note: str = "") -> dict | None:
    """标记完成: 可填备注(补了哪个文档/改了哪条数据); 完成不删除, 留给后续追溯"""
    conn = chat_history._connect()
    try:
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return None
        merged_note = (note or "").strip()[:500] or (row["note"] or "")
        with conn:
            conn.execute(
                "UPDATE kb_tasks SET status = 'done', note = ?, updated_at = ? WHERE id = ?",
                (merged_note, _now(), task_id),
            )
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_task(row)
    finally:
        conn.close()


def reopen_task(task_id: int) -> dict | None:
    """重新打开: 已完成/已忽略/进行中 -> 待处理(保留备注)"""
    conn = chat_history._connect()
    try:
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return None
        with conn:
            conn.execute(
                "UPDATE kb_tasks SET status = 'open', assignee = '', updated_at = ? WHERE id = ?",
                (_now(), task_id),
            )
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_task(row)
    finally:
        conn.close()


def drop_task(task_id: int) -> dict | None:
    """忽略任务: 不成立/无需补资料(如纯表达问题)"""
    conn = chat_history._connect()
    try:
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return None
        with conn:
            conn.execute(
                "UPDATE kb_tasks SET status = 'dropped', updated_at = ? WHERE id = ?",
                (_now(), task_id),
            )
        row = conn.execute("SELECT * FROM kb_tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_task(row)
    finally:
        conn.close()


def delete_task(task_id: int) -> bool:
    conn = chat_history._connect()
    try:
        with conn:
            cur = conn.execute("DELETE FROM kb_tasks WHERE id = ?", (task_id,))
        return cur.rowcount > 0
    finally:
        conn.close()
