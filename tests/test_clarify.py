"""
决策前追问(ask_user)的测试

覆盖:
1. utils.clarify.normalize_clarify —— 模型输出的清洗、去重与数量上限
2. utils.clarify.clarify_as_text —— 落库/历史文本渲染
3. utils.chat_history —— 追问卡片持久化、旧库迁移、"仅认最新追问"的意图锁定
4. MultiAgentService.execute_stream / router_node —— 收到追问立即结束流、forced_intent 透传

运行: pytest tests/test_clarify.py -v
说明: 用 tmp_path 临时库 + FakeGraph, 不调用任何模型 API
"""
import json
import sqlite3

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from agent.multi_agent import MultiAgentService, NODE_TO_INTENT, router_node, _previous_assistant_text
from utils import chat_history
from utils.clarify import clarify_as_text, normalize_clarify


# ---------------- 清洗 ----------------

def test_normalize_trims_caps_and_assigns_ids():
    """空问题丢弃、重复问题/选项去重、最多4题4选项、id 顺序生成、含预算题保留"""
    payload = normalize_clarify("  先确认几个问题  ", [
        {"question": "打算玩几天？", "options": ["一日游", "两日游", "两日游", " 三日游 ", "四日游", "五日游"],
         "allow_custom": True},
        {"question": "  ", "options": ["x"]},                       # 空问题丢弃
        {"question": "和谁去？", "options": [], "multiple": True},  # 无选项可接受
        {"question": "人均预算大概多少？", "options": ["500元内", "500-1000元", "1000-2000元", "2000元以上", "不限"]},
        {"question": "第五个问题应被截断？"},
    ])
    assert payload["intro"] == "先确认几个问题"
    assert [q["question"] for q in payload["questions"]] == [
        "打算玩几天？", "和谁去？", "人均预算大概多少？", "第五个问题应被截断？"]
    assert [q["id"] for q in payload["questions"]] == ["q1", "q2", "q3", "q4"]
    assert payload["questions"][0]["options"] == ["一日游", "两日游", "三日游", "四日游"]
    assert payload["questions"][0]["allowCustom"] is True
    assert payload["questions"][1]["multiple"] is True
    assert payload["questions"][2]["options"] == ["500元内", "500-1000元", "1000-2000元", "2000元以上"]


def test_normalize_accepts_pydantic_like_objects():
    """工具链路里传进来的是 pydantic 模型, 需通过 model_dump 归一化"""
    class FakeQuestion:
        def model_dump(self):
            return {"question": "节奏偏好？", "options": ["轻松", "紧凑"],
                    "multiple": False, "allow_custom": False}

    payload = normalize_clarify(None, [FakeQuestion()])
    assert payload == {
        "intro": "",
        "questions": [{"id": "q1", "question": "节奏偏好？", "options": ["轻松", "紧凑"],
                       "multiple": False, "allowCustom": False}],
    }


@pytest.mark.parametrize("questions", [None, [], "不是列表", [{"question": "   "}], [None, 123]])
def test_normalize_returns_none_without_valid_questions(questions):
    """没有任何有效问题返回 None: 调用方据此不发空卡片"""
    assert normalize_clarify("引导语", questions) is None


# ---------------- 文本渲染 ----------------

def test_clarify_as_text_renders_questions_and_options():
    payload = {"intro": "先确认一下", "questions": [
        {"id": "q1", "question": "玩几天？", "options": ["一日游", "两日游"], "multiple": False},
        {"id": "q2", "question": "兴趣？", "options": ["自然", "人文"], "multiple": True},
    ]}
    lines = clarify_as_text(payload).splitlines()
    assert lines[0] == "先确认一下"
    assert "1. 玩几天？" in lines
    assert "选项：一日游 / 两日游" in [line.strip() for line in lines]
    assert "选项（可多选）：自然 / 人文" in [line.strip() for line in lines]
    assert clarify_as_text(None) == ""


# ---------------- 落库与意图锁定 ----------------

@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "clarify.db"))
    chat_history._init_db()
    return chat_history


def _clarify_payload(intent="itinerary"):
    return {"intro": "先确认一下", "intent": intent, "questions": [
        {"id": "q1", "question": "玩几天？", "options": ["一日游", "两日游"],
         "multiple": False, "allowCustom": True},
    ]}


def _save_clarify(db, session_id, intent="itinerary"):
    payload = _clarify_payload(intent)
    msg_id = db.add_message(
        session_id, "assistant", clarify_as_text(payload),
        clarify_json=json.dumps(payload, ensure_ascii=False),
    )
    return payload, msg_id


def test_clarify_persisted_and_returned_in_history(temp_db):
    """刷新历史时要能恢复追问卡片, 普通消息不携带 clarify 字段"""
    session_id = temp_db.create_session(1)
    temp_db.add_message(session_id, "user", "帮我规划柳州行程")
    payload, msg_id = _save_clarify(temp_db, session_id)

    msgs = temp_db.get_messages(session_id)
    assert "clarify" not in msgs[0]
    assert msgs[1]["id"] == msg_id
    assert msgs[1]["clarify"] == payload
    assert msgs[1]["content"] == clarify_as_text(payload)


def test_resolve_clarify_intent_only_accepts_latest(temp_db):
    """回复最新追问才锁定原意图; 过期卡片/非本会话/用户消息/越权意图一律 None"""
    session_id = temp_db.create_session(1)
    user_id = temp_db.add_message(session_id, "user", "帮我规划柳州行程")
    _, clarify_id = _save_clarify(temp_db, session_id, "itinerary")

    allowed = set(NODE_TO_INTENT.values())
    assert temp_db.resolve_clarify_intent(clarify_id, session_id, allowed) == "itinerary"
    # 意图不在允许范围(或没存意图)时拒绝, 由上层回退普通路由
    assert temp_db.resolve_clarify_intent(clarify_id, session_id, {"food_qa"}) is None
    # 非本会话、用户消息一律拒绝
    assert temp_db.resolve_clarify_intent(clarify_id, session_id + 1, allowed) is None
    assert temp_db.resolve_clarify_intent(user_id, session_id, allowed) is None

    # 用户已作答但回答中断(尚无新的助手回复): 追问仍是最新助手消息, 刷新后重试必须继续锁定意图
    temp_db.add_message(session_id, "user", "两日游，带父母", reply_to=clarify_id)
    assert temp_db.resolve_clarify_intent(clarify_id, session_id, allowed) == "itinerary"

    # 助手已经给出新的回答 => 旧追问卡片真正过期, 不能再被翻出来重新提交
    temp_db.add_message(session_id, "assistant", "好的，按两日游安排")
    assert temp_db.resolve_clarify_intent(clarify_id, session_id, allowed) is None


def test_reply_to_persisted_and_retryable_message(temp_db):
    """用户消息落库 reply_to; 只有末尾且尚无助手回复的用户消息才可重试"""
    session_id = temp_db.create_session(1)
    temp_db.add_message(session_id, "user", "帮我规划三日游")
    _, clarify_id = _save_clarify(temp_db, session_id, "itinerary")
    answer_content = "（回答上面的问题）\n1. 玩几天？：三日游"
    answer_id = temp_db.add_message(session_id, "user", answer_content, reply_to=clarify_id)

    msgs = temp_db.get_messages(session_id)
    assert "replyTo" not in msgs[0]
    assert "replyTo" not in msgs[1]
    assert msgs[-1]["replyTo"] == clarify_id

    assert temp_db.get_retryable_message(answer_id, session_id) == {
        "id": answer_id, "content": answer_content, "reply_to": clarify_id,
    }
    # 不是本会话 / 角色不是用户 / 不是最后一条, 一律不可重试
    assert temp_db.get_retryable_message(answer_id, session_id + 1) is None
    assert temp_db.get_retryable_message(clarify_id, session_id) is None

    # 助手已回复之后, 该用户消息不再允许重试(避免重复发送已完成问答)
    temp_db.add_message(session_id, "assistant", "好的，已按三日游安排")
    assert temp_db.get_retryable_message(answer_id, session_id) is None


def test_init_db_backfills_reply_to_for_existing_clarify_answers(tmp_path, monkeypatch):
    """旧库没有 reply_to 列: 迁移时新增列, 并按'（回答上面的问题）'回填所回答的追问ID"""
    path = tmp_path / "legacy_reply.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
        "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, user_id INTEGER)"
    )
    conn.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL, "
        "role TEXT NOT NULL, content TEXT NOT NULL, files_json TEXT, created_at TEXT NOT NULL, "
        "process TEXT, itinerary_id INTEGER, clarify_json TEXT)"
    )
    conn.execute("INSERT INTO sessions(id,title,created_at,updated_at,user_id) VALUES (1,'t','x','x',1)")
    payload = json.dumps(_clarify_payload("itinerary"), ensure_ascii=False)
    conn.execute(
        "INSERT INTO messages(id,session_id,role,content,clarify_json,created_at) "
        "VALUES (1,1,'assistant','先确认一下',?,'x')", (payload,)
    )
    conn.execute(
        "INSERT INTO messages(id,session_id,role,content,created_at) "
        "VALUES (2,1,'user','（回答上面的问题）\\n1. 玩几天？：两日游','x')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(chat_history, "DB_PATH", str(path))
    chat_history._init_db()

    conn = sqlite3.connect(path)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(messages)")]
    row = conn.execute("SELECT reply_to FROM messages WHERE id = 2").fetchone()
    conn.close()
    assert "reply_to" in columns
    assert row[0] == 1


def test_init_db_migrates_old_messages_table(tmp_path, monkeypatch):
    """旧库(没有 clarify_json 列)启动时自动加列, 不影响存量消息"""
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
        "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL, "
        "role TEXT NOT NULL, content TEXT NOT NULL, files_json TEXT, created_at TEXT NOT NULL)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(chat_history, "DB_PATH", str(path))
    chat_history._init_db()

    conn = sqlite3.connect(path)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(messages)")]
    conn.close()
    assert "clarify_json" in columns


# ---------------- 流式行为与路由 ----------------

ASK = "__ASK_USER__"


def test_execute_stream_stops_after_clarify_and_passes_forced_intent():
    """追问工具中止本轮后, 节点回填标记消息: 必须在父图流里识别为 clarify 并立刻结束"""
    payload = {"intro": "先确认", "questions": [
        {"id": "q1", "question": "玩几天？", "options": ["一日游", "两日游"]}]}

    class FakeGraph:
        def __init__(self):
            self.input = None
            self.consumed_after_clarify = False

        def stream(self, input_dict, **kwargs):
            self.input = input_dict
            ns = ("itinerary_agent:abc",)
            yield ns, (AIMessageChunk(content="先问清楚再排", id="m1"), {})
            yield ns, (AIMessageChunk(
                content="", id="m1",
                tool_call_chunks=[{"name": "ask_user", "args": "{}", "id": "call1", "index": 0}],
            ), {})
            # ask_user 抛出 ClarifyRequested 后, 子Agent节点捕获并把标记消息回填给父图(命名空间为空)
            yield (), (AIMessage(content=f"{ASK}{json.dumps(payload, ensure_ascii=False)}"), {})
            # 只有消费方继续要下一个 chunk 才会执行到这里
            self.consumed_after_clarify = True
            yield ns, (AIMessageChunk(content="绝不能出现的行程文字", id="m2"), {})

    fake = FakeGraph()
    service = MultiAgentService.__new__(MultiAgentService)
    service.graph = fake

    events = list(service.execute_stream("帮我规划柳州行程", forced_intent="itinerary"))
    kinds = [k for k, _ in events]

    # 追问帧恰好一帧且是最后一帧
    assert kinds[-1] == "clarify"
    assert json.loads(events[-1][1]) == payload
    assert fake.consumed_after_clarify is False
    assert not any("绝不能出现" in t for _, t in events)
    # 思考帧(文本)被 demote 收回, 不混进追问正文
    assert "demote" in kinds and "answer" in kinds
    # 意图由子图命名空间反推为 itinerary, 追问工具也计入 trace; forced_intent 透传
    assert ("trace", json.dumps({"intent": "itinerary"}, ensure_ascii=False)) in events
    assert ("trace", json.dumps({"tool": "ask_user"}, ensure_ascii=False)) in events
    assert fake.input["forced_intent"] == "itinerary"
    assert fake.input["messages"][-1] == {"role": "user", "content": "帮我规划柳州行程"}


def test_execute_stream_ignores_unknown_forced_intent():
    """非法 forced_intent 不能注入, 仍走正常路由"""
    captured = {}

    class FakeGraph:
        def stream(self, input_dict, **kwargs):
            captured.update(input_dict)
            return iter([])

    service = MultiAgentService.__new__(MultiAgentService)
    service.graph = FakeGraph()
    list(service.execute_stream("你好", forced_intent="evil_intent"))
    assert "forced_intent" not in captured


def test_router_skips_llm_when_forced_intent():
    """回答追问时锁定原意图, 不再调用分类模型(不需要 messages 也直接返回)"""
    assert router_node({"messages": [], "forced_intent": "itinerary"}) == {"intent": "itinerary"}
    assert router_node({"messages": [], "forced_intent": "tour_qa"}) == {"intent": "tour_qa"}


def test_previous_assistant_text_only_reads_assistant():
    """路由上下文取最近一条助手文本; 连续用户消息之间跳过, 仍能找到之前的助手追问"""
    msgs = [HumanMessage(content="帮我规划柳州行程"), AIMessage(content="打算玩几天？"),
            HumanMessage(content="两日游")]
    assert _previous_assistant_text(msgs) == "打算玩几天？"
    # 纯用户消息(没有任何助手消息)没有上下文
    assert _previous_assistant_text([HumanMessage(content="a"), HumanMessage(content="b")]) == ""
    assert _previous_assistant_text([]) == ""
    # 回答中断后用户重发/补充: 跳过末尾连续的用户消息, 仍把助手追问带进路由上下文
    msgs2 = [HumanMessage(content="帮我规划"), AIMessage(content="打算玩几天？"),
             HumanMessage(content="两日游"), HumanMessage(content="带父母")]
    assert _previous_assistant_text(msgs2) == "打算玩几天？"


def test_router_includes_previous_assistant_context(monkeypatch):
    """用户简短回答追问时, 路由要把上一轮助手的话一起交给分类模型, 否则'两日游'会被判成闲聊"""
    import agent.multi_agent as ma

    captured = {}

    class FakeLLM:
        def invoke(self, messages):
            captured["messages"] = messages
            return ma.RouterIntent(intent="itinerary")

    monkeypatch.setattr(ma, "router_llm", FakeLLM())
    messages = [
        HumanMessage(content="帮我规划柳州行程"),
        AIMessage(content="打算玩几天？\n选项：一日游 / 两日游"),
        HumanMessage(content="两日游"),
    ]
    assert ma.router_node({"messages": messages}) == {"intent": "itinerary"}
    payload = captured["messages"][1][1]
    assert payload.startswith("上一轮助手的话：打算玩几天？")
    assert "用户最新输入：两日游" in payload


def test_ask_user_tool_raises_clarify_signal():
    """ask_user 用 ClarifyRequested(GraphBubbleUp) 中止本轮循环并携带清洗后的 JSON;
    无效问题不抛出, 返回提示让模型继续正常回答"""
    from agent.tools.agent_tools import ask_user
    from utils.clarify import ClarifyRequested

    with pytest.raises(ClarifyRequested) as exc_info:
        ask_user.invoke({"intro": "先确认", "questions": [
            {"question": "玩几天？", "options": ["一日游", "两日游"]}]})
    data = json.loads(exc_info.value.payload_json)
    assert data["intro"] == "先确认"
    assert data["questions"][0]["id"] == "q1"
    assert data["questions"][0]["options"] == ["一日游", "两日游"]

    bad = ask_user.invoke({"intro": "", "questions": []})
    assert isinstance(bad, str) and "无效" in bad
