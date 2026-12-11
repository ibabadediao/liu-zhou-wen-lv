"""
行程卡片"用户编辑"能力的测试

覆盖两层:
1. utils.itinerary_schema.normalize_days —— 服务端对前端提交结构的不信任校验
2. utils.chat_history.update_itinerary —— 落库与归属校验

运行: pytest tests/test_itinerary_update.py -v
说明: 用 tmp_path 下的临时库, 不碰真实 data/chat_history.db
"""
import pytest

from utils import chat_history
from utils.itinerary_schema import ItineraryValidationError, normalize_days


# ---------------- 结构校验 ----------------

def _day(items, date="", theme=""):
    return {"date": date, "theme": theme, "items": items}


def test_normalize_renumbers_days_and_drops_blank_items():
    """删掉中间一天后不能出现 Day 1 / Day 3, 空标题占位行要丢掉"""
    days = [
        _day([{"title": "龙潭公园", "time": "14:00"}], date="2026-12-20"),
        _day([{"title": "   "}], date="2026-12-21"),
        _day([{"title": "窑埠古镇", "time": "17:30"}], date="2026-12-22"),
    ]
    out = normalize_days(days)

    assert [d["day"] for d in out] == [1, 2, 3]
    assert out[0]["date"] == "2026-12-20"
    assert out[1]["items"] == []          # 空白标题被丢弃
    assert out[2]["items"][0]["title"] == "窑埠古镇"


def test_normalize_trims_and_caps_text():
    """超长字段按上限截断, 首尾空白去掉, None 变空串"""
    long_note = "注" * 2000
    out = normalize_days([_day([{
        "title": "  文庙  ",
        "note": long_note,
        "cost": None,
        "time": " 14:00 ",
    }])])

    item = out[0]["items"][0]
    assert item["title"] == "文庙"
    assert item["time"] == "14:00"
    assert item["cost"] == ""
    assert len(item["note"]) == 1000


def test_normalize_keeps_unknown_fields_out():
    """只保留白名单字段, 前端塞进来的杂项不会进库"""
    out = normalize_days([_day([{"title": "水上公交", "hack": "DROP TABLE"}])])
    assert set(out[0]["items"][0].keys()) == {
        "time", "title", "kind", "duration", "transport", "note", "cost",
    }


@pytest.mark.parametrize("days", [
    [],                                             # 一天都不剩
    "not-a-list",                                   # 类型不对
    [_day([{"title": ""}])],                        # 全是空行 => 空卡片
    [_day([{"title": "x"}], date="2026/12/20")],    # 日期格式不对
])
def test_normalize_rejects_invalid(days):
    with pytest.raises(ItineraryValidationError):
        normalize_days(days)


# ---------------- 落库与归属 ----------------

@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """把聊天库指向临时文件, 避免污染真实数据"""
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "test.db"))
    chat_history._init_db()
    return chat_history


def _sample_days():
    return [
        {"day": 1, "date": "", "theme": "市区经典", "items": [
            {"time": "14:00", "title": "龙潭公园", "kind": "景点"},
            {"time": "19:50", "title": "柳江音乐喷泉", "kind": "景点"},
        ]},
    ]


def test_update_keeps_share_token_and_marks_updated(temp_db):
    """改行程后分享链接必须继续有效, 且 updated_at 要能区分出"用户改过" """
    saved = temp_db.save_itinerary(None, 1, "柳州一日游", _sample_days(), "带伞")
    token = saved["share_token"]

    days = _sample_days()
    days[0]["items"].pop(0)                       # 用户删掉龙潭公园
    updated = temp_db.update_itinerary(saved["id"], 1, days=days, tips="雨天备选博物馆")

    assert updated["shareToken"] == token         # 令牌不变
    assert len(updated["days"][0]["items"]) == 1
    assert updated["tips"] == "雨天备选博物馆"
    # 两个时间都是 "YYYY-MM-DD HH:MM:SS", 可直接比较先后
    assert updated["updatedAt"] >= updated["createdAt"]

    # 按令牌查回来也是新内容, 说明分享页读到的是同一份数据
    by_token = temp_db.get_itinerary_by_token(token)
    assert by_token["tips"] == "雨天备选博物馆"


def test_update_rejects_other_users_itinerary(temp_db):
    """改别人的行程要当作不存在, 不能靠状态码差异探测他人数据"""
    saved = temp_db.save_itinerary(None, 1, "柳州一日游", _sample_days())
    assert temp_db.update_itinerary(saved["id"], 2, title="偷偷改掉") is None
    # 原数据未受影响
    assert temp_db.get_itinerary(saved["id"])["title"] == "柳州一日游"


def test_update_without_fields_returns_none(temp_db):
    saved = temp_db.save_itinerary(None, 1, "柳州一日游", _sample_days())
    assert temp_db.update_itinerary(saved["id"], 1) is None


def test_get_messages_carries_itinerary_for_history_restore(temp_db):
    """刷新历史会话时卡片要能恢复, 且带上是改过的版本"""
    session_id = temp_db.create_session(1)
    saved = temp_db.save_itinerary(session_id, 1, "柳州一日游", _sample_days())
    temp_db.update_itinerary(saved["id"], 1, title="柳州一日游（改）")
    temp_db.add_message(session_id, "assistant", "行程安排如下", itinerary_id=saved["id"])

    msgs = temp_db.get_messages(session_id)
    card = msgs[-1]["itinerary"]
    assert card["title"] == "柳州一日游（改）"
    assert card["shareToken"] == saved["share_token"]
