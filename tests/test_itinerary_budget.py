"""
行程预算单单测: 费用文本解析、门票查表、餐饮/住宿/交通估算、参数校验与合计一致性
"""
import math

import pytest

from utils import itinerary_budget as B


def _it(*days):
    return {"title": "测试行程", "days": [
        {"day": i + 1, "date": "", "theme": "", "items": list(items)}
        for i, items in enumerate(days)
    ]}


def _item(title, kind, cost=""):
    return {"time": "09:00", "title": title, "kind": kind, "cost": cost}


def _cat(result, key):
    return next(c for c in result["categories"] if c["key"] == key)


def test_parse_cost_variants():
    assert B.parse_cost("人均30元") == 30
    assert B.parse_cost("约128元/人") == 128
    assert B.parse_cost("49-62元") == 55.5
    assert B.parse_cost("免费") == 0
    assert B.parse_cost("") is None
    assert B.parse_cost(None) is None
    assert B.parse_cost("以现场为准") is None


def test_two_day_two_people_comfort_total():
    it = _it(
        [
            _item("龙潭公园", "景点"),
            _item("聚宝螺蛳粉", "美食", "人均30元"),
            _item("柳州博物馆", "景点"),
            _item("窑埠古镇", "景点"),
        ],
        [
            _item("程阳八寨", "景点"),
            _item("程阳村午餐", "美食", "人均40元"),
        ],
    )
    r = B.build_budget(it, people=2, level="comfort")
    assert r["days"] == 2 and r["nights"] == 1 and r["rooms"] == 1
    # 门票: 龙潭/博物馆/窑埠免费, 程阳取票价区间中值 91.75 × 2 ≈ 184
    assert _cat(r, "ticket")["subtotal"] == 184
    # 餐饮: 两天解析均低于 90 元/人/天, 各按 90×2=180, 合计 360
    assert _cat(r, "food")["subtotal"] == 360
    # 住宿: 1 晚 × 300 × 1 间
    assert _cat(r, "stay")["subtotal"] == 300
    # 交通: 25×2 每天, 两天共 100
    assert _cat(r, "transport")["subtotal"] == 100
    assert r["total"] == 184 + 360 + 300 + 100
    assert r["perPerson"] == round(r["total"] / 2)
    # 合计严格等于各分类小计之和
    assert r["total"] == sum(c["subtotal"] for c in r["categories"])


def test_one_day_no_hotel_and_food_above_default():
    it = _it([
        _item("龙潭公园", "景点"),
        _item("海鲜大餐", "美食", "人均120元"),
    ])
    r = B.build_budget(it, people=1, level="economy")
    assert r["nights"] == 0
    assert _cat(r, "stay")["subtotal"] == 0
    assert _cat(r, "ticket")["subtotal"] == 0
    # 餐饮取 max(120, 90) = 120
    assert _cat(r, "food")["subtotal"] ==120
    assert _cat(r, "transport")["subtotal"] == 25
    assert r["total"] == 145


def test_hotel_override_from_itinerary_item():
    it = _it(
        [_item("龙潭公园", "景点"), _item("住民宿", "住宿", "400元/晚")],
        [_item("程阳八寨", "景点")],
    )
    r = B.build_budget(it, people=1, level="quality")
    stay = _cat(r, "stay")
    assert stay["subtotal"] == 400
    assert "按行程住宿条目" in stay["items"][0]["detail"]
    assert stay["items"][0]["estimated"] is False


def test_hotel_price_by_level_and_rooms_for_three_people():
    it = _it([_item("龙潭公园", "景点")], [_item("窑埠古镇", "景点")], [_item("程阳八寨", "景点")])
    r = B.build_budget(it, people=3, level="economy")
    # 3 人 -> 2 间; 2 晚 × 2 间 × 150 = 600
    assert r["rooms"] == 2 and r["nights"] == 2
    assert _cat(r, "stay")["subtotal"] == 600
    r2 = B.build_budget(it, people=3, level="quality")
    assert _cat(r2, "stay")["subtotal"] == 2 * 2 * 550


def test_transport_item_overrides_daily_default():
    it = _it([
        _item("龙潭公园", "景点"),
        _item("打车去程阳", "交通", "打车约80元"),
    ])
    r = B.build_budget(it, people=1, level="economy")
    # 默认 25 元, 条目 80 元更大, 取 80
    assert _cat(r, "transport")["subtotal"] == 80


def test_ticket_unknown_price_listed_but_zero():
    it = _it([_item("卡乐星球·欢乐世界", "乐园" )])
    r = B.build_budget(it, people=2, level="comfort")
    ticket = _cat(r, "ticket")
    # 「乐园」不是景点/体验/美食等识别类型, 不进门票; 换成景点类型再测
    assert ticket["subtotal"] == 0
    it = _it([_item("卡乐星球", "景点")])
    r = B.build_budget(it, people=2, level="comfort")
    ticket = _cat(r, "ticket")
    assert ticket["subtotal"] == 0
    assert ticket["items"][0]["pending"] is True
    assert "无票价" in ticket["items"][0]["detail"]


def test_custom_item_cost_wins_over_ticket_table():
    it = _it([_item("程阳八寨（含演出）", "景点", "门票95元")])
    r = B.build_budget(it, people=1, level="comfort")
    ticket = _cat(r, "ticket")
    assert ticket["subtotal"] == 95
    assert "按行程填写" in ticket["items"][0]["detail"]
    assert "（含演出）" not in ticket["items"][0]["label"]


def test_clean_title():
    assert B.clean_title("龙潭公园（免费）") == "龙潭公园"
    assert B.clean_title("程阳八寨(含演出)") == "程阳八寨"


def test_invalid_params_raise():
    it = _it([_item("龙潭公园", "景点")])
    with pytest.raises(ValueError):
        B.build_budget(it, people=0)
    with pytest.raises(ValueError):
        B.build_budget(it, people=21)
    with pytest.raises(ValueError):
        B.build_budget(it, people="abc")
    with pytest.raises(ValueError):
        B.build_budget(it, people=1, level="vip")


def test_assumptions_present_and_include_level():
    it = _it([_item("龙潭公园", "景点")])
    r = B.build_budget(it, people=2, level="quality")
    text = "\n".join(r["assumptions"])
    assert "品质" in text
    assert "大交通" in text
    assert r["level"]["label"] == "品质"
    assert r["perPerson"] == math.ceil(r["total"] / 2) or r["perPerson"] == round(r["total"] / 2)


def test_empty_days_still_returns_budget():
    r = B.build_budget({"days": []}, people=1, level="economy")
    assert r["days"] == 1 and r["nights"] == 0
    assert r["total"] == 90 + 25
