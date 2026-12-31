"""
路径规划模块测试(不联网、不耗 API 额度)

覆盖:
1. haversine_m / pick_mode —— 距离与出行方式选择
2. _extract_polyline / _simplify —— 折线解析、去重、抽稀
3. _route_between —— 缓存命中、失败写短期缓存、成功缓存
4. plan_itinerary_routes —— 相邻已定位点成段、跳过事务性安排、步行失败退回驾车、天数汇总

运行: pytest tests/test_itinerary_route.py -v
"""
import pytest

from utils import chat_history, itinerary_route


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "route.db"))
    itinerary_route._route_init_paths.clear()
    chat_history._init_db()
    yield
    itinerary_route._route_init_paths.clear()


# ---------------- 基础函数 ----------------

def test_haversine_same_point_is_zero():
    assert itinerary_route.haversine_m(109.41, 24.32, 109.41, 24.32) == 0


def test_haversine_one_degree_latitude_about_111km():
    d = itinerary_route.haversine_m(109.41, 24.0, 109.41, 25.0)
    assert 110_000 < d < 112_000


def test_pick_mode_walking_within_threshold():
    assert itinerary_route.pick_mode(0) == "walking"
    assert itinerary_route.pick_mode(1200) == "walking"
    assert itinerary_route.pick_mode(1201) == "driving"
    assert itinerary_route.pick_mode(50_000) == "driving"


def test_extract_polyline_parses_dedupes_and_keeps_points():
    steps = [
        {"polyline": "109.41,24.32;109.411,24.321;109.411,24.321"},
        {"polyline": "109.412,24.322;bad;109.413,24.323"},
    ]
    pts = itinerary_route._extract_polyline(steps)
    assert pts[0] == [109.41, 24.32]
    assert pts[-1] == [109.413, 24.323]
    assert len(pts) == 4                     # 相邻重复点被去掉, 非法点被忽略


def test_simplify_keeps_endpoints_and_caps_length():
    pts = [[109.0 + i * 0.001, 24.0] for i in range(500)]
    out = itinerary_route._simplify(pts, 80)
    assert len(out) == 80
    assert out[0] == pts[0] and out[-1] == pts[-1]


def test_simplify_short_list_unchanged():
    pts = [[109.0, 24.0], [109.1, 24.1]]
    assert itinerary_route._simplify(pts, 80) == pts


# ---------------- 路线缓存 ----------------

def test_route_between_caches_success_and_skips_second_call(temp_db, monkeypatch):
    calls = []

    def fake_direction(mode, origin, dest):
        calls.append((mode, origin, dest))
        return {"distance": 850, "duration": 620, "polyline": [[109.41, 24.32], [109.42, 24.33]]}

    monkeypatch.setattr(itinerary_route, "_fetch_direction", fake_direction)
    origin, dest = (109.41, 24.32), (109.42, 24.33)

    first = itinerary_route._route_between("walking", origin, dest)
    second = itinerary_route._route_between("walking", origin, dest)

    assert first == second
    assert first["distance"] == 850 and first["duration"] == 620
    assert len(calls) == 1                   # 第二次命中缓存


def test_route_between_cache_is_keyed_by_mode_and_endpoints(temp_db, monkeypatch):
    calls = []

    def fake_direction(mode, origin, dest):
        calls.append(mode)
        return {"distance": 100, "duration": 60 if mode == "walking" else 30, "polyline": []}

    monkeypatch.setattr(itinerary_route, "_fetch_direction", fake_direction)
    o, d = (109.41, 24.32), (109.42, 24.33)
    itinerary_route._route_between("walking", o, d)
    itinerary_route._route_between("driving", o, d)
    itinerary_route._route_between("walking", d, o)   # 反向是新的一对
    assert calls == ["walking", "driving", "walking"]


def test_route_between_uses_reverse_cache_separately_and_failure_not_retried_within_ttl(temp_db, monkeypatch):
    calls = []

    def boom(mode, origin, dest):
        calls.append(1)
        raise RuntimeError("接口异常")

    monkeypatch.setattr(itinerary_route, "_fetch_direction", boom)
    o, d = (109.41, 24.32), (109.42, 24.33)

    assert itinerary_route._route_between("walking", o, d) is None
    assert itinerary_route._route_between("walking", o, d) is None   # 命中 fail 缓存, 不再重试
    assert len(calls) == 1


def test_failed_route_cache_expires(temp_db, monkeypatch):
    calls = []

    def boom(mode, origin, dest):
        calls.append(1)
        raise RuntimeError("接口异常")

    monkeypatch.setattr(itinerary_route, "_fetch_direction", boom)
    o, d = (109.41, 24.32), (109.42, 24.33)
    itinerary_route._route_between("walking", o, d)
    # 让缓存时间戳早于 1 天有效期
    conn = chat_history._connect()
    with conn:
        conn.execute("UPDATE route_cache SET updated_at = '2020-01-01 00:00:00'")
    conn.close()
    itinerary_route._route_between("walking", o, d)
    assert len(calls) == 2


# ---------------- 行程级规划 ----------------

def _fake_resolver(mapping):
    def _resolve(title):
        key = mapping.get(title)
        if key:
            lng, lat, place = key
            return {"resolved": True, "lng": lng, "lat": lat, "place": place,
                    "address": "", "query": title, "reason": ""}
        return {"resolved": False, "reason": "not_found", "query": title}
    return _resolve


ITINERARY = {
    "title": "柳州一日游",
    "days": [{
        "day": 1, "date": "2026-12-22", "theme": "市区",
        "items": [
            {"time": "09:00", "title": "龙潭公园", "kind": "景点"},
            {"time": "12:00", "title": "聚宝螺蛳粉", "kind": "美食"},
            {"time": "15:00", "title": "窑埠古镇", "kind": "景点"},
            {"time": "19:30", "title": "返回酒店休息", "kind": "交通"},
        ],
    }],
}

PLACES = {
    "龙潭公园": (109.416, 24.318, "龙潭公园"),
    "聚宝螺蛳粉": (109.420, 24.320, "聚宝螺蛳粉(总店)"),
    "窑埠古镇": (109.435, 24.335, "窑埠古镇"),
}


def test_plan_routes_builds_segments_for_adjacent_located_points(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_route, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_route, "resolve_place", _fake_resolver(PLACES))

    modes = []

    def fake_direction(mode, origin, dest):
        modes.append(mode)
        return {"distance": 900, "duration": 700, "polyline": [list(origin), list(dest)]}

    monkeypatch.setattr(itinerary_route, "_fetch_direction", fake_direction)

    data = itinerary_route.plan_itinerary_routes(ITINERARY)
    assert data["available"] is True
    assert data["total"] == 4 and data["resolved"] == 3
    day = data["days"][0]
    assert len(day["segments"]) == 2
    seg = day["segments"][0]
    assert seg["fromIdx"] == 0 and seg["toIdx"] == 1
    assert seg["from"] == "龙潭公园" and seg["to"] == "聚宝螺蛳粉"
    assert seg["mode"] == "walking" and seg["modeLabel"] == "步行"
    assert seg["distance"] == 900 and seg["duration"] == 700
    assert seg["polyline"] == [[109.416, 24.318], [109.420, 24.320]]
    assert day["totalDistance"] == 1800 and day["totalDuration"] == 1400
    assert day["failed"] == 0
    # 未定位的"返回酒店休息"不产生路段
    assert all(s["toIdx"] <= 2 for s in day["segments"])


def test_plan_routes_long_hop_uses_driving(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_route, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_route, "resolve_place", _fake_resolver({
        "龙潭公园": (109.416, 24.318, "龙潭公园"),
        "程阳八寨": (109.64, 25.98, "程阳八寨"),
    }))
    modes = []

    def fake_direction(mode, origin, dest):
        modes.append(mode)
        return {"distance": 210000, "duration": 12600, "polyline": []}

    monkeypatch.setattr(itinerary_route, "_fetch_direction", fake_direction)
    data = itinerary_route.plan_itinerary_routes({"days": [{"day": 1, "items": [
        {"title": "龙潭公园"}, {"title": "程阳八寨"},
    ]}]})
    seg = data["days"][0]["segments"][0]
    assert modes == ["driving"]
    assert seg["mode"] == "driving" and seg["modeLabel"] == "驾车"


def test_plan_routes_walking_failure_falls_back_to_driving(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_route, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_route, "resolve_place", _fake_resolver(PLACES))
    calls = []

    def fake_direction(mode, origin, dest):
        calls.append(mode)
        if mode == "walking":
            raise RuntimeError("步行规划失败")
        return {"distance": 1100, "duration": 300, "polyline": []}

    monkeypatch.setattr(itinerary_route, "_fetch_direction", fake_direction)
    data = itinerary_route.plan_itinerary_routes(ITINERARY)
    seg = data["days"][0]["segments"][0]
    assert calls[:2] == ["walking", "driving"]
    assert seg["mode"] == "driving"
    assert data["days"][0]["failed"] == 0


def test_plan_routes_counts_failed_when_both_modes_fail(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_route, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_route, "resolve_place", _fake_resolver(PLACES))

    def boom(mode, origin, dest):
        raise RuntimeError("接口异常")

    monkeypatch.setattr(itinerary_route, "_fetch_direction", boom)
    data = itinerary_route.plan_itinerary_routes(ITINERARY)
    day = data["days"][0]
    assert day["segments"] == []
    assert day["failed"] == 2
    assert data["failed"] == 2


def test_plan_routes_without_key_returns_empty_days(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_route, "amap_configured", lambda: False)
    monkeypatch.setattr(itinerary_route, "resolve_place", _fake_resolver({}))
    monkeypatch.setattr(itinerary_route, "_fetch_direction",
                        lambda *a, **k: pytest.fail("未配置 key 不应请求路径规划"))
    data = itinerary_route.plan_itinerary_routes(ITINERARY)
    assert data["available"] is False
    assert data["days"][0]["segments"] == []
    assert data["resolved"] == 0
