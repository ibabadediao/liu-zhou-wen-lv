"""
行程预算单: 把行程条目换算成可拆分的费用清单（门票 / 餐饮 / 住宿 / 市内交通）。

估算口径（全部写成显式假设, 随结果一起返回, 不藏在代码里）:
- 门票与体验: 优先用条目 cost 里写明的数字; 没写则查结构化景点信息表(data/attractions.json)
  的成人票价区间并取中值; 票价表为「待确认」的只列出不计金额
- 餐饮: 按天计算, 取「当天美食条目解析出的人均合计」与「默认 90 元/人/天」的较大值
  （知识库参考: 餐饮人均 60-100 元/天）
- 住宿: 晚数 = 天数 - 1, 房间数 = ceil(人数 / 2), 单价按档位
  （知识库参考: 住宿 120-400 元/晚）; 若行程住宿条目写明了费用, 以条目为准
- 市内交通: 默认 25 元/人/天, 行程交通条目写明了费用的按当天解析值覆盖
- 不含往返大交通、购物与未列明的体验项目

纯函数, 不查数据库、不调外部接口, 便于单测。
"""
import math
import re
from datetime import datetime

from utils import attractions

# 住宿档位: 每人每间夜价格(元), 与知识库「住宿 120-400 元/晚」及更高档位对齐
HOTEL_LEVELS = {
    "economy": {"label": "经济", "price": 150, "note": "经济型酒店/客栈约 120-200 元/间夜"},
    "comfort": {"label": "舒适", "price": 300, "note": "舒适型酒店约 250-400 元/间夜"},
    "quality": {"label": "品质", "price": 550, "note": "高品质酒店/精品民宿约 500 元起/间夜"},
}
DEFAULT_LEVEL = "comfort"
DEFAULT_MEALS_PER_DAY = 90      # 元/人/天
DEFAULT_TRANSPORT_PER_DAY = 25  # 元/人/天
MAX_PEOPLE = 20
MAX_NIGHTS = 30

_NUM = re.compile(r"(\d+(?:\.\d+)?)")
_RANGE_TAIL = re.compile(r"\s*[~～\-—至到]\s*(\d+(?:\.\d+)?)")
_PAREN = re.compile(r"[（(][^）)]*[)）]")


def clean_title(title: str) -> str:
    """去掉条目名里的括号补充(如「龙潭公园（免费）」), 便于匹配景点信息表"""
    return _PAREN.sub("", str(title or "")).strip()


def parse_cost(text) -> float | None:
    """
    从条目 cost 文本里解析人均金额:
    - 「人均30元」「约128元/人」「成人25元」-> 30 / 128 / 25
    - 「49-62元」这类区间取中值
    - 「免费」且无数字 -> 0
    - 解析不到 -> None
    """
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    m = _NUM.search(s)
    if not m:
        return 0.0 if "免费" in s else None
    value = float(m.group(1))
    tail = _RANGE_TAIL.match(s[m.end():])
    if tail:
        high = float(tail.group(1))
        if high >= value:
            value = (value + high) / 2
    return value


def _yuan(value: float) -> int:
    return int(round(value))


def build_budget(itinerary: dict, people: int = 1, level: str = DEFAULT_LEVEL) -> dict:
    """
    生成预算单。people: 1-20 人; level: economy / comfort / quality。
    参数不合法抛 ValueError, 由接口层转 400。
    """
    try:
        people = int(people)
    except (TypeError, ValueError):
        raise ValueError("人数必须是整数")
    if people < 1 or people > MAX_PEOPLE:
        raise ValueError(f"人数需在 1-{MAX_PEOPLE} 之间")
    level = (level or DEFAULT_LEVEL).strip().lower()
    if level not in HOTEL_LEVELS:
        raise ValueError(f"住宿档位只能是：{'、'.join(HOTEL_LEVELS)}")

    days = (itinerary or {}).get("days") or []
    day_count = max(1, len(days))
    nights = min(max(0, day_count - 1), MAX_NIGHTS)
    rooms = math.ceil(people / 2)
    hotel = HOTEL_LEVELS[level]

    ticket_rows: list[dict] = []
    stay_override = None
    day_food_parsed = [0.0] * day_count
    day_transport_parsed = [0.0] * day_count
    day_food_labels: list[list[str]] = [[] for _ in range(day_count)]

    for di, day in enumerate(days):
        for item in day.get("items") or []:
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            kind = str(item.get("kind") or "").strip()
            cost = parse_cost(item.get("cost"))
            if kind in ("景点", "体验") or (kind == "" and "景点" in kind):
                name = clean_title(title)
                table = attractions.ticket_price(name)
                if cost is not None:
                    amount_pp = cost
                    detail = f"按行程填写约 {_yuan(cost)} 元/人"
                    estimated = False
                elif table is not None:
                    lo, hi = table
                    if hi <= 0:
                        amount_pp = 0.0
                        detail = "免费开放"
                        estimated = False
                    else:
                        amount_pp = (lo + hi) / 2
                        rng = f"{_fmt_num(lo)}-{_fmt_num(hi)}" if hi > lo else _fmt_num(lo)
                        detail = f"景点信息表门票约 {rng} 元/人（取中值估算）"
                        estimated = True
                else:
                    ticket_rows.append({
                        "label": name, "day": day.get("day") or di + 1,
                        "unitPrice": 0, "amount": 0,
                        "detail": "行程未写费用，且景点信息表无票价，以官方为准",
                        "estimated": True, "pending": True,
                    })
                    continue
                ticket_rows.append({
                    "label": name, "day": day.get("day") or di + 1,
                    "unitPrice": _yuan(amount_pp),
                    "amount": _yuan(amount_pp * people),
                    "detail": detail, "estimated": estimated, "pending": False,
                })
            elif kind == "美食":
                if cost is not None and cost > 0:
                    day_food_parsed[di] += cost
                    day_food_labels[di].append(title)
            elif kind == "住宿":
                if cost is not None and cost > 0:
                    stay_override = cost
            elif kind == "交通":
                if cost is not None and cost > 0:
                    # 交通条目按当天该条目的整笔费用覆盖默认(常见写法「打车约30元」是整车价)
                    day_transport_parsed[di] += cost

    # 餐饮: 每天取「解析出的人均合计」与默认值较大者
    food_rows = []
    food_total = 0.0
    for di in range(day_count):
        parsed = day_food_parsed[di]
        per_pp = max(parsed, DEFAULT_MEALS_PER_DAY)
        if parsed > 0:
            detail = f"已列餐饮约 {_yuan(parsed)} 元/人" + (
                f"（{'、'.join(day_food_labels[di][:3])}）" if day_food_labels[di] else ""
            )
            if per_pp > parsed:
                detail += f"，按 {DEFAULT_MEALS_PER_DAY} 元/人/天 保底估算"
        else:
            detail = f"按 {DEFAULT_MEALS_PER_DAY} 元/人/天 估算（知识库参考 60-100 元）"
        amount = per_pp * people
        food_total += amount
        food_rows.append({
            "label": f"Day {di + 1} 餐饮",
            "unitPrice": _yuan(per_pp),
            "amount": _yuan(amount),
            "detail": detail,
            "estimated": True,
        })

    # 住宿: 只对过夜行程估算
    stay_rows = []
    stay_total = 0.0
    if nights > 0:
        unit = stay_override if stay_override else hotel["price"]
        source = "按行程住宿条目填写" if stay_override else f"{hotel['label']}档估算（{hotel['note']}）"
        stay_total = unit * nights * rooms
        stay_rows.append({
            "label": f"{nights} 晚住宿",
            "unitPrice": _yuan(unit),
            "amount": _yuan(stay_total),
            "detail": f"约 {_yuan(unit)} 元/间夜 × {nights} 晚 × {rooms} 间（每间 2 人）；{source}",
            "estimated": not stay_override,
        })

    # 市内交通: 每天取「交通条目之和(整车)」与「默认人均 × 人数」较大者
    transport_rows = []
    transport_total = 0.0
    for di in range(day_count):
        base = DEFAULT_TRANSPORT_PER_DAY * people
        parsed = day_transport_parsed[di]
        amount = max(base, parsed)
        if parsed > base:
            detail = f"按行程交通条目约 {_yuan(parsed)} 元"
        else:
            detail = f"按 {DEFAULT_TRANSPORT_PER_DAY} 元/人/天 估算"
        transport_total += amount
        transport_rows.append({
            "label": f"Day {di + 1} 市内交通",
            "unitPrice": 0,
            "amount": _yuan(amount),
            "detail": detail,
            "estimated": True,
        })

    ticket_total = sum(r["amount"] for r in ticket_rows)

    def _cat(key: str, label: str, rows: list[dict], total: float) -> dict:
        return {
            "key": key,
            "label": label,
            "items": rows,
            "subtotal": _yuan(total),
        }

    categories = [
        _cat("ticket", "门票与体验", ticket_rows, ticket_total),
        _cat("food", "餐饮", food_rows, food_total),
        _cat("stay", "住宿", stay_rows, stay_total),
        _cat("transport", "市内交通", transport_rows, transport_total),
    ]
    total = _yuan(ticket_total + food_total + stay_total + transport_total)

    assumptions = [
        "预算按人均口径估算：门票/餐饮/市内交通条目填写的费用默认按「每人」计；交通条目如写明整车价则以较大者为准。",
        f"餐饮未列明时按 {DEFAULT_MEALS_PER_DAY} 元/人/天 估算，已列美食条目则按当日合计与默认值取大。",
        f"住宿按 {hotel['label']}档约 {hotel['price']} 元/间夜、每间 2 人、{nights} 晚 × {rooms} 间估算。",
        f"市内交通按 {DEFAULT_TRANSPORT_PER_DAY} 元/人/天 估算，交通条目写明费用的按当日解析值。",
        "不含往返柳州的大交通、购物与未列明的体验项目；门票与活动以官方实时价格为准。",
    ]

    return {
        "people": people,
        "days": day_count,
        "nights": nights,
        "rooms": rooms,
        "level": {"key": level, "label": hotel["label"], "hotelPrice": hotel["price"]},
        "categories": categories,
        "total": total,
        "perPerson": _yuan(total / people),
        "assumptions": assumptions,
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def _fmt_num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}".rstrip("0").rstrip(".")
