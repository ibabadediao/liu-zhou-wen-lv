"""
答案反馈(点赞/点踩)的测试

覆盖:
1. utils.analytics.normalize_reasons —— 原因码白名单与上限
2. utils.chat_history.save_feedback —— 归属校验、覆盖而非叠加、带出原始提问
3. utils.chat_history.get_feedback_analytics —— 好评率、原因分布、评测集候选
4. utils.chat_history.get_messages —— 历史消息能带出已有反馈

运行: pytest tests/test_feedback.py -v
说明: 用 tmp_path 下的临时库, 不碰真实 data/chat_history.db
"""
import pytest

from utils import chat_history
from utils.analytics import normalize_reasons


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "feedback.db"))
    chat_history._init_db()
    return chat_history


def _make_qa(db, user_id=1, query="柳州文庙门票多少钱", answer="文庙免费开放"):
    """建一条 用户提问 + 助手回答, 返回 (session_id, user_msg_id, assistant_msg_id)"""
    session_id = db.create_session(user_id)
    user_msg_id = db.add_message(session_id, "user", query)
    assistant_msg_id = db.add_message(session_id, "assistant", answer)
    return session_id, user_msg_id, assistant_msg_id


# ---------------- 原因码校验 ----------------

def test_normalize_reasons_filters_unknown_and_dedupes():
    """未知码丢弃而不是报错: 前端版本不一致不该让用户提交失败"""
    out = normalize_reasons(["missing", "missing", "不存在的码", "wrong"], -1)
    assert out == ["missing", "wrong"]


def test_normalize_reasons_caps_length():
    codes = ["wrong", "missing", "outdated", "off_topic", "unclear"]
    assert len(normalize_reasons(codes, -1)) == 4


def test_normalize_reasons_empty_for_positive_rating():
    """点赞不需要原因, 即使提交了也不存"""
    assert normalize_reasons(["wrong"], 1) == []


# ---------------- 落库与归属 ----------------

def test_save_feedback_stores_original_question(temp_db):
    """反馈必须带出用户问的是什么, 否则看板上只有一条孤零零的踩"""
    _, _, msg_id = _make_qa(temp_db)
    saved = temp_db.save_feedback(msg_id, 1, -1, ["missing"], "资料里没有门票信息")

    assert saved["rating"] == -1
    data = temp_db.get_feedback_analytics(days=7)
    assert data["total"] == 1
    assert data["recent"][0]["query"] == "柳州文庙门票多少钱"
    assert data["recent"][0]["comment"] == "资料里没有门票信息"
    assert data["recent"][0]["reasonLabels"] == ["资料里没有答案"]


def test_save_feedback_rejects_other_users_message(temp_db):
    """不能通过 message_id 评价别人的回答, 否则可用来探测他人对话"""
    _, _, msg_id = _make_qa(temp_db, user_id=1)
    assert temp_db.save_feedback(msg_id, 2, -1, []) is None
    assert temp_db.get_feedback_analytics(days=7)["total"] == 0


def test_save_feedback_rejects_user_message(temp_db):
    """只能评价助手回答, 给用户自己的提问点赞没有意义"""
    _, user_msg_id, _ = _make_qa(temp_db)
    assert temp_db.save_feedback(user_msg_id, 1, 1, []) is None


def test_save_feedback_rejects_missing_message(temp_db):
    assert temp_db.save_feedback(999999, 1, 1, []) is None


def test_save_feedback_overwrites_instead_of_appending(temp_db):
    """用户改主意(先踩后赞)应覆盖, 否则好评率会被同一条回答重复计算"""
    _, _, msg_id = _make_qa(temp_db)
    temp_db.save_feedback(msg_id, 1, -1, ["wrong"], "答错了")
    temp_db.save_feedback(msg_id, 1, 1, [], "")

    data = temp_db.get_feedback_analytics(days=7)
    assert data["total"] == 1
    assert data["up"] == 1
    assert data["down"] == 0
    assert data["reason_counts"] == []


# ---------------- 历史消息回显 ----------------

def test_get_messages_returns_id_and_feedback(temp_db):
    """刷新会话后按钮要显示"已反馈", 所以历史消息必须带出反馈状态"""
    session_id, _, msg_id = _make_qa(temp_db)
    temp_db.save_feedback(msg_id, 1, -1, ["outdated"], "")

    msgs = temp_db.get_messages(session_id)
    assistant = msgs[-1]
    assert assistant["id"] == msg_id
    assert assistant["feedback"]["rating"] == -1
    assert assistant["feedback"]["reasons"] == ["outdated"]
    # 没有反馈的消息不带空对象, 前端好判断
    assert "feedback" not in msgs[0]


# ---------------- 统计分析 ----------------

def test_feedback_analytics_counts_and_rate(temp_db):
    _, _, m1 = _make_qa(temp_db, query="文庙门票多少钱")
    _, _, m2 = _make_qa(temp_db, query="程阳八寨怎么去")
    _, _, m3 = _make_qa(temp_db, query="螺蛳粉哪家好吃")

    temp_db.save_feedback(m1, 1, -1, ["missing"], "")
    temp_db.save_feedback(m2, 1, -1, ["missing", "outdated"], "")
    temp_db.save_feedback(m3, 1, 1, [], "")

    data = temp_db.get_feedback_analytics(days=7)
    assert data["total"] == 3
    assert data["up"] == 1
    assert data["down"] == 2
    assert data["helpful_rate"] == pytest.approx(0.3333, abs=1e-3)

    counts = {r["code"]: r["count"] for r in data["reason_counts"]}
    assert counts["missing"] == 2
    assert counts["outdated"] == 1

    assert len(data["daily"]) == 7
    assert data["daily"][-1] == {"date": data["daily"][-1]["date"], "up": 1, "down": 2}


def test_feedback_analytics_counts_silent_downvote(temp_db):
    """只点踩不选原因也要能看见, 否则这类反馈会被原因分布完全掩盖"""
    _, _, msg_id = _make_qa(temp_db)
    temp_db.save_feedback(msg_id, 1, -1, [], "")

    data = temp_db.get_feedback_analytics(days=7)
    assert data["silent_down"] == 1
    assert data["reason_counts"] == []


def test_feedback_candidates_only_negative_and_deduped(temp_db):
    """评测集候选只取点踩的提问, 同一问法被踩多次只要一条样本"""
    _, _, m1 = _make_qa(temp_db, query="柳州国际会展中心停车收费")
    _, _, m2 = _make_qa(temp_db, query="柳州国际会展中心停车收费")
    _, _, m3 = _make_qa(temp_db, query="螺蛳粉哪家好吃")

    temp_db.save_feedback(m1, 1, -1, ["missing"], "没有停车信息")
    temp_db.save_feedback(m2, 1, -1, ["missing"], "")
    temp_db.save_feedback(m3, 1, 1, [], "")

    data = temp_db.get_feedback_analytics(days=7)
    assert len(data["candidates"]) == 1
    assert data["candidates"][0]["question"] == "柳州国际会展中心停车收费"
    assert data["candidates"][0]["reasons"] == ["资料里没有答案"]


def test_feedback_negative_clusters_merge_similar_questions(temp_db):
    """
    被踩的相似问法要能合并, 运营看到的是"这类问题答不好"而不是三条零散记录。

    阈值刻意保守(见 utils.analytics.cluster_questions): 只差标点的问法会合并,
    但"文庙要门票吗"这种换了句式的不会硬合 —— 宁可少合, 不可把两件事混成一团。
    """
    for q in ("文庙门票多少钱", "文庙门票多少钱？", "文庙要门票吗"):
        _, _, mid = _make_qa(temp_db, query=q)
        temp_db.save_feedback(mid, 1, -1, ["missing"], "")

    data = temp_db.get_feedback_analytics(days=7)
    clusters = data["negative_clusters"]
    assert len(clusters) == 2
    assert clusters[0]["count"] == 2
    assert "文庙" in clusters[0]["topics"]


def test_feedback_analytics_empty(temp_db):
    data = temp_db.get_feedback_analytics(days=7)
    assert data["total"] == 0
    assert data["helpful_rate"] == 0.0
    assert data["candidates"] == []
    assert len(data["daily"]) == 7
