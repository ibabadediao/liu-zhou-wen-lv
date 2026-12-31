"""
结构化景点信息表单测: 数据合法性 + 名称定位规则 + 格式化与票价格式
"""
import pytest

from utils import attractions as A


def test_data_is_valid():
    assert A.validate_data() == []


def test_meta_has_updated_at_and_count():
    m = A.meta()
    assert len(m["updatedAt"]) == 10
    assert m["count"] == len(A.all_attractions())
    assert m["count"] >= 35


def test_find_exact_and_alias():
    assert A.find_attraction("龙潭公园")["id"] == "longtan_park"
    assert A.find_attraction("大龙潭")["id"] == "longtan_park"
    assert A.find_attraction("程阳风雨桥")["id"] == "chengyang_bazhai"


def test_find_with_suffix_and_partial():
    # 全名里带「柳州」, 用户只说「工业博物馆」也要命中
    assert A.find_attraction("工业博物馆")["id"] == "industrial_museum"
    # 用户多说「景区」后缀
    assert A.find_attraction("都乐岩景区")["id"] == "dule_rock"
    assert A.find_attraction("柳州博物馆")["id"] == "liuzhou_museum"


def test_find_unknown_returns_none():
    assert A.find_attraction("不存在的地方") is None
    assert A.find_attraction("") is None


def test_format_contains_cutoff_and_closure():
    text = A.format_attraction(A.find_attraction("柳州博物馆"))
    assert "柳州博物馆" in text
    assert "数据截至" in text
    assert "每周一闭馆" in text
    assert "线上预约" in text


def test_format_free_place_closure_text():
    text = A.format_attraction(A.find_attraction("龙潭公园"))
    assert "全年开放" in text
    assert "免费开放" in text


def test_tech_museum_closes_monday_and_tuesday():
    a = A.find_attraction("柳州科技馆")
    assert A.close_text(a) == "每周一、周二闭馆"


def test_ticket_price_ranges():
    assert A.ticket_price("龙潭公园") == (0.0, 0.0)
    assert A.ticket_price("程阳八寨") == (88.5, 95.0)
    assert A.ticket_price("凤凰河温泉") == (168.0, 168.0)
    # 票价待确认的条目返回 None, 预算单据此标「估算」
    assert A.ticket_price("卡乐星球") is None
    assert A.ticket_price("不存在") is None


def test_lookup_text_miss_gives_fallback_hint():
    text = A.lookup_text("某某不存在的景区")
    assert "未收录" in text
    assert "rag_summarize" in text


def test_lookup_text_near_candidates():
    text = A.lookup_text("龙潭")
    assert "龙潭公园" in text or "未收录" in text
    assert "数据截至" in text or "rag_summarize" in text


def test_search_by_district_and_category():
    names = [a["name"] for a in A.search_attractions("三江", 10)]
    assert "程阳八寨" in names
    mobile = [a["name"] for a in A.search_attractions("博物馆", 10)]
    assert "柳州博物馆" in mobile


def test_coverage_report_consistent():
    rep = A.coverage_report()
    assert rep["count"] == A.meta()["count"]
    assert "周一" in rep["closedByWeekday"]
    assert "柳州博物馆" in rep["closedByWeekday"]["周一"]
    assert "柳州科技馆" in rep["closedByWeekday"]["周二"]
