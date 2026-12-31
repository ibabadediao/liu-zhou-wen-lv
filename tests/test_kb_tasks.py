"""
反馈转资料任务单测: 从缺口/点踩生成任务、幂等去重合并、来源混合、优先级、状态流转
"""
import pytest

from utils import chat_history, kb_tasks as T


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "tasks.db"))
    chat_history._init_db()
    return chat_history


def _mock_sources(monkeypatch, gaps=None, candidates=None, clusters=None):
    monkeypatch.setattr(T.chat_history, "get_query_analytics", lambda days=30: {
        "gaps": gaps or [],
    })
    monkeypatch.setattr(T.chat_history, "get_feedback_analytics", lambda days=30: {
        "candidates": candidates or [],
        "negative_clusters": clusters or [],
    })


def test_generate_creates_tasks_from_gaps(temp_db, monkeypatch):
    _mock_sources(monkeypatch, gaps=[
        {"question": "柳州儿童公园门票多少", "count": 2, "strict_count": 1,
         "examples": ["儿童公园要门票吗"], "topics": ["门票"], "last_seen": "2026-12-30 10:00:00"},
    ])
    res = T.generate_tasks(days=30)
    assert res["created"] == 1 and res["updated"] == 0
    tasks = T.list_tasks()
    assert len(tasks) == 1
    t = tasks[0]
    assert t["source"] == "gap" and t["status"] == "open"
    assert t["question"] == "柳州儿童公园门票多少"
    assert t["topic"] == "门票"
    assert t["examples"] == ["儿童公园要门票吗"]
    assert t["priority"] == "normal"
    assert "门票" in t["suggestedSource"]


def test_generate_is_idempotent_and_merges(temp_db, monkeypatch):
    _mock_sources(monkeypatch, gaps=[
        {"question": "柳州儿童公园门票多少", "count": 2, "strict_count": 1,
         "examples": ["儿童公园要门票吗"], "topics": ["门票"], "last_seen": "2026-12-30 10:00:00"},
    ])
    T.generate_tasks()
    _mock_sources(monkeypatch, gaps=[
        {"question": "柳州儿童公园门票多少", "count": 5, "strict_count": 2,
         "examples": ["儿童公园门票价格", "儿童公园要门票吗"], "topics": ["门票"],
         "last_seen": "2026-12-31 09:00:00"},
    ])
    res = T.generate_tasks()
    assert res["created"] == 0 and res["updated"] == 1
    tasks = T.list_tasks()
    assert len(tasks) == 1
    t = tasks[0]
    # 次数取大不累加; 示例合并去重; 次数达到 3 后升级为高优先级
    assert t["count"] == 5
    assert t["priority"] == "high"
    assert set(t["examples"]) == {"儿童公园要门票吗", "儿童公园门票价格"}


def test_feedback_and_gap_same_question_become_mixed(temp_db, monkeypatch):
    _mock_sources(
        monkeypatch,
        gaps=[{"question": "凤凰河温泉门票多少", "count": 1, "strict_count": 0, "examples": [], "topics": ["凤凰河"], "last_seen": ""}],
        candidates=[{"question": "凤凰河温泉门票多少", "reasons": ["信息过时"], "comment": "价格不对", "createdAt": "2026-12-30 12:00:00"}],
        clusters=[{"question": "凤凰河温泉门票多少", "count": 1, "examples": []}],
    )
    T.generate_tasks()
    t = T.list_tasks()[0]
    assert t["source"] == "mixed"
    assert t["sourceLabel"] == "缺口+点踩"
    assert "信息过时" in t["reasons"]
    # 「信息过时」属于有明确理由的点踩 -> 高优先级
    assert t["priority"] == "high"
    assert "attractions.json" in t["suggestedSource"]


def test_feedback_only_task_uses_comment_and_reason(temp_db, monkeypatch):
    _mock_sources(
        monkeypatch,
        candidates=[{"question": "柳州哪里能泡温泉", "reasons": ["资料里没有答案"], "comment": "没提到凤凰河", "createdAt": "2026-12-30 12:00:00"}],
    )
    T.generate_tasks()
    t = T.list_tasks()[0]
    assert t["source"] == "feedback"
    assert t["reasons"] == ["资料里没有答案"]
    assert "data/" in t["suggestedSource"]


def test_claim_complete_reopen_drop_flow(temp_db, monkeypatch):
    _mock_sources(monkeypatch, gaps=[
        {"question": "A 问题", "count": 1, "strict_count": 0, "examples": [], "topics": [], "last_seen": ""},
        {"question": "B 问题", "count": 1, "strict_count": 0, "examples": [], "topics": [], "last_seen": ""},
    ])
    T.generate_tasks()
    a, b = T.list_tasks()

    claimed = T.claim_task(a["id"], "小韦")
    assert claimed["status"] == "claimed" and claimed["assignee"] == "小韦"
    done = T.complete_task(a["id"], "已补 data/36_新文档.txt 并入库")
    assert done["status"] == "done"
    assert "已补" in done["note"]
    # 已完成任务不允许再领取
    with pytest.raises(ValueError):
        T.claim_task(a["id"])
    reopened = T.reopen_task(a["id"])
    assert reopened["status"] == "open" and reopened["assignee"] == ""
    dropped = T.drop_task(b["id"])
    assert dropped["status"] == "dropped"
    # 已忽略也不能领取
    with pytest.raises(ValueError):
        T.claim_task(b["id"])


def test_claim_missing_returns_none(temp_db):
    assert T.claim_task(9999) is None
    assert T.complete_task(9999) is None
    assert T.delete_task(9999) is False


def test_list_filters_and_summary(temp_db, monkeypatch):
    _mock_sources(monkeypatch, gaps=[
        {"question": "三江鼓楼门票", "count": 1, "strict_count": 0, "examples": [], "topics": ["三江"], "last_seen": ""},
        {"question": "融水有什么好吃", "count": 4, "strict_count": 2, "examples": [], "topics": [], "last_seen": ""},
    ])
    T.generate_tasks()
    tasks = T.list_tasks()
    # 高优先级(次数多+确定缺口)排前
    assert tasks[0]["question"] == "融水有什么好吃"
    assert tasks[0]["priority"] == "high"
    # 关键词过滤
    hit = T.list_tasks(keyword="三江")
    assert len(hit) == 1 and "三江" in hit[0]["title"]
    # 状态过滤
    assert T.list_tasks(status="done") == []
    s = T.summary()
    assert s["open"] == 2 and s["total"] == 2
    assert T.delete_task(tasks[0]["id"]) is True
    assert T.summary()["total"] == 1


def test_generate_with_empty_sources(temp_db, monkeypatch):
    _mock_sources(monkeypatch)
    res = T.generate_tasks()
    assert res == {"created": 0, "updated": 0, "total": 0, "summary": T.summary()}
