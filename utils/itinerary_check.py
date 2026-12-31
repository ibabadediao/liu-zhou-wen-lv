"""
行程可行性检查: 纯规则、不调用外部接口、结果确定可测

检查项(均为"提示", 不阻止保存/分享):
1. 闭馆日冲突(警告): 行程写了具体日期, 当天安排了该星期闭馆的场馆(博物馆/科技馆等)
2. 行程偏满(警告): 一天安排过多, 或一天游览点(景点/体验)过多
3. 午餐空缺(警告): 上午到下午都有带时间的安排, 中间没有午餐安排
4. 远郊混排(警告): 三江/融水/融安/鹿寨等远郊景点与多个其他安排在同一个天, 往返车程紧张
5. 闭馆提醒(提示): 含周一闭馆场馆但当天没写日期, 提醒安排时避开闭馆日

规则表(闭馆日/远郊里程)与知识库 04/06/20/25/26/27/29/30 篇一致, 更新资料时同步改这里。
"""
import re
from datetime import date as _date, datetime

# (展示名, 别名, 闭馆星期集合)  weekday: 周一=0 ... 周日=6
CLOSURE_RULES = (
    ("柳州博物馆", ("柳州博物馆",), {0}),
    ("柳侯祠", ("柳侯祠",), {0}),
    ("柳州工业博物馆", ("工业博物馆",), {0}),
    ("白莲洞洞穴科学博物馆", ("白莲洞",), {0}),
    ("柳州奇石馆", ("奇石馆",), {0}),
    ("柳州科技馆", ("柳州科技馆", "科技馆"), {0, 1}),
    ("成团会议旧址", ("成团会议旧址", "成团镇灵江村"), {0}),
    ("柳城武工队活动旧址", ("武工队活动旧址", "古砦仫佬族乡"), {0}),
)

# (远郊片区, 识别关键词, 距市区约公里) —— 用于识别"远郊 + 多个其他安排"混排在同一天
FAR_RULES = (
    ("三江", ("三江", "程阳八寨", "程阳", "丹洲", "布央", "月也", "坐妹", "岜团", "独峒"), 190),
    ("融水", ("融水", "雨卜", "龙女沟", "双龙沟", "老君洞", "贝江", "梦呜苗寨"), 110),
    ("融安", ("融安", "石门仙湖", "骑楼"), 110),
    ("鹿寨", ("鹿寨", "香桥", "中渡"), 70),
)

# 一天游览点(景点/体验)达到该数量即提醒
MAX_SIGHTS_PER_DAY = 4
# 一天总安排达到该数量即提醒
MAX_ITEMS_PER_DAY = 7
# 午餐时间窗
LUNCH_START = 11 * 60
LUNCH_END = 14 * 60 + 30

_TIME_RE = re.compile(r"^\s*(上午|早上|中午|下午|晚上|傍晚)?\s*(\d{1,2})\s*[:：]\s*(\d{2})")


def _parse_date(value) -> _date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_hm(text) -> int | None:
    """
    解析条目时间为"当天分钟数"; 支持 09:00 / 9:30 / 下午2:00; 解析不了(如"上午")返回 None
    """
    m = _TIME_RE.match(str(text or ""))
    if not m:
        return None
    prefix, hour, minute = m.group(1), int(m.group(2)), int(m.group(3))
    if prefix in ("下午", "晚上", "傍晚") and hour < 12:
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def _match_closure(title: str) -> tuple[str, set[int]] | None:
    """条目标题是否命中闭馆规则; 多条命中时取别名最长(更具体)的那条"""
    best = None
    best_len = 0
    for name, aliases, closed in CLOSURE_RULES:
        for alias in aliases:
            if alias in title and len(alias) > best_len:
                best = (name, closed)
                best_len = len(alias)
    return best


def _match_far(title: str) -> tuple[str, int] | None:
    for label, keywords, km in FAR_RULES:
        if any(k in title for k in keywords):
            return label, km
    return None


def _warn(code: str, level: str, day: int | None, title: str, message: str) -> dict:
    return {"code": code, "level": level, "day": day or 0, "title": title, "message": message}


def check_itinerary(itinerary: dict) -> dict:
    """
    对一份行程做可行性检查
    :return: {"ok": bool, "warnings": [{code, level, day, title, message}], "summary": str}
             level=warn 表示确定的冲突/风险; level=info 为一般提醒; day=0 表示整体问题
    """
    warnings: list[dict] = []
    undated_closure: list[tuple[int, list[str]]] = []   # (天序号, [场馆名]) 未写日期的闭馆提醒

    for di, day in enumerate(itinerary.get("days") or []):
        if not isinstance(day, dict):
            continue
        day_no = day.get("day") or (di + 1)
        items = [it for it in (day.get("items") or []) if isinstance(it, dict)]
        items = [it for it in items if str(it.get("title") or "").strip()]
        if not items:
            continue

        date = _parse_date(day.get("date"))

        # ---- 闭馆日冲突 ----
        closed_today: list[str] = []
        closure_names: list[str] = []
        for it in items:
            hit = _match_closure(str(it.get("title") or ""))
            if not hit:
                continue
            name, closed = hit
            if name not in closure_names:
                closure_names.append(name)
            if date is not None:
                if date.weekday() in closed and name not in closed_today:
                    closed_today.append(name)
        if closed_today:
            weekday_cn = "一二三四五六日"[date.weekday()]
            warnings.append(_warn(
                "closed_today", "warn", day_no, "闭馆日冲突",
                f"Day {day_no}（{day.get('date')}，周{weekday_cn}）安排了 "
                f"{'、'.join(closed_today)}，当天闭馆，建议改到其他天或换景点。",
            ))
        if date is None and closure_names:
            undated_closure.append((day_no, closure_names))

        # ---- 行程偏满 ----
        sights = [
            it for it in items
            if str(it.get("kind") or "").strip() in ("景点", "体验")
        ]
        if len(items) >= MAX_ITEMS_PER_DAY:
            warnings.append(_warn(
                "too_many_items", "warn", day_no, "行程偏满",
                f"Day {day_no} 共安排 {len(items)} 项，节奏偏紧，建议保留核心安排、其余留作备选。",
            ))
        elif len(sights) >= MAX_SIGHTS_PER_DAY:
            warnings.append(_warn(
                "too_many_sights", "warn", day_no, "行程偏满",
                f"Day {day_no} 排了 {len(sights)} 个游览点，容易走马观花，建议保留 2-3 个核心点。",
            ))

        # ---- 午餐空缺 ----
        timed = [(_parse_hm(it.get("time")), it) for it in items]
        timed = [(hm, it) for hm, it in timed if hm is not None]
        if timed:
            has_morning = any(hm < LUNCH_START - 30 for hm, _ in timed)
            has_afternoon = any(hm >= LUNCH_END for hm, _ in timed)
            has_lunch = any(
                LUNCH_START <= hm <= LUNCH_END
                and (
                    str(it.get("kind") or "").strip() == "美食"
                    or "午餐" in str(it.get("title") or "")
                    or "午饭" in str(it.get("title") or "")
                )
                for hm, it in timed
            )
            if has_morning and has_afternoon and not has_lunch:
                warnings.append(_warn(
                    "no_lunch", "warn", day_no, "午餐空缺",
                    f"Day {day_no} 从上午一直排到下午，中间没留午餐时间，建议加一顿当地美食或留出 1 小时。",
                ))

        # ---- 远郊混排 ----
        far_hits: dict[str, tuple[int, int]] = {}   # label -> (km, 命中条数)
        for it in items:
            fh = _match_far(str(it.get("title") or ""))
            if fh:
                label, km = fh
                prev_km, prev_n = far_hits.get(label, (km, 0))
                far_hits[label] = (prev_km, prev_n + 1)
        if far_hits:
            label, (km, hit_count) = max(far_hits.items(), key=lambda kv: kv[1][0])
            others = len(items) - hit_count
            if others >= 2:
                warnings.append(_warn(
                    "far_suburb_mix", "warn", day_no, "远郊混排",
                    f"Day {day_no} 含{label}远郊景点（距市区约 {km} 公里），当天还排了 {others} 项其他安排，"
                    f"往返车程较长，建议单独成天或减少其他安排。",
                ))

    # ---- 未写日期但含闭馆场馆: 汇总成一条提示 ----
    if undated_closure:
        names: list[str] = []
        days_txt = []
        for day_no, closure_names in undated_closure:
            days_txt.append(f"Day {day_no}")
            for n in closure_names:
                if n not in names:
                    names.append(n)
        warnings.append(_warn(
            "undated_closure", "info", None, "闭馆提醒",
            f"{'、'.join(days_txt)} 含 {'、'.join(names)}，行程未写具体日期；"
            f"多数场馆周一闭馆（科技馆周一、周二闭馆），安排时注意避开。",
        ))

    warnings.sort(key=lambda w: (w["day"] or 99, 0 if w["level"] == "warn" else 1, w["code"]))
    warn_count = sum(1 for w in warnings if w["level"] == "warn")
    if warn_count:
        summary = f"发现 {warn_count} 项需要注意"
    elif warnings:
        summary = f"有 {len(warnings)} 条出行提醒"
    else:
        summary = "未发现明显问题"
    return {"ok": warn_count == 0, "warnings": warnings, "summary": summary}
