"""
第二批集成接线回归:
1. /chat 传入的长期偏好(user_context) 必须以 system 消息置于最前, 且不污染历史
2. remember_preference 工具依赖 current_user_id: 有上下文才落库, 无上下文明确提示失败
3. lookup_attraction / get_season_guide 工具输出带数据口径提示

运行: pytest tests/test_context_injection.py -v
"""
import pytest

from agent.multi_agent import MultiAgentService
from agent.tools.agent_tools import get_season_guide, lookup_attraction, remember_preference
from utils import chat_history, preferences
from utils.stream_guard import iter_with_watchdog
from utils.user_context import current_user_id


class FakeGraph:
    def __init__(self):
        self.input = None

    def stream(self, input_dict, **kwargs):
        self.input = input_dict
        return iter([])


def _service():
    fake = FakeGraph()
    service = MultiAgentService.__new__(MultiAgentService)
    service.graph = fake
    return service, fake


def test_execute_stream_prepends_user_context_as_system():
    service, fake = _service()
    history = [{"role": "user", "content": "之前的问题"},
               {"role": "assistant", "content": "之前的回答"}]
    list(service.execute_stream("这次问什么", history, user_context="【用户长期偏好】\n- 预算：人均 500 元"))
    msgs = fake.input["messages"]
    assert msgs[0]["role"] == "system"
    assert "人均 500 元" in msgs[0]["content"]
    assert [m["role"] for m in msgs[1:]] == ["user", "assistant", "user"]
    assert msgs[-1] == {"role": "user", "content": "这次问什么"}


def test_execute_stream_without_context_keeps_messages_clean():
    service, fake = _service()
    list(service.execute_stream("你好", None))
    assert [m["role"] for m in fake.input["messages"]] == ["user"]


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "ctx.db"))
    chat_history._init_db()
    return chat_history


def test_remember_preference_requires_user_context(temp_db):
    tok = current_user_id.set(None)
    try:
        out = remember_preference.invoke({"key": "budget", "value": "人均 500 元"})
    finally:
        current_user_id.reset(tok)
    assert "无法识别用户身份" in out
    assert preferences.list_preferences(1) == []


def test_remember_preference_saves_for_current_user(temp_db):
    tok = current_user_id.set(7)
    try:
        out = remember_preference.invoke({"key": "diet", "value": "不吃辣"})
    finally:
        current_user_id.reset(tok)
    assert "已记住长期偏好" in out
    assert preferences.preference_map(7) == {"diet": "不吃辣"}


def test_remember_preference_rejects_unknown_key(temp_db):
    tok = current_user_id.set(7)
    try:
        out = remember_preference.invoke({"key": "favorite_color", "value": "绿"})
    finally:
        current_user_id.reset(tok)
    assert "未知" in out and "budget" in out
    assert preferences.list_preferences(7) == []


def test_lookup_and_season_tools_include_source_note():
    text = lookup_attraction.invoke({"name": "龙潭公园"})
    assert "龙潭公园" in text and "数据截至" in text
    season_text = get_season_guide.invoke({})
    assert "柳州当季参考" in season_text


# ---------------- 回归: 看门狗线程 + 工具读不到用户身份 ----------------

def test_watchdog_worker_inherits_caller_context():
    """iter_with_watchdog 的后台线程必须继承调用方 ContextVar, 否则工具读不到 current_user_id"""
    tok = current_user_id.set(42)
    try:
        events = list(iter_with_watchdog(lambda: iter([("answer", current_user_id.get())])))
    finally:
        current_user_id.reset(tok)
    assert ("answer", 42) in events


def test_execute_stream_user_id_visible_to_tools(temp_db):
    """execute_stream(user_id=...) 在生成器内 set, 工具在真实执行线程里能写入当前用户偏好"""
    captured = {}

    class ToolGraph:
        def stream(self, input_dict, **kwargs):
            captured["uid"] = current_user_id.get()
            captured["tool_out"] = remember_preference.invoke(
                {"key": "diet", "value": "不吃香菜"}
            )
            return iter([])

    service = MultiAgentService.__new__(MultiAgentService)
    service.graph = ToolGraph()
    list(service.execute_stream("记住我不吃香菜", user_id=9))

    assert captured["uid"] == 9
    assert "已记住长期偏好" in captured["tool_out"]
    assert preferences.preference_map(9) == {"diet": "不吃香菜"}
    # 流结束后恢复默认 None, 不把上一个请求的用户身份泄漏给后续请求
    assert current_user_id.get() is None


def test_watchdog_runs_execute_stream_with_user_id(temp_db):
    """与 /chat 完全一致的链路: 看门狗后台线程里跑 execute_stream, 工具仍能写入当前用户偏好"""
    outputs = []

    class ToolGraph:
        def stream(self, input_dict, **kwargs):
            outputs.append(remember_preference.invoke({"key": "diet", "value": "不吃香菜"}))
            return iter([])

    service = MultiAgentService.__new__(MultiAgentService)
    service.graph = ToolGraph()
    events = list(iter_with_watchdog(
        lambda: service.execute_stream("记住我不吃香菜", user_id=11)
    ))
    assert events == []
    assert outputs and "已记住长期偏好" in outputs[0]
    assert preferences.preference_map(11) == {"diet": "不吃香菜"}
    assert current_user_id.get() is None


def test_execute_stream_without_user_id_leaves_context_unset(temp_db):
    seen = {}

    class ProbeGraph:
        def stream(self, input_dict, **kwargs):
            seen["uid"] = current_user_id.get()
            return iter([])

    service = MultiAgentService.__new__(MultiAgentService)
    service.graph = ProbeGraph()
    list(service.execute_stream("你好"))
    assert seen["uid"] is None
