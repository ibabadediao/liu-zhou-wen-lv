"""
用户偏好记忆单测: 合并保存、清空、白名单与长度、用户隔离、注入文本格式
"""
import pytest

from utils import chat_history, preferences as P


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "pref.db"))
    chat_history._init_db()
    return chat_history


def test_set_and_list(temp_db):
    P.set_preferences(1, {"companions": "带父母", "diet": "不吃辣"})
    items = P.list_preferences(1)
    assert [p["key"] for p in items] == ["companions", "diet"]
    assert items[0]["label"] == "同行人"
    assert items[0]["value"] == "带父母"
    assert items[0]["updatedAt"]


def test_merge_does_not_drop_existing(temp_db):
    P.set_preferences(1, {"companions": "带父母"})
    P.set_preferences(1, {"budget": "人均 1500 元"})
    m = P.preference_map(1)
    assert m == {"companions": "带父母", "budget": "人均 1500 元"}


def test_empty_value_deletes_single_key(temp_db):
    P.set_preferences(1, {"companions": "带父母", "diet": "不吃辣"})
    P.set_preferences(1, {"diet": "  "})
    assert P.preference_map(1) == {"companions": "带父母"}


def test_clear_all(temp_db):
    P.set_preferences(1, {"companions": "带父母", "diet": "不吃辣"})
    assert P.clear_preferences(1) == 2
    assert P.list_preferences(1) == []


def test_unknown_key_rejected(temp_db):
    with pytest.raises(ValueError):
        P.set_preferences(1, {"favorite_color": "blue"})


def test_value_truncated_and_newlines_flattened(temp_db):
    P.set_preferences(1, {"notes": "第一行\n第二行" + "很长" * 100})
    v = P.preference_map(1)["notes"]
    assert "\n" not in v
    assert len(v) == P.MAX_VALUE_LEN


def test_user_isolation(temp_db):
    P.set_preferences(1, {"diet": "不吃辣"})
    P.set_preferences(2, {"diet": "能吃辣"})
    assert P.preference_map(1) == {"diet": "不吃辣"}
    assert P.preference_map(2) == {"diet": "能吃辣"}
    P.clear_preferences(1)
    assert P.preference_map(2) == {"diet": "能吃辣"}


def test_format_for_prompt_empty_and_filled(temp_db):
    assert P.format_for_prompt(1) == ""
    P.set_preferences(1, {"companions": "带 5 岁孩子", "diet": "不吃辣"})
    text = P.format_for_prompt(1)
    assert "长期偏好" in text
    assert "不是本轮刚说的" in text
    assert "同行人：带 5 岁孩子" in text
    assert "口味与忌口：不吃辣" in text


def test_fields_cover_all_keys(temp_db):
    assert set(P.PREF_FIELDS) == {"companions", "budget", "diet", "interests", "pace", "departure", "notes"}
    for key, (label, hint) in P.PREF_FIELDS.items():
        assert label and hint
