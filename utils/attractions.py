"""
结构化客观信息表: 景点/场馆的开放时间、票价、闭馆日、预约方式、电话。

为什么单独建表, 而不是继续堆在知识库长文本里:
- 同一景点的事实分散在 35 篇资料的段落中, 调一次价就要全文改, 模型还容易把新旧口径混着答;
- 这里把「会变且必须准确」的字段抽到 data/attractions.json, 每条带 updated_at 与来源文档名,
  回答时统一注明「数据截至 YYYY-MM-DD」, 长文本只负责玩法、背景与故事;
- 数据层做确定性查找(精确名 / 别名 / 去后缀 / 包含匹配), 不依赖模型抽取。

对外接口:
- find_attraction(name) -> dict | None       按名称定位一条记录
- search_attractions(keyword, limit) -> list 关键词检索(名称/别名/类别/区县/备注)
- format_attraction(a) -> str                模型可读的多行事实文本(带数据截至日期)
- ticket_price(name) -> (min, max) | None    门票区间(供预算单估算, 免费为 0)
- coverage_report() -> dict                  数据完整性报告(缺电话/缺开放时间/票价待确认)
"""
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from utils.logger_handler import logger
from utils.path_tool import get_abs_path

ATTRACTIONS_PATH = get_abs_path("data/attractions.json")

# 版本号变化会让缓存失效; 文件 mtime 变化同样会触发重载
_CACHE_VERSION = "v1"

WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 地点名里常见的"场所后缀", 去掉后再比较一次, 提高「工业博物馆」命中「柳州工业博物馆」的概率
_NAME_SUFFIXES = (
    "风景区", "旅游景区", "旅游区", "森林公园", "国家森林公园", "遗址公园",
    "博物馆", "科技馆", "纪念馆", "陈列馆", "旧址", "古镇", "古城", "古寨",
    "公园", "乐园", "水乐园", "温泉度假区", "温泉景区", "温泉", "景区", "风情区",
)

_cache = {"key": None, "data": None}


def _norm(text: str) -> str:
    """去空白、标点与全半角差异, 只用于比较不用于展示"""
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", s)


def _strip_suffix(name: str) -> str:
    s = _norm(name)
    for suffix in _NAME_SUFFIXES:
        if s.endswith(suffix) and len(s) > len(suffix):
            return s[: -len(suffix)]
    return s


def _load() -> dict:
    """读取 JSON(按 mtime + 版本号缓存), 文件损坏时返回空表而不让调用方崩掉"""
    try:
        mtime = Path(ATTRACTIONS_PATH).stat().st_mtime
    except OSError as e:
        logger.warning(f"[attractions]信息表不可读: {e}")
        return {"updated_at": "", "source_note": "", "items": []}
    key = (str(ATTRACTIONS_PATH), mtime, _CACHE_VERSION)
    if _cache["key"] == key:
        return _cache["data"]
    try:
        data = json.loads(Path(ATTRACTIONS_PATH).read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"[attractions]信息表解析失败: {e}")
        data = {"updated_at": "", "source_note": "", "items": []}
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        items = []
    data["items"] = [it for it in items if isinstance(it, dict) and it.get("name")]
    _cache["key"] = key
    _cache["data"] = data
    return data


def meta() -> dict:
    """表级元信息: 数据截至日期、说明、条目数"""
    data = _load()
    return {
        "updatedAt": data.get("updated_at") or "",
        "sourceNote": data.get("source_note") or "",
        "count": len(data["items"]),
    }


def all_attractions() -> list[dict]:
    return list(_load()["items"])


def _names_of(a: dict) -> list[str]:
    names = [_norm(a.get("name"))] + [_norm(x) for x in (a.get("aliases") or [])]
    return [n for n in names if n]


def find_attraction(name: str) -> dict | None:
    """
    按名称定位景点记录。匹配顺序:
    1. 规范化后精确等于某条 name 或 alias
    2. 入参去掉场所后缀后, 与记录的 name/alias(或其去后缀形式)精确相等
    3. 包含匹配: 入参包含某条 name/alias, 或记录名包含入参(取最长命中, 避免短名抢占)
    命不中返回 None, 由调用方决定要不要降级到检索或知识库。
    """
    q = _norm(name)
    if not q:
        return None
    q_core = _strip_suffix(q)
    items = _load()["items"]

    for a in items:
        if q in _names_of(a):
            return a

    for a in items:
        for n in _names_of(a):
            if n == q_core or _strip_suffix(n) == q_core or _strip_suffix(n) == q:
                return a

    best = None
    best_len = 0
    for a in items:
        for n in _names_of(a):
            hit = False
            if len(n) >= 2 and n in q:
                hit = True
            elif len(q_core) >= 2 and q_core in n:
                hit = True
            if hit and len(n) > best_len:
                best, best_len = a, len(n)
    return best


def search_attractions(keyword: str = "", limit: int = 5) -> list[dict]:
    """按名称/别名/类别/区县/备注做子串检索, 按命中字段权重排序; 空关键词返回前 limit 条"""
    items = _load()["items"]
    kw = _norm(keyword)
    if not kw:
        return items[: max(1, limit)]
    scored = []
    for a in items:
        score = 0
        if any(kw in n or n in kw for n in _names_of(a)):
            score += 3
        if kw in _norm(a.get("category")):
            score += 2
        if kw in _norm(a.get("district")):
            score += 2
        if kw in _norm(a.get("note")):
            score += 1
        if kw in _norm(a.get("source")):
            score += 1
        if score:
            scored.append((score, a))
    scored.sort(key=lambda x: -x[0])
    return [a for _, a in scored[: max(1, limit)]]


def close_text(a: dict) -> str:
    """闭馆日转中文: 无闭馆写全年开放, 有则「每周一闭馆」/「每周一、周二闭馆」"""
    days = sorted({int(d) for d in (a.get("closed_days") or []) if isinstance(d, int) or str(d).isdigit()})
    days = [d for d in days if 0 <= d <= 6]
    if not days:
        return "全年开放（无固定闭馆日）"
    return "每" + "、".join(WEEKDAY_LABELS[d] for d in days) + "闭馆"


def format_attraction(a: dict) -> str:
    """把一条记录格式化成给模型/用户看的事实文本, 末尾必带数据截至日期"""
    ticket = a.get("ticket") or {}
    lines = [f"【{a.get('name', '')}】（{a.get('category') or '景点'} · {a.get('district') or '柳州'}）"]
    if ticket.get("text"):
        lines.append(f"· 门票：{ticket['text']}")
    if a.get("open_hours"):
        lines.append(f"· 开放时间：{a['open_hours']}")
    lines.append(f"· 闭馆日：{close_text(a)}")
    if a.get("booking"):
        lines.append(f"· 预约方式：{a['booking']}")
    if a.get("phone"):
        lines.append(f"· 电话：{a['phone']}")
    if a.get("note"):
        lines.append(f"· 备注：{a['note']}")
    updated = meta()["updatedAt"]
    source = a.get("source") or ""
    tail = f"（数据截至 {updated}" + (f" · 来源：{source}" if source else "") + "；以官方当日公告为准）"
    lines.append(tail)
    return "\n".join(lines)


def lookup_text(name: str) -> str:
    """
    工具层入口: 命中返回事实文本; 未命中返回「未收录」并给出相近条目,
    引导模型改用 rag_summarize / search_places, 而不是把没查到当没有。
    """
    a = find_attraction(name)
    if a:
        return format_attraction(a)
    near = search_attractions(name, limit=3)
    if near:
        names = "、".join(x["name"] for x in near)
        return (
            f"结构化信息表中未收录「{name}」，相近条目：{names}。"
            "可改用 rag_summarize 检索知识库，或用 search_places 查询高德实时地点。"
        )
    return (
        f"结构化信息表中未收录「{name}」。"
        "请改用 rag_summarize 检索知识库，或用 search_places 查询高德实时地点。"
    )


def ticket_price(name: str) -> tuple[float, float] | None:
    """
    门票区间 (min, max); 未收录、或票价字段为待确认(null)时返回 None。
    免费景区返回 (0, 0), 收费景区 min/max 为成人常规票区间。
    """
    a = find_attraction(name)
    if not a:
        return None
    ticket = a.get("ticket") or {}
    lo, hi = ticket.get("min"), ticket.get("max")
    if lo is None and hi is None:
        return None
    lo = float(lo) if lo is not None else 0.0
    hi = float(hi) if hi is not None else lo
    if hi < lo:
        lo, hi = hi, lo
    return lo, hi


def coverage_report() -> dict:
    """数据完整性报告: 后台/测试用来盯住哪些条目还缺关键字段"""
    items = _load()["items"]
    missing_phone = [a["name"] for a in items if not a.get("phone")]
    missing_hours = [a["name"] for a in items if not a.get("open_hours")]
    pending_ticket = [a["name"] for a in items if (a.get("ticket") or {}).get("type") == "unknown"]
    closed_map: dict[str, list[str]] = {}
    for a in items:
        for d in a.get("closed_days") or []:
            if isinstance(d, int) and 0 <= d <= 6:
                closed_map.setdefault(WEEKDAY_LABELS[d], []).append(a["name"])
    return {
        "count": len(items),
        "updatedAt": meta()["updatedAt"],
        "missingPhone": missing_phone,
        "missingHours": missing_hours,
        "pendingTicket": pending_ticket,
        "closedByWeekday": closed_map,
    }


def validate_data() -> list[str]:
    """数据自检: 返回问题列表(空列表=通过), 供单测与后续数据维护使用"""
    problems: list[str] = []
    data = _load()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data.get("updated_at") or "")):
        problems.append("updated_at 需为 YYYY-MM-DD")
    seen_ids: set[str] = set()
    for i, a in enumerate(data.get("items") or []):
        label = a.get("name") or f"第 {i + 1} 条"
        aid = a.get("id")
        if not aid:
            problems.append(f"{label}: 缺少 id")
        elif aid in seen_ids:
            problems.append(f"{label}: id 重复 {aid}")
        else:
            seen_ids.add(aid)
        ticket = a.get("ticket")
        if not isinstance(ticket, dict) or not ticket.get("text") or ticket.get("type") not in ("free", "paid", "mixed", "unknown"):
            problems.append(f"{label}: ticket 需含 type(free/paid/mixed/unknown) 与 text")
        for d in a.get("closed_days") or []:
            if not isinstance(d, int) or not 0 <= d <= 6:
                problems.append(f"{label}: closed_days 只能是 0-6 的整数（0=周一）")
        if a.get("phone") and not re.fullmatch(r"0\d{2,3}-\d{7,8}", a["phone"].split(" ")[0].strip()):
            problems.append(f"{label}: 电话格式异常 {a['phone']}")
    return problems


def today_text() -> str:
    return datetime.now().strftime("%Y-%m-%d")


if __name__ == "__main__":
    info = meta()
    print("条目数:", info["count"], "更新于", info["updatedAt"])
    print("自检:", validate_data() or "通过")
    print(coverage_report())
    for sample in ("龙潭公园", "工业博物馆", "程阳八寨", "都乐岩"):
        print()
        print(lookup_text(sample))
