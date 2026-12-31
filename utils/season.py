"""
季节推荐: 把「今天几号」和柳州的花季、节庆、时令物产连起来。

数据在 config/season_calendar.yml（按 mtime 自动重载）, 支持两类日期:
- 每年重复窗口 "MM-DD" ~ "MM-DD"（允许跨年, 如 11-01 ~ 02-20 金桔季）
- 特定年度日期 "YYYY-MM-DD" ~ "YYYY-MM-DD"（过期后不再提示「即将开始」）

对外:
- get_season(on=None, days=30) -> dict   当季进行中 + 未来 N 天即将开始 + 季节出行提示
- render_text(report, limit) -> str      给模型/接口用的紧凑文本
- season_of(month) -> str                月份转季节
"""
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from utils.logger_handler import logger
from utils.path_tool import get_abs_path

CALENDAR_PATH = get_abs_path("config/season_calendar.yml")
WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

SEASON_TIPS = {
    "春": "3-4 月洋紫荆花季与三月三叠加，天气多雨、早晚偏凉，带伞和薄外套，住宿提前订。",
    "夏": "6-8 月湿热多雨，山区景区可能因汛期临时关闭，出行前查看天气与景区公告，戏水注意安全。",
    "秋": "9-11 月气候舒适，是水上狂欢节、多耶节、奇石节与金桔季的集中期，适合安排县域游。",
    "冬": "12-2 月湿冷，适合室内博物馆、温泉与嗦粉；春节前后有龙王出游、坡会等民俗活动。",
}

_cache = {"key": None, "data": None}


def _load() -> dict:
    try:
        mtime = Path(CALENDAR_PATH).stat().st_mtime
    except OSError as e:
        logger.warning(f"[season]日历不可读: {e}")
        return {"updated_at": "", "source_note": "", "items": []}
    key = (str(CALENDAR_PATH), mtime)
    if _cache["key"] == key:
        return _cache["data"]
    try:
        data = yaml.safe_load(Path(CALENDAR_PATH).read_text(encoding="utf-8")) or {}
    except Exception as e:
        logger.warning(f"[season]日历解析失败: {e}")
        data = {}
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        items = []
    data["items"] = [it for it in items if isinstance(it, dict) and it.get("name") and it.get("start") and it.get("end")]
    _cache["key"] = key
    _cache["data"] = data
    return data


def season_of(month: int) -> str:
    if month in (3, 4, 5):
        return "春"
    if month in (6, 7, 8):
        return "夏"
    if month in (9, 10, 11):
        return "秋"
    return "冬"


def _parse_date(text: str) -> date | None:
    s = str(text or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def _parse_md(text: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", str(text or "").strip())
    if not m:
        return None
    month, day = int(m.group(1)), int(m.group(2))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return month, day


def _is_specific(item: dict) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(item.get("start") or "")))


def date_range_text(item: dict) -> str:
    """把日期区间说成人话: 按年重复的加「每年」, 标 approximate 的补「以当年公告为准」"""
    approx = "（大致时段，以当年公告为准）" if item.get("approximate") else ""
    if _is_specific(item):
        return f"{item['start']} 至 {item['end']}{approx}"
    return f"每年 {item['start']} 至 {item['end']}{approx}"


def _windows_for(item: dict, ref: date, today: date, days: int):
    """
    计算该条目可能与 [today, today+days] 相交的区间列表。
    返回 [(start_date, end_date, kind)]，kind 为 "specific" 或 "recurring"。
    对按年重复的窗口, 取 ref 年及前后各一年展开, 确保跨年窗口不漏。
    """
    if _is_specific(item):
        s = _parse_date(item["start"])
        e = _parse_date(item["end"])
        if not s or not e or e < s:
            return []
        return [(s, e, "specific")]

    sm = _parse_md(item["start"])
    em = _parse_md(item["end"])
    if not sm or not em:
        return []
    out = []
    for year in (ref.year - 1, ref.year, ref.year + 1):
        try:
            s = date(year, *sm)
            e = date(year, *em)
            # 跨年窗口: 结束月日在开始之前, 则结束落在下一年
            if (em[0], em[1]) < (sm[0], sm[1]) or e < s:
                e = date(year + 1, *em)
        except ValueError:
            continue
        out.append((s, e, "recurring"))
    return out


def _decorate(item: dict) -> dict:
    return {
        "id": item.get("id") or "",
        "name": item.get("name") or "",
        "category": item.get("category") or "",
        "location": item.get("location") or "",
        "summary": item.get("summary") or "",
        "tip": item.get("tip") or "",
        "source": item.get("source") or "",
        "approximate": bool(item.get("approximate")),
        "dateRange": date_range_text(item),
    }


def item_status(item: dict, on: date, days: int = 30) -> dict | None:
    """
    计算单条在 on 当天的状态:
    - 进行中: {"status": "active", "daysLeft": 距结束天数, "endDate": "YYYY-MM-DD"}
    - 即将开始: {"status": "upcoming", "startsIn": 距开始天数, "startDate": "YYYY-MM-DD"}
    - 不在范围内: None
    """
    horizon = on + timedelta(days=days)
    best = None
    for s, e, _kind in _windows_for(item, on, on, days):
        if s <= on <= e:
            cand = {"status": "active", "daysLeft": (e - on).days, "endDate": e.strftime("%Y-%m-%d")}
            if best is None or cand["daysLeft"] < best["daysLeft"]:
                best = cand
            continue
        if on < s <= horizon:
            cand = {"status": "upcoming", "startsIn": (s - on).days, "startDate": s.strftime("%Y-%m-%d")}
            if best is None or cand["startsIn"] < best.get("startsIn", 10 ** 6):
                best = cand
    return best


def get_season(on: date | None = None, days: int = 30) -> dict:
    """当季推荐主入口: on 为空取今天; days 为「即将开始」的提前看待天数"""
    on = on or date.today()
    days = max(1, min(int(days), 180))
    active, upcoming = [], []
    for item in _load()["items"]:
        st = item_status(item, on, days)
        if not st:
            continue
        row = _decorate(item)
        row.update(st)
        (active if st["status"] == "active" else upcoming).append(row)
    active.sort(key=lambda r: (r.get("daysLeft", 999), r["name"]))
    upcoming.sort(key=lambda r: (r.get("startsIn", 999), r["name"]))

    season = season_of(on.month)
    return {
        "date": on.strftime("%Y-%m-%d"),
        "weekday": WEEKDAYS[on.weekday()],
        "season": season,
        "seasonTip": SEASON_TIPS[season],
        "days": days,
        "active": active,
        "upcoming": upcoming,
        "updatedAt": _load().get("updated_at") or "",
    }


def render_text(report: dict, limit: int = 6) -> str:
    """给模型看的紧凑文本: 先讲当下在办什么, 再讲未来 N 天将开始什么"""
    lines = [
        f"【柳州当季参考】今天 {report['date']}（{report['weekday']}，{report['season']}季）",
        f"季节出行提示：{report['seasonTip']}",
    ]
    active = report.get("active") or []
    if active:
        lines.append(f"正在进行的活动/物产（{len(active)}）：")
        for i, r in enumerate(active[:limit], 1):
            tail = "今天最后一天" if r.get("daysLeft") == 0 else f"还有 {r.get('daysLeft', 0)} 天结束"
            lines.append(f"{i}. {r['name']}（{r['category']}｜{r['dateRange']}｜{tail}）")
            lines.append(f"   地点：{r['location']}；{r['summary']}")
            if r.get("tip"):
                lines.append(f"   贴士：{r['tip']}")
        if len(active) > limit:
            lines.append(f"   ……另有 {len(active) - limit} 项，可按类别询问。")
    else:
        lines.append("当前没有处于日期窗口内的花季/节庆/时令物产条目。")

    upcoming = report.get("upcoming") or []
    if upcoming:
        lines.append(f"未来 {report.get('days', 30)} 天内即将开始（{len(upcoming)}）：")
        for i, r in enumerate(upcoming[:limit], 1):
            lines.append(f"{i}. {r['name']}（{r['category']}｜{r['dateRange']}｜{r.get('startsIn', 0)} 天后开始）")
            lines.append(f"   地点：{r['location']}；{r['summary']}")
    lines.append("（节日具体日期以当年官方公告为准；票价与开放时间可再用 lookup_attraction 核对。）")
    return "\n".join(lines)


if __name__ == "__main__":
    print(render_text(get_season()))
