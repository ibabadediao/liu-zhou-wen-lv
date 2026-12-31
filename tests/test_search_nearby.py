"""
周边搜索工具(search_nearby)的测试: 锚点解析、范围收敛、结果格式化与失败提示

运行: pytest tests/test_search_nearby.py -v
说明: 全部 mock 高德接口与地点解析, 不联网、不消耗 API 额度
"""
import pytest


@pytest.fixture
def tool_module(monkeypatch):
    from agent.tools import agent_tools
    monkeypatch.setattr(agent_tools, "amap_configured", lambda: True)
    return agent_tools


def _resolved(lng=109.417, lat=24.318, place="柳州宾馆"):
    return {"resolved": True, "lng": lng, "lat": lat, "place": place,
            "address": "城中区", "query": place, "reason": ""}


def _sample_around():
    return {
        "status": "1", "count": "2",
        "pois": [
            {"name": "凤张螺蛳粉", "type": "餐饮服务;中餐厅;中餐厅", "distance": "320",
             "address": "解放北路", "tel": "0772-1234567",
             "biz_ext": {"rating": "4.5", "cost": "25.00", "opentime2": "07:00-22:00"}},
            {"name": "聚宝螺蛳粉(总店)", "type": "餐饮服务;中餐厅;中餐厅", "distance": "1500",
             "address": "曙光中路", "biz_ext": {"rating": "4.7", "cost": "18.00"}},
        ],
    }


def test_search_nearby_uses_anchor_coordinates_and_formats_distance(tool_module, monkeypatch):
    seen = {}

    def fake_resolve(name):
        seen["anchor"] = name
        return _resolved()

    def fake_amap(path, params):
        seen["path"] = path
        seen["params"] = params
        return _sample_around()

    monkeypatch.setattr(tool_module, "resolve_place", fake_resolve)
    monkeypatch.setattr(tool_module, "_amap_request", fake_amap)

    out = tool_module.search_nearby.invoke({"keyword": "螺蛳粉", "anchor": "柳州宾馆", "radius": 1000})

    assert seen["anchor"] == "柳州宾馆"
    assert seen["path"] == "/v3/place/around"
    assert seen["params"]["location"] == "109.417000,24.318000"
    assert seen["params"]["keywords"] == "螺蛳粉"
    assert seen["params"]["radius"] == "1000"
    assert seen["params"]["extensions"] == "all"
    assert "柳州宾馆" in out and "2 个结果" in out
    assert "凤张螺蛳粉" in out and "距离约 320 米" in out
    assert "距离约 1.5 公里" in out
    assert "评分:4.5" in out and "人均¥25.00" in out


def test_search_nearby_clamps_radius_and_defaults_blank_keyword(tool_module, monkeypatch):
    seen = {}

    def fake_amap(path, params):
        seen.update(params)
        return _sample_around()

    monkeypatch.setattr(tool_module, "resolve_place", lambda name: _resolved())
    monkeypatch.setattr(tool_module, "_amap_request", fake_amap)

    tool_module.search_nearby.invoke({"keyword": "  ", "anchor": "柳州宾馆", "radius": 99999})
    assert seen["radius"] == "5000"
    assert seen["keywords"] == "美食"

    tool_module.search_nearby.invoke({"keyword": "便利店", "anchor": "柳州宾馆", "radius": 10})
    assert seen["radius"] == "200"


def test_search_nearby_rejects_blank_anchor(tool_module, monkeypatch):
    monkeypatch.setattr(tool_module, "resolve_place", lambda name: pytest.fail("空锚点不应解析"))
    out = tool_module.search_nearby.invoke({"keyword": "美食", "anchor": "  "})
    assert "缺少中心地点" in out


def test_search_nearby_reports_unresolved_anchor(tool_module, monkeypatch):
    monkeypatch.setattr(tool_module, "resolve_place",
                        lambda name: {"resolved": False, "reason": "not_found", "query": name})
    out = tool_module.search_nearby.invoke({"keyword": "美食", "anchor": "不存在的地点"})
    assert "没能定位到" in out

    monkeypatch.setattr(tool_module, "resolve_place",
                        lambda name: {"resolved": False, "reason": "not_place", "query": ""})
    out = tool_module.search_nearby.invoke({"keyword": "美食", "anchor": "酒店附近"})
    assert "不是可定位的具体地点" in out


def test_search_nearby_reports_unavailable_anchor_service(tool_module, monkeypatch):
    monkeypatch.setattr(tool_module, "resolve_place",
                        lambda name: {"resolved": False, "reason": "unavailable", "query": name})
    out = tool_module.search_nearby.invoke({"keyword": "美食", "anchor": "柳州宾馆"})
    assert "暂时不可用" in out


def test_search_nearby_without_key_returns_notice(tool_module, monkeypatch):
    monkeypatch.setattr(tool_module, "amap_configured", lambda: False)
    monkeypatch.setattr(tool_module, "resolve_place", lambda name: pytest.fail("未配置 key 不应解析"))
    out = tool_module.search_nearby.invoke({"keyword": "美食", "anchor": "柳州宾馆"})
    assert "尚未配置" in out


def test_search_nearby_handles_empty_result_and_exception(tool_module, monkeypatch):
    monkeypatch.setattr(tool_module, "resolve_place", lambda name: _resolved())
    monkeypatch.setattr(tool_module, "_amap_request",
                        lambda path, params: {"status": "1", "count": "0", "pois": []})
    out = tool_module.search_nearby.invoke({"keyword": "书店", "anchor": "柳州宾馆"})
    assert "未找到「书店」" in out and "扩大范围" in out

    def boom(path, params):
        raise RuntimeError("高德接口返回异常: 限流")

    monkeypatch.setattr(tool_module, "_amap_request", boom)
    out = tool_module.search_nearby.invoke({"keyword": "书店", "anchor": "柳州宾馆"})
    assert "周边搜索失败" in out
