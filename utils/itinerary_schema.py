"""
行程卡片结构校验

用户可以在前端直接改行程(改名/调顺序/增删安排/改贴士), 提交上来的结构不能直接信任:
天数、单项数量、字段长度、日期格式都要在服务端重新约束一遍, 并清掉空行占位,
保证入库的数据一定能被卡片渲染、被 ICS 导出、被打印页消费。

单独成模块而不是写在 main.py 里, 是为了能脱离 FastAPI 依赖做单元测试。
"""
import re

# 单项允许保留的字段与长度上限, 与前端编辑器的 maxlength 保持一致
ITEM_LIMITS = {
    "time": 20,
    "title": 200,
    "kind": 12,
    "duration": 40,
    "transport": 200,
    "note": 1000,
    "cost": 40,
}

MAX_DAYS = 30
MAX_ITEMS_PER_DAY = 60
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


class ItineraryValidationError(ValueError):
    """行程结构不合法, 由接口层转成 400"""


def clean_text(value, limit: int) -> str:
    """统一转成去空白的字符串并截断; None / 非字符串一律当空串处理"""
    if value is None:
        return ""
    return str(value).replace("\x00", "").strip()[:limit]


def normalize_days(days) -> list:
    """
    校验并规整行程的 days 字段。

    规则:
    - 至少 1 天, 最多 MAX_DAYS 天
    - 每天按提交顺序重编号, 避免用户删掉中间一天后出现 Day 1 / Day 3
    - 日期只接受 YYYY-MM-DD 或空
    - 标题为空的项视为"点了添加还没填"的占位行, 直接丢弃
    - 全部天都没有任何安排时拒绝保存, 否则会存出一张空卡片
    """
    if not isinstance(days, list) or not days:
        raise ItineraryValidationError("行程至少需要一天")
    if len(days) > MAX_DAYS:
        raise ItineraryValidationError(f"行程天数不能超过 {MAX_DAYS} 天")

    result = []
    for i, day in enumerate(days):
        if not isinstance(day, dict):
            raise ItineraryValidationError(f"第 {i + 1} 天的数据格式不正确")

        raw_items = day.get("items") or []
        if not isinstance(raw_items, list):
            raise ItineraryValidationError(f"第 {i + 1} 天的安排列表格式不正确")

        items = []
        for raw in raw_items:
            if not isinstance(raw, dict):
                continue
            item = {k: clean_text(raw.get(k), lim) for k, lim in ITEM_LIMITS.items()}
            if not item["title"]:
                continue
            items.append(item)

        date = clean_text(day.get("date"), 10)
        if date and not DATE_PATTERN.fullmatch(date):
            raise ItineraryValidationError(f"第 {i + 1} 天的日期格式应为 YYYY-MM-DD")

        result.append({
            "day": i + 1,
            "date": date,
            "theme": clean_text(day.get("theme"), 60),
            "items": items[:MAX_ITEMS_PER_DAY],
        })

    if not any(d["items"] for d in result):
        raise ItineraryValidationError("行程至少要保留一项安排")
    return result
