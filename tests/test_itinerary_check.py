"""
行程可行性检查规则测试(不依赖网络与数据库)

运行: pytest tests/test_itinerary_check.py -v
"""
from utils.itinerary_check import check_itinerary


def _it(days):
    return {"title": "测试行程", "days": days}


def _day(no, items, date="", theme=""):
    return {"day": no, "date": date, "theme": theme, "items": items}


def _item(title, time="", kind="景点"):
    return {"title": title, "time": time, "kind": kind}


def _codes(result):
    return [w["code"] for w in result["warnings"]]


# ---------------- 闭馆日 ----------------

def test_monday_museum_conflict_is_warned():
    # 2026-12-21 是周一
    result = check_itinerary(_it([
        _day(1, [_item("柳州博物馆", "09:00")], date="2026-12-21"),
    ]))
    assert result["ok"] is False
    w = result["warnings"][0]
    assert w["code"] == "closed_today"
    assert w["day"] == 1
    assert "柳州博物馆" in w["message"] and "闭馆" in w["message"]


def test_tuesday_museum_is_fine():
    # 2026-12-22 是周二, 柳州博物馆周二开放
    result = check_itinerary(_it([
        _day(1, [_item("柳州博物馆", "09:00")], date="2026-12-22"),
    ]))
    assert "closed_today" not in _codes(result)


def test_science_museum_closed_tuesday():
    # 科技馆周一、周二闭馆; 2026-12-22 是周二
    result = check_itinerary(_it([
        _day(1, [_item("柳州科技馆", "10:00")], date="2026-12-22"),
    ]))
    assert _codes(result) == ["closed_today"]


def test_science_museum_open_wednesday():
    # 2026-12-23 是周三
    result = check_itinerary(_it([
        _day(1, [_item("柳州科技馆", "10:00")], date="2026-12-23"),
    ]))
    assert "closed_today" not in _codes(result)


def test_more_specific_alias_wins():
    # 「柳州工业博物馆」应命中工业博物馆(周一闭馆), 而不是只拿到泛化的"博物馆"
    result = check_itinerary(_it([
        _day(1, [_item("柳州工业博物馆", "09:00")], date="2026-12-21"),
    ]))
    assert _codes(result) == ["closed_today"]
    assert "柳州工业博物馆" in result["warnings"][0]["message"]


def test_undated_closure_is_info_only():
    result = check_itinerary(_it([
        _day(1, [_item("柳州博物馆", "09:00")], date=""),
    ]))
    assert result["ok"] is True
    assert _codes(result) == ["undated_closure"]
    assert result["warnings"][0]["level"] == "info"
    assert "周一" in result["warnings"][0]["message"]


def test_invalid_date_is_treated_as_undated():
    result = check_itinerary(_it([
        _day(1, [_item("柳侯祠", "09:00")], date="2026/12/21"),
    ]))
    assert _codes(result) == ["undated_closure"]


# ---------------- 行程偏满 ----------------

def test_four_sights_in_a_day_warns():
    result = check_itinerary(_it([
        _day(1, [
            _item("龙潭公园", "09:00"), _item("马鞍山公园", "11:00"),
            _item("窑埠古镇", "15:00"), _item("柳江音乐喷泉", "20:00"),
        ]),
    ]))
    assert "too_many_sights" in _codes(result)


def test_three_sights_is_fine():
    result = check_itinerary(_it([
        _day(1, [
            _item("龙潭公园", "09:00"), _item("马鞍山公园", "11:00"),
            _item("窑埠古镇", "15:00"),
        ]),
    ]))
    assert "too_many_sights" not in _codes(result)


def test_many_items_warns_once():
    items = [_item(f"景点{i}", f"{8 + i}:00") for i in range(7)]
    items[3] = _item("聚宝螺蛳粉", "12:00", kind="美食")
    result = check_itinerary(_it([_day(1, items)]))
    codes = _codes(result)
    assert "too_many_items" in codes
    assert "too_many_sights" not in codes      # 同一天只给一条"偏满"提醒


# ---------------- 午餐空缺 ----------------

def test_missing_lunch_warns():
    result = check_itinerary(_it([
        _day(1, [
            _item("龙潭公园", "09:00"),
            _item("窑埠古镇", "15:00"),
        ]),
    ]))
    assert "no_lunch" in _codes(result)


def test_lunch_present_is_fine():
    result = check_itinerary(_it([
        _day(1, [
            _item("龙潭公园", "09:00"),
            _item("聚宝螺蛳粉", "12:00", kind="美食"),
            _item("窑埠古镇", "15:00"),
        ]),
    ]))
    assert "no_lunch" not in _codes(result)


def test_title_with_lunch_counts_even_without_food_kind():
    result = check_itinerary(_it([
        _day(1, [
            _item("龙潭公园", "09:00"),
            _item("午餐：青云市场小吃", "12:30", kind="其他"),
            _item("窑埠古镇", "15:00"),
        ]),
    ]))
    assert "no_lunch" not in _codes(result)


def test_morning_only_or_afternoon_only_no_lunch_warning():
    result1 = check_itinerary(_it([_day(1, [_item("龙潭公园", "09:00")])]))
    result2 = check_itinerary(_it([_day(1, [_item("夜游柳江", "19:30")])]))
    assert "no_lunch" not in _codes(result1)
    assert "no_lunch" not in _codes(result2)


def test_untimed_items_do_not_trigger_lunch_rule():
    result = check_itinerary(_it([_day(1, [_item("龙潭公园", "上午"), _item("窑埠古镇", "下午")])]))
    assert "no_lunch" not in _codes(result)


def test_afternoon_prefix_time_is_normalized():
    # 下午2:30 = 14:30, 属于下午安排; 没有午餐项时应提示
    result = check_itinerary(_it([
        _day(1, [_item("龙潭公园", "9:00"), _item("窑埠古镇", "下午2:30")]),
    ]))
    assert "no_lunch" in _codes(result)


# ---------------- 远郊混排 ----------------

def test_far_suburb_mixed_with_other_items_warns():
    result = check_itinerary(_it([
        _day(1, [
            _item("程阳八寨", "09:00"),
            _item("窑埠古镇", "16:00"),
            _item("柳江音乐喷泉", "20:00"),
        ]),
    ]))
    assert "far_suburb_mix" in _codes(result)
    msg = next(w["message"] for w in result["warnings"] if w["code"] == "far_suburb_mix")
    assert "三江" in msg


def test_far_suburb_dedicated_day_is_fine():
    result = check_itinerary(_it([
        _day(1, [_item("程阳八寨", "09:00"), _item("三江鼓楼", "14:00")]),
        _day(2, [_item("龙潭公园", "09:00")]),
    ]))
    assert "far_suburb_mix" not in _codes(result)


# ---------------- 整体 ----------------

def test_clean_itinerary_has_no_warnings():
    result = check_itinerary(_it([
        _day(1, [
            _item("龙潭公园", "09:00"),
            _item("聚宝螺蛳粉", "12:00", kind="美食"),
            _item("窑埠古镇", "15:00"),
        ], date="2026-12-22"),
    ]))
    assert result["warnings"] == []
    assert result["ok"] is True
    assert result["summary"] == "未发现明显问题"


def test_empty_itinerary_is_ok():
    assert check_itinerary({"days": []})["ok"] is True
    assert check_itinerary({})["warnings"] == []


def test_warnings_sorted_by_day_and_global_info_last():
    result = check_itinerary(_it([
        _day(1, [
            _item("柳州博物馆", "09:00"),
            _item("窑埠古镇", "15:00"),
        ], date="2026-12-21"),
        _day(2, [_item("柳州科技馆", "10:00")]),
    ]))
    days = [w["day"] for w in result["warnings"]]
    # 具体某天的警告按天序号升序在前, 整体提示(day=0)放最后
    assert days == [1, 1, 0]
    assert [w["code"] for w in result["warnings"][:2]] == ["closed_today", "no_lunch"]
    assert result["warnings"][-1]["code"] == "undated_closure"
