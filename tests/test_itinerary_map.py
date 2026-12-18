"""
行程地图能力测试

覆盖:
1. utils.itinerary_geo.normalize_place_name —— 条目标题清洗为可检索地点名, 事务性安排过滤
2. utils.itinerary_geo._name_matches —— 防止高德模糊检索钉错地点
3. utils.itinerary_geo.resolve_place —— 检索/地理编码兜底、命中缓存、失败不缓存、查无写 miss 缓存
4. utils.itinerary_geo.build_itinerary_map —— 返回结构、路径只连已定位点、中心点计算
5. utils.itinerary_geo.static_map_png —— 按天过滤、markers/paths 五段样式参数

运行: pytest tests/test_itinerary_map.py -v
说明: 用 tmp_path 下的临时库 + 假的高德响应, 不消耗 API 额度
"""
import pytest

from utils import chat_history, itinerary_geo


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "geo.db"))
    itinerary_geo._init_paths.clear()
    itinerary_geo._fetch_static_png.cache_clear()
    itinerary_geo._fetch_static_base.cache_clear()
    yield
    itinerary_geo._init_paths.clear()
    itinerary_geo._fetch_static_png.cache_clear()
    itinerary_geo._fetch_static_base.cache_clear()


SAMPLE_ITINERARY = {
    "id": 1,
    "title": "柳州两日游",
    "days": [
        {
            "day": 1, "date": "", "theme": "市区经典线",
            "items": [
                {"time": "09:00", "title": "龙潭公园（免费）", "kind": "景点"},
                {"time": "12:00", "title": "午餐：聚宝螺蛳粉", "kind": "美食"},
                {"time": "21:00", "title": "返回酒店休息", "kind": "交通"},
            ],
        },
        {
            "day": 2, "date": "", "theme": "民俗线",
            "items": [
                {"time": "08:30", "title": "前往程阳八寨", "kind": "景点"},
            ],
        },
    ],
}


def _fake_resolver(mapping):
    """按清洗后的地点名返回假坐标; 未列出的返回 not_found"""
    def _resolve(title):
        key = itinerary_geo.normalize_place_name(title)
        if key in mapping:
            lng, lat, place = mapping[key]
            return {"resolved": True, "lng": lng, "lat": lat, "place": place,
                    "address": place + "附近", "query": key, "reason": ""}
        return {"resolved": False, "reason": "not_place" if not key else "not_found", "query": key}
    return _resolve


# ---------------- 地点名清洗 ----------------

@pytest.mark.parametrize("title,expected", [
    ("龙潭公园（免费）", "龙潭公园"),
    ("午餐：聚宝螺蛳粉（总店）", "聚宝螺蛳粉"),
    ("午餐: 聚宝螺蛳粉", "聚宝螺蛳粉"),
    ("前往程阳八寨", "程阳八寨"),
    ("乘车前往 窑埠古镇", "窑埠古镇"),
    ("窑埠古镇夜景", "窑埠古镇"),
    ("柳州工业博物馆", "柳州工业博物馆"),
    ("五星步行街—风情港宵夜", "五星步行街"),
    ("南车渡码头坐水上公交", "南车渡码头"),
    ("柳州站→酒店", "柳州站"),
    ("Day2 08:30 龙潭公园", "Day2 08:30 龙潭公园"),  # 非约定前缀不硬拆
])
def test_normalize_place_name_strips_decorations(title, expected):
    assert itinerary_geo.normalize_place_name(title) == expected


@pytest.mark.parametrize("title", [
    "", "   ", "返回酒店休息", "酒店", "办理入住", "自由活动", "入住酒店", "午餐", "A",
])
def test_normalize_place_name_drops_non_places(title):
    """事务性/泛称安排不应被当成地点去钉一个模糊匹配的 POI"""
    assert itinerary_geo.normalize_place_name(title) == ""


# ---------------- 名称匹配 ----------------

def test_name_matches_accepts_real_aliases():
    assert itinerary_geo._name_matches("聚宝螺蛳粉", "正宗老牌聚宝螺蛳粉(总店)")
    assert itinerary_geo._name_matches("程阳八寨", "程阳八寨景区")
    assert itinerary_geo._name_matches("龙潭公园", "广西壮族自治区柳州市鱼峰区龙潭公园")
    # 去掉通缀后同为"五星"的商圈名视为同一地点
    assert itinerary_geo._name_matches("五星步行街", "五星美食街")
    # 简称对全称: 五星步行街 → 五星商业步行街
    assert itinerary_geo._name_matches("五星步行街", "五星商业步行街")


def test_name_matches_rejects_fuzzy_wrong_poi():
    """高德搜「水上公交」首条返回「龙潭公园」, 不能把行程钉到错误的景点上"""
    assert not itinerary_geo._name_matches("水上公交", "龙潭公园")
    assert not itinerary_geo._name_matches("龙潭公园", "马鞍山公园")
    assert not itinerary_geo._name_matches("水上公交", "水上街道")


def test_name_matches_rejects_generic_category_to_specific_shop():
    """「螺蛳粉」是品类, 不该被钉到随便一家螺蛳粉店上"""
    assert not itinerary_geo._name_matches("螺蛳粉", "金弟炒螺蛳粉")
    assert itinerary_geo._name_matches("马鞍山", "马鞍山公园")


def test_name_score_rejects_poi_that_only_contains_category():
    """「水上公交」是交通方式, 不能钉到某个景区里的码头; 商家名只是前缀碰巧的也低分"""
    assert not itinerary_geo._name_matches("水上公交", "窑埠古镇水上公交码头")
    assert itinerary_geo._name_matches("龙潭公园", "广西壮族自治区柳州市鱼峰区龙潭公园")
    hotel = itinerary_geo._name_score("五星步行街", "五星步行街美宿(人民广场商圈店)")
    biz = itinerary_geo._name_score("五星步行街", "五星商业步行街")
    assert biz > hotel


def test_name_score_prefers_business_street_over_food_street():
    """候选同时命中时, 「五星商业步行街」应比仅去通缀相等的「五星美食街」得分高"""
    biz = itinerary_geo._name_score("五星步行街", "五星商业步行街")
    food = itinerary_geo._name_score("五星步行街", "五星美食街")
    assert biz > food > 0
    assert itinerary_geo._name_score("龙潭公园", "龙潭公园") == 100


def test_search_poi_reranks_candidates_instead_of_first_hit(monkeypatch):
    """高德首条是近似的「五星美食街」, 但不能直接采用, 应选名称更贴合的「五星商业步行街」"""
    fake = {"pois": [
        {"name": "五星美食街", "location": "109.413317,24.312742", "address": "中山东路77号"},
        {"name": "五星商业步行街", "location": "109.413047,24.310166", "address": "解放南路"},
    ]}
    monkeypatch.setattr(itinerary_geo, "_paced_call", lambda fn, path, params: fake)
    res = itinerary_geo._search_poi("五星步行街")
    assert res["place"] == "五星商业步行街" and res["lng"] == 109.413047


def test_search_inputtips_matches_colloquial_alias(monkeypatch):
    """「柳江音乐喷泉」POI 文本检索为 0 条, 输入提示可召回官方名「柳江大型音乐喷泉」"""
    fake = {"tips": [
        {"name": "柳江大型音乐喷泉", "location": "109.414322,24.309115", "address": "柳江路"},
        {"name": "柳江路停车场", "location": "109.42,24.31", "address": ""},
        {"name": "无坐标的线路", "location": [], "address": []},
    ]}
    monkeypatch.setattr(itinerary_geo, "_paced_call", lambda fn, path, params: fake)
    res = itinerary_geo._search_inputtips("柳江音乐喷泉")
    assert res["place"] == "柳江大型音乐喷泉" and res["lat"] == 24.309115


def test_resolve_place_falls_back_to_inputtips_before_geocode(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_geo, "_search_poi", lambda name: None)
    monkeypatch.setattr(
        itinerary_geo, "_search_inputtips",
        lambda name: {"lng": 109.414322, "lat": 24.309115,
                      "place": "柳江大型音乐喷泉", "address": "柳江路"},
    )
    monkeypatch.setattr(itinerary_geo, "_geocode", lambda name: pytest.fail("输入提示命中后不应再调地理编码"))
    res = itinerary_geo.resolve_place("柳江音乐喷泉")
    assert res["resolved"] and res["place"] == "柳江大型音乐喷泉"


# ---------------- 地点解析与缓存 ----------------

def test_resolve_place_hits_cache_after_first_lookup(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    calls = []

    def fake_search(name):
        calls.append(name)
        return {"lng": 109.415053, "lat": 24.27671, "place": "龙潭公园", "address": "龙潭路43号"}

    monkeypatch.setattr(itinerary_geo, "_search_poi", fake_search)
    monkeypatch.setattr(itinerary_geo, "_geocode", lambda name: pytest.fail("POI 命中后不应再调地理编码"))

    first = itinerary_geo.resolve_place("龙潭公园（免费）")
    second = itinerary_geo.resolve_place("龙潭公园")
    assert first["resolved"] and first["lng"] == 109.415053
    assert second["resolved"] and second["place"] == "龙潭公园"
    assert calls == ["龙潭公园"]          # 第二次命中 place_geo_cache, 不再请求高德


def test_resolve_place_falls_back_to_geocode(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_geo, "_search_poi", lambda name: None)
    monkeypatch.setattr(itinerary_geo, "_search_inputtips", lambda name: None)
    monkeypatch.setattr(
        itinerary_geo, "_geocode",
        lambda name: {"lng": 109.427762, "lat": 24.315431, "place": name,
                      "address": "广西壮族自治区柳州市鱼峰区窑埠古镇"},
    )
    res = itinerary_geo.resolve_place("窑埠古镇")
    assert res["resolved"] and res["lng"] == 109.427762
    assert res["address"].endswith("窑埠古镇")


def test_resolve_place_caches_miss_for_unknown_place(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    calls = []
    monkeypatch.setattr(itinerary_geo, "_search_poi", lambda name: calls.append(name) or None)
    monkeypatch.setattr(itinerary_geo, "_search_inputtips", lambda name: None)
    monkeypatch.setattr(itinerary_geo, "_geocode", lambda name: None)

    assert itinerary_geo.resolve_place("不存在的地点")["reason"] == "not_found"
    assert itinerary_geo.resolve_place("不存在的地点")["reason"] == "not_found"
    assert len(calls) == 1                # miss 也缓存, 避免每次打开地图都重复请求


def test_resolve_place_does_not_cache_transient_failure(temp_db, monkeypatch):
    """两个接口都异常属于暂时失败: 不写缓存, 下次请求要能重试成功"""
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    state = {"fail": True}

    def fake_search(name):
        if state["fail"]:
            raise RuntimeError("高德接口返回异常: CUQPS_HAS_EXCEEDED_THE_LIMIT")
        return {"lng": 109.411385, "lat": 24.313392, "place": "聚宝螺蛳粉", "address": "龙城路"}

    monkeypatch.setattr(itinerary_geo, "_search_poi", fake_search)
    monkeypatch.setattr(itinerary_geo, "_search_inputtips", lambda name: None)
    monkeypatch.setattr(itinerary_geo, "_geocode", lambda name: None)

    failed = itinerary_geo.resolve_place("聚宝螺蛳粉")
    assert not failed["resolved"] and failed["reason"] == "unavailable"
    state["fail"] = False
    ok = itinerary_geo.resolve_place("聚宝螺蛳粉")
    assert ok["resolved"] and ok["lng"] == 109.411385


def test_resolve_place_falls_back_to_geocode_when_poi_errors(temp_db, monkeypatch):
    """POI 检索对长难句报数据错误时, 仍要尝试地理编码兜底"""
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)

    def boom(name):
        raise RuntimeError("高德接口返回异常: ENGINE_RESPONSE_DATA_ERROR")

    monkeypatch.setattr(itinerary_geo, "_search_poi", boom)
    monkeypatch.setattr(itinerary_geo, "_search_inputtips", lambda name: None)
    monkeypatch.setattr(
        itinerary_geo, "_geocode",
        lambda name: {"lng": 109.427762, "lat": 24.315431, "place": name,
                      "address": "广西壮族自治区柳州市鱼峰区窑埠古镇"},
    )
    res = itinerary_geo.resolve_place("窑埠古镇")
    assert res["resolved"] and res["lng"] == 109.427762


def test_resolve_place_without_key_is_unavailable(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: False)
    monkeypatch.setattr(itinerary_geo, "_search_poi", lambda name: pytest.fail("未配置 key 不应发请求"))
    res = itinerary_geo.resolve_place("龙潭公园")
    assert not res["resolved"] and res["reason"] == "unavailable"


def test_resolve_place_skips_non_place_without_request(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_geo, "_search_poi", lambda name: pytest.fail("事务性安排不应检索"))
    res = itinerary_geo.resolve_place("返回酒店休息")
    assert res["reason"] == "not_place"


# ---------------- 地图数据 ----------------

def test_build_itinerary_map_structure(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_geo, "resolve_place", _fake_resolver({
        "龙潭公园": (109.415053, 24.27671, "龙潭公园"),
        "聚宝螺蛳粉": (109.411385, 24.313392, "聚宝螺蛳粉"),
        "程阳八寨": (109.649556, 25.901843, "程阳八寨景区"),
    }))

    data = itinerary_geo.build_itinerary_map(SAMPLE_ITINERARY)
    assert data["available"] is True
    assert data["coordSystem"] == "GCJ-02"
    assert data["total"] == 4 and data["resolved"] == 3

    d1, d2 = data["days"]
    # 事务性安排也保留在点位列表里(前端要显示"未定位"), 但不进路线
    assert [p["resolved"] for p in d1["points"]] == [True, True, False]
    assert d1["points"][2]["reason"] == "not_place"
    assert d1["path"] == [[109.415053, 24.27671], [109.411385, 24.313392]]
    assert d2["path"] == [[109.649556, 25.901843]]   # 单点只有坐标, 前端/静态图不连线
    # 中心点取所有已定位点的均值
    assert data["center"]["lng"] == pytest.approx((109.415053 + 109.411385 + 109.649556) / 3, abs=1e-5)


def test_build_itinerary_map_defaults_to_city_center_when_nothing_resolved(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_geo, "resolve_place", _fake_resolver({}))
    data = itinerary_geo.build_itinerary_map({"days": [{"day": 1, "items": [{"title": "龙潭公园"}]}]})
    assert data["resolved"] == 0
    assert data["center"] == {"lng": itinerary_geo.LIUZHOU_CENTER[0],
                              "lat": itinerary_geo.LIUZHOU_CENTER[1]}


# ---------------- 静态路线图 ----------------

def test_static_map_png_returns_none_without_resolved_points(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_geo, "resolve_place", _fake_resolver({}))
    monkeypatch.setattr(itinerary_geo, "amap_request_bytes", lambda *a, **k: pytest.fail("无点位不应请求"))
    assert itinerary_geo.static_map_png(SAMPLE_ITINERARY) is None
    assert itinerary_geo.static_map_png(SAMPLE_ITINERARY, day=9) is None


def test_static_map_png_filters_day_and_builds_params(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    monkeypatch.setattr(itinerary_geo, "resolve_place", _fake_resolver({
        "龙潭公园": (109.415053, 24.27671, "龙潭公园"),
        "聚宝螺蛳粉": (109.411385, 24.313392, "聚宝螺蛳粉"),
        "程阳八寨": (109.649556, 25.901843, "程阳八寨景区"),
    }))
    captured = {}

    def fake_bytes(path, params, timeout=15):
        captured["path"] = path
        captured["params"] = params
        return b"\x89PNG fake"

    monkeypatch.setattr(itinerary_geo, "amap_request_bytes", fake_bytes)

    png = itinerary_geo.static_map_png(SAMPLE_ITINERARY, day=1)
    assert png == b"\x89PNG fake"
    assert captured["path"] == "/v3/staticmap"
    params = captured["params"]
    # 只包含 day1 的两个已定位点, 未定位的事务性安排不画
    markers = params["markers"].split("|")
    assert len(markers) == 2
    assert markers[0].startswith("large,0x35697A,1:109.415053,24.276710")
    assert markers[1].startswith("large,0x35697A,2:109.411385,24.313392")
    # 折线样式必须满 5 段: 线宽,颜色,透明度,填充色(空),填充透明度
    paths = params["paths"]
    style, line = paths.split(":", 1)
    assert style.split(",") == ["5", "0x35697A", "0.9", "", "0"]
    assert line == "109.415053,24.276710;109.411385,24.313392"
    assert params["scale"] == "2"
    assert 3 <= int(params["zoom"]) <= 15

    # 第二天颜色与第一天不同, 便于区分
    itinerary_geo._fetch_static_png.cache_clear()
    itinerary_geo.static_map_png(SAMPLE_ITINERARY, day=2)
    assert captured["params"]["markers"].startswith("large,0xA3476A,1:109.649556,25.901843")


def test_fit_center_zoom_keeps_single_point_reasonable():
    lng, lat, zoom = itinerary_geo._fit_center_zoom([109.415], [24.276], 640, 360)
    assert (lng, lat) == (109.415, 24.276)
    assert 12 <= zoom <= 15


# ---------------- 可拖动底图 ----------------

def test_static_base_png_requests_clean_base_map(temp_db, monkeypatch):
    """底图只请求不带标注/路线的纯底图(标注由前端叠加), 2 倍图保持清晰"""
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    captured = {}

    def fake_bytes(path, params, timeout=15):
        captured["path"] = path
        captured["params"] = params
        return b"\x89PNG base"

    monkeypatch.setattr(itinerary_geo, "amap_request_bytes", fake_bytes)

    png = itinerary_geo.static_base_png(109.415053, 24.27671, 14, 800, 540)
    assert png == b"\x89PNG base"
    assert captured["path"] == "/v3/staticmap"
    params = captured["params"]
    assert params["location"] == "109.415053,24.276710"
    assert params["zoom"] == "14"
    assert params["size"] == "800*540"
    assert params["scale"] == "2"
    assert "markers" not in params and "paths" not in params


def test_static_base_png_caches_same_view(temp_db, monkeypatch):
    """同一视野重复取图命中缓存, 不重复消耗高德额度; 小数位差异归一"""
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)
    calls = []

    def fake_bytes(path, params, timeout=15):
        calls.append(params["location"])
        return b"img"

    monkeypatch.setattr(itinerary_geo, "amap_request_bytes", fake_bytes)
    itinerary_geo.static_base_png(109.4150531, 24.2767101, 14, 800, 540)
    itinerary_geo.static_base_png(109.4150534, 24.27671, 14, 800, 540)
    assert len(calls) == 1
    itinerary_geo.static_base_png(109.415053, 24.27671, 15, 800, 540)
    assert len(calls) == 2


def test_static_base_png_requires_key_and_propagates_errors(temp_db, monkeypatch):
    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: False)
    monkeypatch.setattr(itinerary_geo, "amap_request_bytes", lambda *a, **k: pytest.fail("无 key 不应发请求"))
    with pytest.raises(RuntimeError):
        itinerary_geo.static_base_png(109.415053, 24.27671, 14, 800, 540)

    monkeypatch.setattr(itinerary_geo, "amap_configured", lambda: True)

    def boom(*a, **k):
        raise RuntimeError("高德接口返回异常: CUQPS_HAS_EXCEEDED_THE_LIMIT")

    monkeypatch.setattr(itinerary_geo, "amap_request_bytes", boom)
    with pytest.raises(RuntimeError):
        itinerary_geo.static_base_png(109.39, 24.28, 12, 640, 400)
    # 失败不进缓存: 恢复后同一视野可以重新请求成功
    monkeypatch.setattr(itinerary_geo, "amap_request_bytes", lambda *a, **k: b"ok")
    assert itinerary_geo.static_base_png(109.39, 24.28, 12, 640, 400) == b"ok"
