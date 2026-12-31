"""
「我的行程」列表能力的测试: 摘要生成、关键词过滤、归属隔离与删除

运行: pytest tests/test_itinerary_list.py -v
说明: 用 tmp_path 下的临时库, 不碰真实 data/chat_history.db
"""
import pytest

from utils import chat_history


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """把聊天库指向临时文件, 避免污染真实数据"""
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "test.db"))
    chat_history._init_db()
    return chat_history


def _two_day():
    return [
        {"day": 1, "date": "2026-12-20", "theme": "市区经典", "items": [
            {"time": "09:00", "title": "龙潭公园", "kind": "景点"},
            {"time": "12:00", "title": "聚宝螺蛳粉", "kind": "美食"},
            {"time": "19:30", "title": "窑埠古镇", "kind": "景点"},
        ]},
        {"day": 2, "date": "2026-12-21", "theme": "三江侗乡", "items": [
            {"time": "08:00", "title": "程阳八寨", "kind": "景点"},
        ]},
    ]


def _one_day():
    return [
        {"day": 1, "date": "", "theme": "夜游柳江", "items": [
            {"time": "19:50", "title": "柳江音乐喷泉", "kind": "景点"},
        ]},
    ]


def test_list_returns_summary_and_only_own(temp_db):
    """列表只返回本人行程, 并带天数/条目数/每天标题摘要"""
    mine = temp_db.save_itinerary(None, 1, "柳州两日游", _two_day(), "带伞")
    temp_db.save_itinerary(None, 2, "别人的行程", _one_day(), "")
    temp_db.save_itinerary(None, 1, "柳州夜游", _one_day(), "")

    items = temp_db.list_itineraries(1)

    assert [i["title"] for i in items][0] == "柳州夜游"     # 后建的排前面
    assert len(items) == 2
    assert all(i["id"] != 2 or i["title"] != "别人的行程" for i in items)
    assert "别人的行程" not in [i["title"] for i in items]

    two_day = next(i for i in items if i["id"] == mine["id"])
    assert two_day["dayCount"] == 2
    assert two_day["itemCount"] == 4
    assert two_day["shareToken"] == mine["share_token"]
    assert two_day["sessionId"] is None
    assert two_day["days"][0]["theme"] == "市区经典"
    assert two_day["days"][0]["titles"] == ["龙潭公园", "聚宝螺蛳粉", "窑埠古镇"]
    assert two_day["days"][1]["itemCount"] == 1
    assert two_day["preview"] == ["龙潭公园", "聚宝螺蛳粉", "窑埠古镇", "程阳八寨"]
    assert "_search" not in two_day


def test_list_sorted_by_recent_update(temp_db, monkeypatch):
    """编辑旧行程后应排到最前(按最近修改时间倒序)"""
    monkeypatch.setattr(chat_history, "_now", lambda: "2026-12-31 23:00:00")
    old = temp_db.save_itinerary(None, 1, "旧行程", _one_day(), "")
    monkeypatch.setattr(chat_history, "_now", lambda: "2026-12-31 23:10:00")
    temp_db.save_itinerary(None, 1, "新行程", _one_day(), "")
    # 时间戳只精确到秒: 推进时钟模拟"稍后编辑旧行程"
    monkeypatch.setattr(chat_history, "_now", lambda: "2026-12-31 23:20:00")
    temp_db.update_itinerary(old["id"], 1, title="旧行程（改）")

    items = temp_db.list_itineraries(1)
    assert items[0]["id"] == old["id"]
    assert items[0]["title"] == "旧行程（改）"
    assert items[1]["title"] == "新行程"


@pytest.mark.parametrize("keyword", ["程阳", "三江侗乡", "带伞", "龙潭"])
def test_list_keyword_filters_title_items_theme_tips(temp_db, keyword):
    """关键词可命中标题、每天主题、条目名与贴士"""
    temp_db.save_itinerary(None, 1, "柳州两日游", _two_day(), "带伞")
    temp_db.save_itinerary(None, 1, "柳州夜游", _one_day(), "")
    temp_db.save_itinerary(None, 2, "三江侗乡两日", _two_day(), "")

    hits = temp_db.list_itineraries(1, keyword)
    assert [h["title"] for h in hits] == ["柳州两日游"]


def test_list_keyword_is_case_insensitive(temp_db):
    temp_db.save_itinerary(None, 1, "Liuzhou Trip", _one_day(), "Rainy day")
    assert len(temp_db.list_itineraries(1, "liuzhou")) == 1
    assert len(temp_db.list_itineraries(1, "rainy")) == 1
    assert temp_db.list_itineraries(1, "chengdu") == []


def test_list_empty_for_new_user(temp_db):
    temp_db.save_itinerary(None, 1, "柳州两日游", _two_day())
    assert temp_db.list_itineraries(99) == []


def test_delete_removes_row_and_clears_message_reference(temp_db):
    """删除行程: 本人可删; 删除后历史消息上的引用一并清空, 不再挂悬空卡片"""
    sid = temp_db.create_session(1)
    saved = temp_db.save_itinerary(sid, 1, "柳州两日游", _two_day())
    temp_db.add_message(sid, "assistant", "行程如下", itinerary_id=saved["id"])

    # 别人删不掉
    assert temp_db.delete_itinerary(saved["id"], 2) is False
    assert temp_db.get_itinerary(saved["id"]) is not None

    assert temp_db.delete_itinerary(saved["id"], 1) is True
    assert temp_db.get_itinerary(saved["id"]) is None
    assert temp_db.list_itineraries(1) == []

    msgs = temp_db.get_messages(sid)
    assert "itinerary" not in msgs[-1]
    # 再删一次返回 False
    assert temp_db.delete_itinerary(saved["id"], 1) is False


def test_list_handles_broken_days_json(temp_db):
    """脏数据(损坏的 days_json)不应让整个列表接口报错"""
    saved = temp_db.save_itinerary(None, 1, "坏数据", _one_day())
    conn = chat_history._connect()
    try:
        with conn:
            conn.execute(
                "UPDATE itineraries SET days_json = ? WHERE id = ?",
                ("not-json", saved["id"]),
            )
    finally:
        conn.close()

    items = temp_db.list_itineraries(1)
    assert len(items) == 1
    assert items[0]["dayCount"] == 0
    assert items[0]["itemCount"] == 0
    assert items[0]["preview"] == []
