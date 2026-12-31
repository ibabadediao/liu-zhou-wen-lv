"""
聊天历史处理类:基于 SQLite 的对话持久化存储
- sessions 表: 存储会话(一次完整对话), 标题默认取首条用户消息截断生成
- messages 表: 存储会话内的每条消息(role: user / assistant)
"""
import os
import sqlite3
from datetime import datetime, timedelta

from utils.config_handler import agent_config
from utils.path_tool import get_abs_path
from utils.logger_handler import logger

# 会话默认标题, 首条用户消息写入后会自动替换
DEFAULT_TITLE = "新对话"

# 聊天历史数据库的绝对路径, 配置缺失时使用默认路径兜底
DB_PATH = get_abs_path(agent_config.get("chat_db_path", "data/chat_history.db"))


def _connect() -> sqlite3.Connection:
    """
    创建数据库连接, 每次操作独立连接, 避免 Streamlit 多线程共享连接的问题
    同时开启 WAL 模式 + busy_timeout, 缓解多用户并发写时的 database is locked
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row   # 查询结果可以用列名访问
    conn.execute("PRAGMA journal_mode=WAL")        # 读写不互斥, 提升并发
    conn.execute("PRAGMA busy_timeout=5000")       # 锁等待 5s, 而非立即报错
    conn.execute("PRAGMA synchronous=NORMAL")      # WAL 下兼顾性能与安全
    conn.execute("PRAGMA foreign_keys=ON")         # 会话删除时级联删除消息
    return conn


def _init_db():
    """初始化数据库表结构, 模块导入时调用"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    conn = _connect()
    try:
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    title      TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL,
                    role       TEXT NOT NULL,
                    content    TEXT NOT NULL,
                    files_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
            """)

            # 旧库迁移: 会话增加归属用户列; 存量数据保持 NULL, 即"无主会话"不再对外展示
            columns = [row["name"] for row in conn.execute("PRAGMA table_info(sessions)")]
            if "user_id" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN user_id INTEGER")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)"
            )

            # 旧库迁移: 消息表增加 files_json 列, 用于持久化上传文件的元信息(刷新后恢复图片预览)
            msg_columns = [row["name"] for row in conn.execute("PRAGMA table_info(messages)")]
            if "files_json" not in msg_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN files_json TEXT")
                logger.info("[chat_history]messages 表已迁移: 新增 files_json 列")

            # 旧库迁移: 消息表增加 process 列, 用于持久化思考过程(前端折叠展示, 刷新后仍可见)
            if "process" not in msg_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN process TEXT")
                logger.info("[chat_history]messages 表已迁移: 新增 process 列")

            # 行程卡片: 结构与对话正文分离存储, 前端按卡片渲染, 并支持导出与分享
            conn.execute("""
                CREATE TABLE IF NOT EXISTS itineraries (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id  INTEGER,
                    user_id     INTEGER,
                    title       TEXT NOT NULL,
                    days_json   TEXT NOT NULL,
                    tips        TEXT,
                    share_token TEXT UNIQUE,
                    created_at  TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_itineraries_session ON itineraries(session_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_itineraries_token ON itineraries(share_token)"
            )

            # 问询埋点: 每轮用户提问一行, 供"问询热力图 + 资料缺口分析"使用
            # message_id 关联用户消息, UNIQUE 让实时写入与历史回填天然去重
            # gap_level: 0 正常 / 1 疑似缺口(回答自认资料不足) / 2 确定缺口(检索完全落空)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS query_logs (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id    INTEGER UNIQUE,
                    session_id    INTEGER,
                    user_id       INTEGER,
                    query         TEXT NOT NULL,
                    intent        TEXT,
                    gap_level     INTEGER DEFAULT 0,
                    tools         TEXT,
                    answer_len    INTEGER DEFAULT 0,
                    has_itinerary INTEGER DEFAULT 0,
                    latency_ms    INTEGER DEFAULT 0,
                    created_at    TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_query_logs_created ON query_logs(created_at)"
            )
            # 旧库迁移: 早期版本用 no_hit(0/1) 记录缺口, 统一改成逐级 gap_level
            ql_columns = [row["name"] for row in conn.execute("PRAGMA table_info(query_logs)")]
            if "gap_level" not in ql_columns:
                conn.execute("ALTER TABLE query_logs ADD COLUMN gap_level INTEGER DEFAULT 0")
                if "no_hit" in ql_columns:
                    conn.execute("UPDATE query_logs SET gap_level = 2 WHERE no_hit = 1")
                logger.info("[chat_history]query_logs 表已迁移: 新增 gap_level 列")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_query_logs_gap ON query_logs(gap_level)"
            )

            # 答案反馈: 用户对某条助手回答的显式评价(赞/踩 + 原因)
            # 与 query_logs 的区别: 那是系统侧推断的缺口信号, 这是用户亲手指认的,
            # 可信度更高, 可直接沉淀成 RAG 评测集样本。
            # UNIQUE(message_id, user_id) 让"改主意后重新提交"变成覆盖而不是叠加。
            conn.execute("""
                CREATE TABLE IF NOT EXISTS message_feedback (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id INTEGER NOT NULL,
                    session_id INTEGER,
                    user_id    INTEGER NOT NULL,
                    rating     INTEGER NOT NULL,
                    reasons    TEXT,
                    comment    TEXT,
                    query      TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(message_id, user_id),
                    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_feedback_created ON message_feedback(created_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_feedback_rating ON message_feedback(rating)"
            )

            # 用户长期偏好: 跨会话记住同行人/预算/忌口等(由用户手动设置或 AI 通过 remember_preference 工具保存),
            # 每次对话前置进 system 消息; 键限定见 utils.preferences.PREF_FIELDS
            conn.execute("""
                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id    INTEGER NOT NULL,
                    pref_key   TEXT NOT NULL,
                    pref_value TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, pref_key)
                )
            """)

            # 资料补充任务: 由「资料缺口聚类」与「点踩聚类」生成的待补资料清单,
            # task_key 去重(重复生成只累加次数与示例), 状态 open/claimed/done/dropped
            conn.execute("""
                CREATE TABLE IF NOT EXISTS kb_tasks (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_key         TEXT NOT NULL UNIQUE,
                    title            TEXT NOT NULL,
                    topic            TEXT,
                    source           TEXT NOT NULL DEFAULT 'gap',
                    status           TEXT NOT NULL DEFAULT 'open',
                    priority         TEXT NOT NULL DEFAULT 'normal',
                    question         TEXT,
                    examples         TEXT,
                    count            INTEGER NOT NULL DEFAULT 1,
                    reasons          TEXT,
                    suggested_source TEXT,
                    assignee         TEXT,
                    note             TEXT,
                    created_at       TEXT NOT NULL,
                    updated_at       TEXT NOT NULL,
                    last_seen        TEXT
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kb_tasks_status ON kb_tasks(status)"
            )

            # 旧库迁移: 消息表增加 itinerary_id, 让助手消息直接关联它产出的行程卡片
            if "itinerary_id" not in msg_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN itinerary_id INTEGER")
                logger.info("[chat_history]messages 表已迁移: 新增 itinerary_id 列")

            # 旧库迁移: 助手消息增加 clarify_json, 持久化"向用户的追问卡片"(问题/选项/所属意图),
            # 刷新后仍可展示与作答; 所属意图用于把用户的简短回答路由回原智能体
            if "clarify_json" not in msg_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN clarify_json TEXT")
                logger.info("[chat_history]messages 表已迁移: 新增 clarify_json 列")

            # 旧库迁移: 用户消息记录 reply_to(回答的是哪条追问), 回答中断/刷新后仍能锁定原智能体重试;
            # 并按文本特征回填存量"（回答上面的问题）"用户消息, 让历史卡住的那轮也能重试
            if "reply_to" not in msg_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN reply_to INTEGER")
                conn.execute(
                    """
                    UPDATE messages SET reply_to = (
                        SELECT MAX(a.id) FROM messages a
                        WHERE a.session_id = messages.session_id
                          AND a.role = 'assistant'
                          AND a.clarify_json IS NOT NULL
                          AND a.id < messages.id
                    )
                    WHERE role = 'user' AND reply_to IS NULL
                      AND content LIKE '（回答上面的问题）%'
                    """
                )
                logger.info("[chat_history]messages 表已迁移: 新增 reply_to 列")

            # 旧库迁移: 行程表增加 updated_at, 用于区分"模型生成"与"用户改过"的版本
            it_columns = [row["name"] for row in conn.execute("PRAGMA table_info(itineraries)")]
            if "updated_at" not in it_columns:
                conn.execute("ALTER TABLE itineraries ADD COLUMN updated_at TEXT")
                logger.info("[chat_history]itineraries 表已迁移: 新增 updated_at 列")

            # 历史提问回填: 埋点上线前的提问也要进看板, 靠 message_id UNIQUE 保证幂等
            conn.execute("""
                INSERT OR IGNORE INTO query_logs
                    (message_id, session_id, user_id, query, intent, gap_level,
                     tools, answer_len, has_itinerary, latency_ms, created_at)
                SELECT m.id, m.session_id, s.user_id, m.content, NULL, 0,
                       NULL, 0, 0, 0, m.created_at
                FROM messages m JOIN sessions s ON s.id = m.session_id
                WHERE m.role = 'user'
            """)
    finally:
        conn.close()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def create_session(user_id: int | None = None, title: str = DEFAULT_TITLE) -> int:
    """
    创建一个新会话
    :param user_id: 归属用户ID, Web 端必传; None 表示本地调试(Streamlit)的无主会话
    :param title: 会话标题
    :return: 会话ID
    """
    conn = _connect()
    try:
        with conn:
            cursor = conn.execute(
                "INSERT INTO sessions(title, created_at, updated_at, user_id) VALUES (?, ?, ?, ?)",
                (title, _now(), _now(), user_id)
            )
        return cursor.lastrowid
    finally:
        conn.close()


def list_sessions(user_id: int | None = None) -> list[dict]:
    """
    查询指定用户的会话, 按最近更新时间倒序
    :param user_id: 用户ID; None 表示查询无主会话(仅本地调试用)
    :return: 会话列表 [{"id": xxx, "title": xxx, "updated_at": xxx}, ...]
    """
    conn = _connect()
    try:
        if user_id is None:
            rows = conn.execute(
                "SELECT id, title, updated_at FROM sessions WHERE user_id IS NULL ORDER BY updated_at DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, updated_at FROM sessions WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,)
            ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_session(session_id: int) -> dict | None:
    """
    查询会话元信息(含归属用户), 用于接口层校验越权访问
    :param session_id: 会话ID
    :return: {"id", "title", "user_id", ...} 或 None
    """
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, title, user_id, created_at, updated_at FROM sessions WHERE id = ?",
            (session_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_messages(session_id: int) -> list[dict]:
    """
    查询指定会话的全部消息, 按写入顺序返回
    助手消息若产出过行程卡片, 一并把行程数据带出(前端可直接渲染, 无需二次请求)
    :param session_id: 会话ID
    :return: 消息列表 [{"role": "user"|"assistant", "content": xxx, "uploadedFiles": [...], ...}, ...]
    """
    import json as _json
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT m.id, m.role, m.content, m.files_json, m.process, m.itinerary_id,
                   m.clarify_json, m.reply_to,
                   i.title AS it_title, i.days_json, i.tips AS it_tips,
                   i.share_token, i.created_at AS it_created, i.updated_at AS it_updated,
                   f.rating AS fb_rating, f.reasons AS fb_reasons, f.comment AS fb_comment
            FROM messages m
            LEFT JOIN itineraries i ON i.id = m.itinerary_id
            LEFT JOIN message_feedback f ON f.message_id = m.id
            WHERE m.session_id = ?
            ORDER BY m.id
            """,
            (session_id,)
        ).fetchall()
        result = []
        for row in rows:
            # id 让前端能把"这条回答"与反馈绑定; 没有它, 反馈按钮无从落库
            msg = {"id": row["id"], "role": row["role"], "content": row["content"]}
            if row["files_json"]:
                try:
                    msg["uploadedFiles"] = _json.loads(row["files_json"])
                except Exception:
                    pass
            if row["process"]:
                msg["process"] = row["process"]
            if row["clarify_json"]:
                try:
                    msg["clarify"] = _json.loads(row["clarify_json"])
                except Exception:
                    pass
            # 用户消息回答的是哪条追问: 刷新后聊天流结束在不完整状态时仍能带着它重试
            if row["reply_to"]:
                msg["replyTo"] = row["reply_to"]
            if row["itinerary_id"] and row["days_json"]:
                msg["itinerary"] = _row_to_itinerary(row)
            if row["fb_rating"]:
                msg["feedback"] = {
                    "rating": row["fb_rating"],
                    "reasons": _parse_reasons(row["fb_reasons"]),
                    "comment": row["fb_comment"] or "",
                }
            result.append(msg)
        return result
    finally:
        conn.close()


def _row_to_itinerary(row: sqlite3.Row) -> dict:
    """把联表查询的一行组装成前端可直接渲染的行程对象"""
    import json as _json
    try:
        days = _json.loads(row["days_json"] or "[]")
    except Exception:
        days = []
    return {
        "id": row["itinerary_id"],
        "title": row["it_title"],
        "days": days,
        "tips": row["it_tips"] or "",
        "shareToken": row["share_token"],
        "createdAt": row["it_created"],
        "updatedAt": row["it_updated"],
    }


def save_itinerary(session_id: int | None, user_id: int | None, title: str,
                   days: list, tips: str = "") -> dict:
    """
    保存一份结构化行程, 并生成不可枚举的分享令牌
    :return: {"id": 行程ID, "share_token": 分享令牌}
    """
    import json as _json
    import secrets

    token = secrets.token_urlsafe(12)
    now = _now()
    conn = _connect()
    try:
        with conn:
            cursor = conn.execute(
                "INSERT INTO itineraries(session_id, user_id, title, days_json, tips, "
                "share_token, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (session_id, user_id, title,
                 _json.dumps(days, ensure_ascii=False), tips, token, now, now)
            )
        return {"id": cursor.lastrowid, "share_token": token}
    finally:
        conn.close()


def update_itinerary(itinerary_id: int, user_id: int, *,
                     title: str | None = None,
                     days: list | None = None,
                     tips: str | None = None) -> dict | None:
    """
    用户手工修改行程(改标题/调整顺序/增删安排/改贴士)。
    只允许改自己的行程; 不属于该用户时返回 None, 由上层转 404, 避免探测他人行程。
    分享令牌保持不变, 已发出的分享链接继续有效。
    :return: 更新后的行程, 或 None(不存在/无权限)
    """
    import json as _json

    fields: list[str] = []
    values: list = []
    if title is not None:
        fields.append("title = ?")
        values.append(title)
    if days is not None:
        fields.append("days_json = ?")
        values.append(_json.dumps(days, ensure_ascii=False))
    if tips is not None:
        fields.append("tips = ?")
        values.append(tips)
    if not fields:
        return None

    fields.append("updated_at = ?")
    values.append(_now())
    values.extend([itinerary_id, user_id])

    conn = _connect()
    try:
        with conn:
            cursor = conn.execute(
                f"UPDATE itineraries SET {', '.join(fields)} WHERE id = ? AND user_id = ?",
                values
            )
        if cursor.rowcount == 0:
            return None
        return get_itinerary(itinerary_id)
    finally:
        conn.close()


def get_itinerary(itinerary_id: int) -> dict | None:
    """按 ID 查询行程(用于卡片详情/导出)"""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, session_id, user_id, title, days_json, tips, share_token, "
            "created_at, updated_at FROM itineraries WHERE id = ?",
            (itinerary_id,)
        ).fetchone()
        if not row:
            return None
        import json as _json
        try:
            days = _json.loads(row["days_json"] or "[]")
        except Exception:
            days = []
        return {
            "id": row["id"],
            "sessionId": row["session_id"],
            "userId": row["user_id"],
            "title": row["title"],
            "days": days,
            "tips": row["tips"] or "",
            "shareToken": row["share_token"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
    finally:
        conn.close()


def get_itinerary_by_token(token: str) -> dict | None:
    """按分享令牌查询行程, 供免登录分享页使用"""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id FROM itineraries WHERE share_token = ?", (token,)
        ).fetchone()
        return get_itinerary(row["id"]) if row else None
    finally:
        conn.close()


def _itinerary_brief(row: sqlite3.Row) -> dict:
    """
    把行程一行整理成列表页摘要(不返回完整 days, 避免列表响应过大):
    - dayCount / itemCount: 天数与条目总数
    - days: 每天 {day, theme, date, itemCount, titles(最多3条)}
    - preview: 跨天取前 4 个条目名, 供列表卡片一眼看出行程内容
    - _search: 内部检索串(标题/贴士/主题/日期/条目名), 输出前会移除
    """
    import json as _json

    try:
        days = _json.loads(row["days_json"] or "[]")
    except Exception:
        days = []

    days_brief: list[dict] = []
    preview: list[str] = []
    search_parts: list[str] = [row["title"] or "", row["tips"] or ""]
    item_count = 0
    for i, d in enumerate(days or []):
        if not isinstance(d, dict):
            continue
        items = [it for it in (d.get("items") or []) if isinstance(it, dict)]
        titles = [(it.get("title") or "").strip() for it in items]
        titles = [t for t in titles if t]
        item_count += len(titles)
        for t in titles:
            if len(preview) < 4:
                preview.append(t)
            search_parts.append(t)
        theme = (d.get("theme") or "").strip()
        date = (d.get("date") or "").strip()
        search_parts.extend([theme, date])
        days_brief.append({
            "day": d.get("day") or (i + 1),
            "theme": theme,
            "date": date,
            "itemCount": len(titles),
            "titles": titles[:3],
        })

    return {
        "id": row["id"],
        "sessionId": row["session_id"],
        "title": row["title"],
        "shareToken": row["share_token"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "dayCount": len(days_brief),
        "itemCount": item_count,
        "days": days_brief,
        "preview": preview,
        "_search": " ".join(search_parts).lower(),
    }


def list_itineraries(user_id: int, keyword: str = "") -> list[dict]:
    """
    查询某用户的全部行程(仅本人), 按最近修改倒序。
    不存在跨用户可见的可能: 查询条件带 user_id, 永不返回他人行程。
    :param keyword: 可选关键词, 在标题/主题/条目名/贴士中做不区分大小写匹配
    :return: 行程摘要列表(不含完整 days)
    """
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, session_id, title, days_json, tips, share_token, "
            "created_at, updated_at FROM itineraries WHERE user_id = ? "
            "ORDER BY COALESCE(updated_at, created_at) DESC, id DESC",
            (user_id,)
        ).fetchall()
    finally:
        conn.close()

    kw = (keyword or "").strip().lower()
    result: list[dict] = []
    for row in rows:
        brief = _itinerary_brief(row)
        search_text = brief.pop("_search")
        if kw and kw not in search_text:
            continue
        result.append(brief)
    return result


def delete_itinerary(itinerary_id: int, user_id: int) -> bool:
    """
    删除本人的一份行程。不存在或非本人返回 False(上层统一转 404, 不泄露他人行程是否存在)。
    删除后清空消息上的 itinerary_id 引用, 避免历史消息挂着悬空 ID。
    """
    conn = _connect()
    try:
        with conn:
            cursor = conn.execute(
                "DELETE FROM itineraries WHERE id = ? AND user_id = ?",
                (itinerary_id, user_id)
            )
            if cursor.rowcount:
                conn.execute(
                    "UPDATE messages SET itinerary_id = NULL WHERE itinerary_id = ?",
                    (itinerary_id,)
                )
        return cursor.rowcount > 0
    finally:
        conn.close()


def add_message(session_id: int, role: str, content: str, files_json: str | None = None,
                process: str | None = None, itinerary_id: int | None = None,
                clarify_json: str | None = None, reply_to: int | None = None):
    """
    向指定会话追加一条消息, 同时刷新会话的更新时间;
    若会话还是默认标题且写入的是用户消息, 则自动用消息内容生成会话标题
    :param session_id: 会话ID
    :param role: 角色, user 或 assistant
    :param content: 消息内容
    :param files_json: 上传文件元信息的 JSON 字符串(仅用户消息可能有)
    :param process: 思考过程文本(仅助手消息可能有, 前端折叠展示)
    :param itinerary_id: 该消息产出的行程卡片ID(仅助手消息可能有)
    :param clarify_json: 该消息发起的追问卡片 JSON(仅助手消息可能有)
    :param reply_to: 用户消息回答的追问消息ID(仅用户消息可能有)
    :return: 新消息的ID(供问询埋点关联本轮提问)
    """
    conn = _connect()
    try:
        with conn:
            cursor = conn.execute(
                "INSERT INTO messages(session_id, role, content, files_json, process, "
                "itinerary_id, clarify_json, reply_to, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (session_id, role, content, files_json, process, itinerary_id,
                 clarify_json, reply_to, _now())
            )

            # 首条用户消息自动生成会话标题
            if role == "user":
                row = conn.execute(
                    "SELECT title FROM sessions WHERE id = ?", (session_id,)
                ).fetchone()
                if row and row["title"] == DEFAULT_TITLE:
                    conn.execute(
                        "UPDATE sessions SET title = ? WHERE id = ?",
                        (content[:20], session_id)
                    )

            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (_now(), session_id)
            )
            return cursor.lastrowid
    finally:
        conn.close()


def delete_session(session_id: int):
    """
    删除指定会话及其全部消息
    :param session_id: 会话ID
    """
    conn = _connect()
    try:
        with conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        logger.info(f"[chat_history]会话{session_id}已删除")
    finally:
        conn.close()


def resolve_clarify_intent(message_id: int, session_id: int,
                           allowed_intents: set[str] | None = None) -> str | None:
    """
    校验用户回复的是一张"尚未被新助手回答覆盖"的最新追问, 是则返回追问所属意图(锁定原智能体)。

    只认最新一条助手追问: 若其后已经有新的助手回答, 说明会话早已向前走, 这里返回 None
    回退普通路由, 避免用户翻回旧卡片补交答案时被强行拉回旧智能体。
    但允许其后存在一条尚未得到回复的用户回答: 回答中断(网络超时/刷新)后重试时,
    该追问仍是最后一条助手消息, 需要继续锁定原意图, 不能因为用户消息已落库就失效。
    非本会话、非助手消息、没有追问/意图一律返回 None。
    """
    import json as _json

    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, session_id, role, clarify_json FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        if not row or row["session_id"] != session_id or row["role"] != "assistant":
            return None
        if not row["clarify_json"]:
            return None

        # 追问之后是否已有新的助手回答: 有则卡片已过期
        newer_assistant = conn.execute(
            "SELECT id FROM messages WHERE session_id = ? AND role = 'assistant' AND id > ? LIMIT 1",
            (session_id, message_id),
        ).fetchone()
        if newer_assistant:
            return None

        try:
            payload = _json.loads(row["clarify_json"])
        except Exception:
            return None
        intent = payload.get("intent") if isinstance(payload, dict) else None
        if not isinstance(intent, str) or not intent:
            return None
        if allowed_intents is not None and intent not in allowed_intents:
            return None
        return intent
    finally:
        conn.close()


def get_retryable_message(message_id: int, session_id: int) -> dict | None:
    """
    取一条可以"重新发送"的用户消息: 必须是本会话最后一条消息且角色为用户。
    只有其后没有任何助手回复(回答中断/超时)时才允许重试, 避免把已正常完成的提问重复发送。
    :return: {"id", "content", "reply_to"} 或 None
    """
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, session_id, role, content, reply_to FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        if not row or row["session_id"] != session_id or row["role"] != "user":
            return None
        latest = conn.execute(
            "SELECT id FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        if not latest or latest["id"] != message_id:
            return None
        return {"id": row["id"], "content": row["content"], "reply_to": row["reply_to"]}
    finally:
        conn.close()


def get_stats(days: int = 7) -> dict:
    """
    统计运营数据: 会话/消息总量, 活跃用户数, 近 N 天每日新增会话与消息
    仅统计有归属用户的数据(无主调试会话不计入)
    """
    conn = _connect()
    try:
        owned = "user_id IS NOT NULL"
        total_sessions = conn.execute(f"SELECT COUNT(*) FROM sessions WHERE {owned}").fetchone()[0]
        active_users = conn.execute(f"SELECT COUNT(DISTINCT user_id) FROM sessions WHERE {owned}").fetchone()[0]
        total_messages = conn.execute(
            f"SELECT COUNT(*) FROM messages WHERE session_id IN (SELECT id FROM sessions WHERE {owned})"
        ).fetchone()[0]

        since_date = (datetime.now() - timedelta(days=days - 1)).date()
        since = since_date.strftime("%Y-%m-%d")

        session_rows = conn.execute(
            f"SELECT substr(created_at, 1, 10) AS d, COUNT(*) AS c FROM sessions "
            f"WHERE {owned} AND substr(created_at, 1, 10) >= ? GROUP BY d",
            (since,),
        ).fetchall()
        message_rows = conn.execute(
            f"SELECT substr(created_at, 1, 10) AS d, COUNT(*) AS c FROM messages "
            f"WHERE session_id IN (SELECT id FROM sessions WHERE {owned}) "
            f"AND substr(created_at, 1, 10) >= ? GROUP BY d",
            (since,),
        ).fetchall()

        session_map = {row["d"]: row["c"] for row in session_rows}
        message_map = {row["d"]: row["c"] for row in message_rows}

        daily = []
        for i in range(days):
            day = (since_date + timedelta(days=i)).strftime("%Y-%m-%d")
            daily.append({
                "date": day,
                "sessions": session_map.get(day, 0),
                "messages": message_map.get(day, 0),
            })

        return {
            "total_sessions": total_sessions,
            "total_messages": total_messages,
            "active_users": active_users,
            "daily": daily,
        }
    finally:
        conn.close()


def log_query(message_id: int | None, session_id: int | None, user_id: int | None,
              query: str, intent: str | None = None, gap_level: int = 0,
              tools: list[str] | None = None, answer_len: int = 0,
              has_itinerary: bool = False, latency_ms: int = 0) -> None:
    """
    记录一轮提问的埋点。

    :param gap_level: 资料缺口程度
                      0 = 正常回答
                      1 = 疑似缺口(回答里自认"资料未包含/无法据此回答")
                      2 = 确定缺口(RAG 检索完全没有命中)
    :param tools: 本轮实际调用过的工具名
    同一 message_id 只保留首条: 重试/重复请求不会把同一个问题统计两次。
    """
    if not (query or "").strip():
        return
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO query_logs"
                "(message_id, session_id, user_id, query, intent, gap_level, tools, "
                " answer_len, has_itinerary, latency_ms, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (message_id, session_id, user_id, query.strip(), intent,
                 max(0, min(int(gap_level or 0), 2)), ",".join(tools or []),
                 int(answer_len or 0), 1 if has_itinerary else 0,
                 int(latency_ms or 0), _now())
            )
    except Exception as e:
        # 埋点失败绝不能影响对话本身
        logger.warning(f"[chat_history]问询埋点写入失败: {e}")
    finally:
        conn.close()


def get_query_analytics(days: int = 30) -> dict:
    """
    问询热力图 + 资料缺口分析。

    - top_questions: 高频提问(相似问法已聚类), 用来判断用户到底关心什么
    - gaps: 有缺口迹象的提问聚类, 就是"该补哪些资料"的清单
    - intents: 意图分布, 看各类需求占比

    缺口分两级: 确定(检索完全落空)与疑似(回答自认资料不足)。
    历史回填的行 intent 为空、gap_level=0, 只参与总数与聚类, 不会被误判成缺口。
    """
    from collections import Counter

    from utils.analytics import cluster_questions

    since_date = (datetime.now() - timedelta(days=days - 1)).date()
    since = since_date.strftime("%Y-%m-%d")

    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT query, intent, gap_level, latency_ms, created_at FROM query_logs "
            "WHERE substr(created_at, 1, 10) >= ? ORDER BY created_at DESC",
            (since,),
        ).fetchall()
    finally:
        conn.close()

    records = [dict(r) for r in rows]
    total = len(records)
    strict = sum(1 for r in records if r["gap_level"] >= 2)
    suspect = sum(1 for r in records if r["gap_level"] == 1)
    gap_total = strict + suspect
    latencies = [r["latency_ms"] for r in records if r["latency_ms"]]

    intent_counter = Counter(r["intent"] or "未采集" for r in records)
    intent_gap = Counter(r["intent"] or "未采集" for r in records if r["gap_level"] >= 1)

    daily_map = {r["created_at"][:10]: [0, 0] for r in records}
    for r in records:
        day = r["created_at"][:10]
        daily_map[day][0] += 1
        if r["gap_level"] >= 1:
            daily_map[day][1] += 1

    daily = []
    for i in range(days):
        day = (since_date + timedelta(days=i)).strftime("%Y-%m-%d")
        got = daily_map.get(day, [0, 0])
        daily.append({"date": day, "total": got[0], "gap": got[1]})

    return {
        "since": since,
        "days": days,
        "total": total,
        "gap_total": gap_total,
        "gap_strict": strict,
        "gap_suspect": suspect,
        "gap_rate": round(gap_total / total, 4) if total else 0.0,
        "avg_latency_ms": int(sum(latencies) / len(latencies)) if latencies else 0,
        "classified": sum(v for k, v in intent_counter.items() if k != "未采集"),
        "intents": [
            {"intent": k, "count": v, "gap_count": intent_gap.get(k, 0)}
            for k, v in intent_counter.most_common()
        ],
        "daily": daily,
        "top_questions": cluster_questions(records, limit=12),
        "gaps": cluster_questions([r for r in records if r["gap_level"] >= 1], limit=12),
    }


def _parse_reasons(raw: str | None) -> list[str]:
    """原因码存在 TEXT 列里(JSON 数组), 解析失败一律当空, 不让脏数据拖垮整条消息"""
    import json as _json

    if not raw:
        return []
    try:
        data = _json.loads(raw)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [c for c in data if isinstance(c, str)]


def save_feedback(message_id: int, user_id: int, rating: int,
                  reasons: list[str] | None = None, comment: str = "") -> dict | None:
    """
    保存/覆盖用户对某条回答的反馈。

    只允许评价自己的会话里、角色为 assistant 的消息: 不属于本人一律返回 None,
    由上层转 404, 避免通过 message_id 探测别人的对话。
    同一用户对同一条消息重复提交是覆盖(改主意), 不是新增。

    :return: {"messageId", "rating", "reasons", "comment"} 或 None
    """
    import json as _json

    conn = _connect()
    try:
        row = conn.execute(
            """
            SELECT m.id, m.session_id, m.role, s.user_id AS owner_id
            FROM messages m JOIN sessions s ON s.id = m.session_id
            WHERE m.id = ?
            """,
            (message_id,),
        ).fetchone()
        if not row or row["role"] != "assistant" or row["owner_id"] != user_id:
            return None

        # 反馈要能看懂"用户是在评价哪个问题", 所以把这条回答之前最近的一条用户消息一并存下,
        # 否则看板上只有一条孤零零的踩, 补资料的人不知道去补什么
        q = conn.execute(
            "SELECT content FROM messages WHERE session_id = ? AND role = 'user' AND id < ? "
            "ORDER BY id DESC LIMIT 1",
            (row["session_id"], message_id),
        ).fetchone()
        query = (q["content"] if q else "") or ""

        now = _now()
        with conn:
            conn.execute(
                """
                INSERT INTO message_feedback
                    (message_id, session_id, user_id, rating, reasons, comment, query, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(message_id, user_id) DO UPDATE SET
                    rating = excluded.rating,
                    reasons = excluded.reasons,
                    comment = excluded.comment,
                    updated_at = excluded.updated_at
                """,
                (message_id, row["session_id"], user_id, rating,
                 _json.dumps(reasons or [], ensure_ascii=False), comment, query, now, now),
            )
        return {
            "messageId": message_id,
            "rating": rating,
            "reasons": reasons or [],
            "comment": comment,
        }
    finally:
        conn.close()


def get_feedback_analytics(days: int = 30) -> dict:
    """
    答案反馈统计: 好评率、点踩原因分布、最近点踩清单、评测集候选。

    candidates 是"用户亲手指认答得不好"的提问(按问法去重), 可直接拿去补进
    tests/golden_set.json —— 比人工编题更贴近真实用户表达。
    """
    from collections import Counter

    from utils.analytics import cluster_questions, reason_labels

    since_date = (datetime.now() - timedelta(days=days - 1)).date()
    since = since_date.strftime("%Y-%m-%d")

    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT message_id, rating, reasons, comment, query, created_at "
            "FROM message_feedback WHERE substr(created_at, 1, 10) >= ? "
            "ORDER BY created_at DESC",
            (since,),
        ).fetchall()
    finally:
        conn.close()

    records = [dict(r) for r in rows]
    for r in records:
        r["reasons"] = _parse_reasons(r["reasons"])

    up = sum(1 for r in records if r["rating"] > 0)
    down = sum(1 for r in records if r["rating"] < 0)
    rated = up + down

    reason_counter = Counter()
    for r in records:
        if r["rating"] < 0:
            reason_counter.update(r["reasons"])
    # 没选原因也算一类: "只点了踩"，说明用户懒得解释，但问题确实存在
    silent = sum(1 for r in records if r["rating"] < 0 and not r["reasons"])

    daily_map = {r["created_at"][:10]: [0, 0] for r in records}
    for r in records:
        day = r["created_at"][:10]
        if r["rating"] > 0:
            daily_map[day][0] += 1
        else:
            daily_map[day][1] += 1

    daily = []
    for i in range(days):
        day = (since_date + timedelta(days=i)).strftime("%Y-%m-%d")
        got = daily_map.get(day, [0, 0])
        daily.append({"date": day, "up": got[0], "down": got[1]})

    # 评测集候选: 只取点踩的, 按问法去重(同一问题被踩多次只要一条样本)
    seen = set()
    candidates = []
    for r in records:
        if r["rating"] >= 0:
            continue
        key = (r["query"] or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        candidates.append({
            "question": key,
            "reasons": reason_labels(r["reasons"]),
            "comment": r["comment"] or "",
            "createdAt": r["created_at"],
        })

    negative_rows = [
        {"query": r["query"] or "", "gap_level": 2,
         "created_at": r["created_at"], "intent": None}
        for r in records if r["rating"] < 0
    ]

    recent = []
    for r in records[:20]:
        recent.append({
            "messageId": r["message_id"],
            "query": r["query"] or "",
            "rating": r["rating"],
            "reasons": r["reasons"],
            "reasonLabels": reason_labels(r["reasons"]),
            "comment": r["comment"] or "",
            "createdAt": r["created_at"],
        })

    return {
        "since": since,
        "days": days,
        "total": len(records),
        "up": up,
        "down": down,
        "rated": rated,
        "helpful_rate": round(up / rated, 4) if rated else 0.0,
        "reason_counts": [
            {"code": code, "label": (reason_labels([code]) or [code])[0], "count": count}
            for code, count in reason_counter.most_common()
        ],
        "silent_down": silent,
        "daily": daily,
        "recent": recent,
        "candidates": candidates[:50],
        "negative_clusters": cluster_questions(negative_rows, limit=12),
    }


def delete_user_sessions(user_id: int) -> int:
    """
    删除某用户的全部会话及其消息(删除用户时调用, 避免残留孤儿数据)
    :return: 删除的会话数
    """
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "DELETE FROM messages WHERE session_id IN (SELECT id FROM sessions WHERE user_id = ?)",
                (user_id,),
            )
            cursor = conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return cursor.rowcount
    finally:
        conn.close()


# 模块导入时初始化数据库
_init_db()

if __name__ == '__main__':
    # 简单自测
    sid = create_session()
    print("新会话ID:", sid)

    add_message(sid, "user", "柳州两日游怎么安排？这是一条很长的消息用来测试标题截断效果")
    add_message(sid, "assistant", "推荐第一天游市区百里柳江, 第二天去三江程阳八寨...")
    print("会话列表:", list_sessions())
    print("会话消息:", get_messages(sid))

    delete_session(sid)
    print("删除后会话列表:", list_sessions())
