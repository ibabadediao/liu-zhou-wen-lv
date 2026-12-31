"""
季节推荐单测: 按年重复窗口、跨年窗口、特定年度日期、即将开始与排序
"""
from datetime import date

import pytest

from utils import season as S


def test_season_of_month():
    assert S.season_of(3) == "春"
    assert S.season_of(7) == "夏"
    assert S.season_of(10) == "秋"
    assert S.season_of(12) == "冬"
    assert S.season_of(1) == "冬"


def test_active_in_april_for_flower_and_sanyuesan():
    rep = S.get_season(date(2026, 4, 5))
    ids = [x["id"] for x in rep["active"]]
    assert "zijing_flower" in ids
    assert "sanyuesan" in ids
    assert rep["season"] == "春"
    assert rep["weekday"] == "星期日"


def test_cross_year_window_active_in_january():
    # 融安金桔季 11-01 ~ 02-20 跨年, 1 月应在进行中
    rep = S.get_season(date(2027, 1, 10))
    active = {x["id"]: x for x in rep["active"]}
    assert "rongan_kumquat" in active
    assert active["rongan_kumquat"]["daysLeft"] == (date(2027, 2, 20) - date(2027, 1, 10)).days
    # 温泉季 11-01 ~ 02-28 也应命中
    assert "fenghuanghe_hotspring" in active


def test_cross_year_window_active_in_december_and_upcoming_absent():
    rep = S.get_season(date(2026, 12, 31))
    ids = [x["id"] for x in rep["active"]]
    assert "rongan_kumquat" in ids
    assert "fenghuanghe_hotspring" in ids
    # 已处于进行中的条目不应同时出现在即将开始里
    upcoming_ids = [x["id"] for x in rep["upcoming"]]
    assert not set(ids) & set(upcoming_ids)


def test_upcoming_within_days():
    # 2026-12-31 往前看 30 天: 春节民俗 01-20 启动, 应作为即将开始命中
    rep = S.get_season(date(2026, 12, 31), days=30)
    upcoming = {x["id"]: x for x in rep["upcoming"]}
    assert "spring_festival" in upcoming
    assert upcoming["spring_festival"]["startsIn"] == (date(2027, 1, 20) - date(2026, 12, 31)).days


def test_upcoming_respects_horizon():
    # 只有 3 天窗口时, 1 月 20 日开始的春节不该出现
    rep = S.get_season(date(2026, 12, 31), days=3)
    assert not any(x["id"] == "spring_festival" for x in rep["upcoming"])


def test_specific_dates_expire():
    item = {"name": "测试活动", "start": "2026-10-01", "end": "2026-10-03"}
    assert S.item_status(item, date(2026, 10, 2))["status"] == "active"
    assert S.item_status(item, date(2026, 9, 29), days=5)["startsIn"] == 2
    # 过期后既不在进行中, 也不在即将开始
    assert S.item_status(item, date(2026, 10, 4), days=30) is None
    assert S.item_status(item, date(2027, 9, 29), days=30) is None


def test_active_sorted_by_ending_soon():
    rep = S.get_season(date(2027, 1, 10))
    lefts = [x["daysLeft"] for x in rep["active"]]
    assert lefts == sorted(lefts)


def test_upcoming_sorted_by_start_soon():
    rep = S.get_season(date(2026, 8, 20), days=60)
    starts = [x["startsIn"] for x in rep["upcoming"]]
    assert starts == sorted(starts)


def test_date_range_text():
    recurring = {"start": "03-10", "end": "04-15", "approximate": True}
    assert "每年" in S.date_range_text(recurring)
    assert "以当年公告为准" in S.date_range_text(recurring)
    specific = {"start": "2026-10-31", "end": "2026-11-02"}
    assert S.date_range_text(specific) == "2026-10-31 至 2026-11-02"


def test_render_text_contains_sections():
    text = S.render_text(S.get_season(date(2027, 1, 10)))
    assert "柳州当季参考" in text
    assert "正在进行的活动" in text
    assert "即将开始" in text
    assert "以当年官方公告为准" in text


def test_calendar_data_valid():
    data = S._load()
    assert data.get("updated_at")
    ids = [it.get("id") for it in data["items"]]
    assert len(ids) == len(set(ids))
    for it in data["items"]:
        assert S._windows_for(it, date(2026, 12, 31), date(2026, 12, 31), 30), f"日期无法解析: {it.get('name')}"
