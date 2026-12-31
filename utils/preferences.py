"""
用户长期偏好记忆: 跨会话记住同行人、预算、忌口、节奏等信息。

三条链路:
1. 显式设置: 聊天页「我的偏好」面板 -> GET/PUT/DELETE /preferences
2. 对话中自动保存: 智能体调用 remember_preference 工具(用户 id 由 utils.user_context 提供)
3. 自动套用: main.py 在每轮对话开头把偏好格式化成 system 文本注入(见 format_for_prompt)

存储: chat_history 的 user_preferences 表(user_id, pref_key, pref_value, updated_at)。
键被限定在 PREF_FIELDS 白名单内, 值截断到 MAX_VALUE_LEN, 空值表示删除该偏好。
"""
from utils import chat_history

# 允许保存的偏好项: key -> 中文标签/说明(既用于前端表单, 也用于工具参数说明)
PREF_FIELDS = {
    "companions": ("同行人", "如：带父母、带 5 岁孩子、情侣两人"),
    "budget": ("预算", "如：人均 1500 元、总共 3000 元以内"),
    "diet": ("口味与忌口", "如：不吃辣、不吃香菜、不能吃海鲜"),
    "interests": ("兴趣偏好", "如：喜欢自然山水、历史文化、拍照出片"),
    "pace": ("行程节奏", "如：慢节奏、不早起、每天最多 2 个景点"),
    "departure": ("出发地", "如：广州、南宁"),
    "notes": ("其他备注", "如：带婴儿车、需要无障碍通道"),
}

MAX_VALUE_LEN = 120


def _clean(value) -> str:
    text = str(value or "").replace("\x00", "").replace("\r", " ").replace("\n", " ").strip()
    return text[:MAX_VALUE_LEN]


def list_preferences(user_id: int) -> list[dict]:
    """返回某用户已保存的偏好(按 PREF_FIELDS 顺序)"""
    conn = chat_history._connect()
    try:
        rows = conn.execute(
            "SELECT pref_key, pref_value, updated_at FROM user_preferences WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    got = {r["pref_key"]: r for r in rows}
    out = []
    for key, (label, hint) in PREF_FIELDS.items():
        row = got.get(key)
        if row:
            out.append({
                "key": key,
                "label": label,
                "hint": hint,
                "value": row["pref_value"],
                "updatedAt": row["updated_at"],
            })
    return out


def preference_map(user_id: int) -> dict[str, str]:
    return {p["key"]: p["value"] for p in list_preferences(user_id)}


def set_preferences(user_id: int, values: dict) -> list[dict]:
    """
    合并保存偏好: values 里出现的 key 才更新; 值为空串表示删除该项。
    未知 key 抛 ValueError(接口转 400, 工具层转成给模型的提示)。
    """
    if not isinstance(values, dict):
        raise ValueError("偏好内容格式不正确")
    unknown = [k for k in values if k not in PREF_FIELDS]
    if unknown:
        raise ValueError(f"未知的偏好项：{'、'.join(str(k) for k in unknown)}")
    now = chat_history._now()
    conn = chat_history._connect()
    try:
        with conn:
            for key, raw in values.items():
                value = _clean(raw)
                if not value:
                    conn.execute(
                        "DELETE FROM user_preferences WHERE user_id = ? AND pref_key = ?",
                        (user_id, key),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO user_preferences (user_id, pref_key, pref_value, updated_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(user_id, pref_key) DO UPDATE SET
                            pref_value = excluded.pref_value,
                            updated_at = excluded.updated_at
                        """,
                        (user_id, key, value, now),
                    )
    finally:
        conn.close()
    return list_preferences(user_id)


def clear_preferences(user_id: int) -> int:
    """一键清空: 返回删除条数"""
    conn = chat_history._connect()
    try:
        with conn:
            cur = conn.execute("DELETE FROM user_preferences WHERE user_id = ?", (user_id,))
        return cur.rowcount
    finally:
        conn.close()


def format_for_prompt(user_id: int) -> str:
    """
    注入对话的 system 文本; 没有偏好时返回空串(不占 token)。
    明确标注「长期偏好、非本轮对话」, 防止模型把偏好当成本次用户刚说的话。
    """
    prefs = list_preferences(user_id)
    if not prefs:
        return ""
    lines = ["【用户长期偏好】（用户在「我的偏好」中保存或此前对话中让你记住的信息，不是本轮刚说的；推荐与排行程时默认遵守，与本轮明确要求冲突时以本轮为准）"]
    for p in prefs:
        lines.append(f"- {p['label']}：{p['value']}")
    return "\n".join(lines)
