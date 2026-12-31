from typing import Annotated, Any, Callable, Literal
from typing_extensions import TypedDict
import json

from pydantic import BaseModel
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

from model.factory import chat_model
from rag.rag_service import NO_HIT_MARK
from utils.clarify import ClarifyRequested
from utils.logger_handler import logger
from utils.prompt_loader import (load_tour_prompt, load_food_prompt,
                                 load_itinerary_prompt, load_chitchat_prompt, load_router_prompt)
from agent.tools.agent_tools import (rag_summarize, get_weather, get_user_location,
                                      get_current_date, list_documents, view_document,
                                      search_places, search_nearby, web_search, emit_itinerary, ITINERARY_MARK,
                                      lookup_attraction, get_season_guide, remember_preference,
                                      ask_user, ASK_USER_MARK)
from agent.tools.middleware import monitor_tool, log_before_model
from utils.user_context import current_user_id

# 携带的上下文记忆条数: 只取最近N条历史消息, 防止上下文过长
MAX_HISTORY_MESSAGES = 10
# 触发摘要压缩的历史条数阈值: 超过后把窗口外的旧消息滚动压缩成一条摘要
COMPRESS_THRESHOLD = 14

# 滚动摘要的压缩提示词: 强调保留事实性信息, 丢弃无信息量内容
SUMMARY_PROMPT = """你是旅行顾问的对话记录员。请把下面的对话内容压缩成要点摘要, 作为后续对话的长期记忆。
要求:
1. 必须保留事实性信息: 出行日期与天数、同行人、出发城市、预算、兴趣偏好、已推荐的景点/美食/路线、已得出的结论
2. 每条要点必须注明信息来源, 写清是"用户"说的还是"助手"说的, 例如"用户告知国庆节带父母出行3天", 严禁把用户陈述记成助手举例
3. 助手向用户提出的追问和用户给出的回答必须成对保留, 尤其是用户选择/确认过的偏好(如"用户选择两日游、慢节奏")
4. 丢弃寒暄、重复和无信息量的内容
5. 用简洁的中文条目输出, 总长度不超过300字
6. 只输出摘要本身, 不要任何开场白或解释

{conversation}
"""


class MultiAgentState(TypedDict):
    """多智能体全局状态:
    - messages: 对话历史, 带 add_messages 注解, 各节点返回的消息会追加进列表
    - intent: 路由结果, 不带注解, 谁返回就整体覆盖
    - forced_intent: 用户在回答上轮追问时由上层锁定的意图, 非空时跳过路由分类
    """
    messages: Annotated[list[AnyMessage], add_messages]
    intent: str
    forced_intent: str


class RouterIntent(BaseModel):
    """路由节点的结构化输出: 强制模型四选一"""
    intent: Literal["tour_qa", "food_qa", "itinerary", "chitchat"]


# 子图节点名 -> 意图名。路由此刻已经决定了走哪个子图, 直接由命名空间反推意图,
# 比再解析一次路由输出可靠(路由走的是 with_structured_output, 不产生可见 token)
NODE_TO_INTENT = {
    "tour_agent": "tour_qa",
    "food_agent": "food_qa",
    "itinerary_agent": "itinerary",
    "chitchat_agent": "chitchat",
}


# ============ 路由节点: 用结构化输出做一次轻量意图分类 ============
router_llm = chat_model.with_structured_output(RouterIntent)


def _previous_assistant_text(messages: list) -> str:
    """
    取当前提问之前最近的一条助手消息文本(截断), 供路由判断用户是否在回答上一轮追问。
    例如助手问过"打算玩几天"后用户只回"两日游，带爸妈", 没有上下文会被误判成闲聊。
    向前跳过连续的用户消息: 上一轮回答中断后用户重发/补充回答时, 助手追问并不是紧邻的倒数第二条,
    仍应把那张追问带进分类上下文, 否则"两日游"这类短回答会被当成新的闲聊。
    """
    for prev in reversed(messages[:-1]):
        if isinstance(prev, dict):
            role, content = prev.get("role", ""), prev.get("content", "")
        else:
            role, content = getattr(prev, "type", ""), getattr(prev, "content", "")
        if role not in ("assistant", "ai"):
            continue
        text = content if isinstance(content, str) else _extract_text(content)
        return (text or "").strip()[:600]
    return ""


def router_node(state: MultiAgentState):
    # 用户在回答上一轮追问卡片: 上层已校验并锁定原智能体, 不再多花一次分类调用
    forced = state.get("forced_intent")
    if forced in NODE_TO_INTENT.values():
        logger.info(f"[router]沿用上一轮追问意图: {forced}")
        return {"intent": forced}

    messages = state["messages"]
    last_user = messages[-1].content
    context = _previous_assistant_text(messages)
    payload = (
        f"上一轮助手的话：{context}\n\n用户最新输入：{last_user}"
        if context else last_user
    )
    try:
        result = router_llm.invoke([
            ("system", load_router_prompt()),
            ("user", payload),
        ])
        logger.info(f"[router]意图分类结果: {result.intent}")
        return {"intent": result.intent}
    except Exception as e:
        # 解析失败兜底: chitchat Agent 不依赖外部工具, 空回答代价最小,
        # 避免把"今天心情不好"这类纯闲聊强行路由到 tour_qa 编景点
        logger.error(f"[router]意图分类失败, 兜底为 chitchat: {e}")
        return {"intent": "chitchat"}

def route_by_intent(state: MultiAgentState) -> str:
    """条件边: intent 字符串直接映射到子 Agent 节点名"""
    return state["intent"]


# ============ 四个专职子 Agent: 各自独立的工具与静态专属提示词 ============
_DOC_TOOLS = [list_documents, view_document]   # 所有子 Agent 共享的文档浏览工具

tour_agent = create_agent(
    model=chat_model,
    system_prompt=load_tour_prompt(),
    tools=[rag_summarize, lookup_attraction, get_season_guide, remember_preference,
           get_weather, get_user_location, search_places, search_nearby,
           web_search, ask_user] + _DOC_TOOLS,
    middleware=[monitor_tool, log_before_model],
)

food_agent = create_agent(
    model=chat_model,
    system_prompt=load_food_prompt(),
    tools=[rag_summarize, get_season_guide, remember_preference, get_user_location,
           search_places, search_nearby, web_search, ask_user] + _DOC_TOOLS,
    middleware=[monitor_tool, log_before_model],
)

itinerary_agent = create_agent(
    model=chat_model,
    system_prompt=load_itinerary_prompt(),
    tools=[rag_summarize, lookup_attraction, get_season_guide, remember_preference,
           get_current_date, get_weather, get_user_location,
           search_places, search_nearby, emit_itinerary, ask_user] + _DOC_TOOLS,
    middleware=[monitor_tool, log_before_model],
)

chitchat_agent = create_agent(
    model=chat_model,
    system_prompt=load_chitchat_prompt(),
    tools=[get_weather] + _DOC_TOOLS,
    middleware=[monitor_tool, log_before_model],
)


def _make_agent_node(agent, name: str) -> Callable:
    """把编译好的 create_agent 子图包装成 StateGraph 节点
    config: LangGraph 注入的 RunnableConfig, 必须透传给子Agent,
    否则子Agent内部的思考/工具步骤不会向上传播到父图的流式输出
    """
    def node(state: MultiAgentState, config):
        try:
            result = agent.invoke({"messages": state["messages"]}, config=config)
        except ClarifyRequested as e:
            # 追问: 子智能体在调用 ask_user 时已中止本轮循环(不会再调模型排行程),
            # 这里把追问包成一条标记消息交回父图流, 由 execute_stream 识别并下发 clarify 事件
            return {"messages": [AIMessage(content=f"{ASK_USER_MARK}{e.payload_json}")]}
        return {"messages": result["messages"]}
    node.__name__ = name
    return node


def _extract_text(content: Any) -> str:
    """
    从模型流式片段中提取可展示文本:
    - 纯文本: 原样返回
    - 结构化内容块(部分模型返回 [{"type": "text", "text": "..."}]): 拼接文本块, 忽略图片等非文本块
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") in (None, "text"):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


class MultiAgentService:
    """意图路由 + 四子智能体编排:
    START -> router -> (tour_agent | food_agent | itinerary_agent | chitchat_agent) -> END
    """

    def __init__(self):
        graph = StateGraph(MultiAgentState)
        graph.add_node("router", router_node)
        graph.add_node("tour_agent", _make_agent_node(tour_agent, "tour_agent"))
        graph.add_node("food_agent", _make_agent_node(food_agent, "food_agent"))
        graph.add_node("itinerary_agent", _make_agent_node(itinerary_agent, "itinerary_agent"))
        graph.add_node("chitchat_agent", _make_agent_node(chitchat_agent, "chitchat_agent"))

        graph.add_edge(START, "router")
        graph.add_conditional_edges("router", route_by_intent, {
            "tour_qa": "tour_agent",
            "food_qa": "food_agent",
            "itinerary": "itinerary_agent",
            "chitchat": "chitchat_agent",
        })
        for name in ("tour_agent", "food_agent", "itinerary_agent", "chitchat_agent"):
            graph.add_edge(name, END)
        self.graph = graph.compile()

    def compress_history(self, history: list[dict], cache: dict | None = None):
        """
        滚动摘要压缩: 历史超过阈值时, 把"最近N条"之外的旧消息压缩成一条system摘要,
        与最近N条原文拼接返回, 用极小的token代价保住全部历史要点
        :param history: 当前会话的历史消息列表(不含本次输入)
        :param cache: 摘要缓存 {"summary": 已有摘要文本, "count": 已被摘要覆盖的消息条数}
        :return: (压缩后的消息列表, 新缓存)
        """
        cache = cache or {"summary": None, "count": 0}

        # 未超阈值: 原样返回, 不做任何压缩
        if len(history) <= COMPRESS_THRESHOLD:
            return history, cache

        split = len(history) - MAX_HISTORY_MESSAGES
        recent = history[split:]                    # 最近N条原文, 逐字保留
        new_part = history[cache["count"]:split]    # 尚未被摘要覆盖的旧消息

        # 摘要已是最新则直接复用缓存, 否则增量压缩: 旧摘要 + 新落入窗口外的消息
        if cache["summary"] and not new_part:
            summary = cache["summary"]
            logger.debug("[multi_agent]复用缓存摘要(窗口外无新增消息)")
        else:
            summary = self._summarize(cache["summary"], new_part)
            if not summary:
                # 摘要调用失败: 退回纯截断模式, 缓存保持不变, 下轮自动重试
                return recent, cache
            cache = {"summary": summary, "count": split}

        compressed = [{"role": "system",
                       "content": f"以下是本次对话此前内容的摘要：\n{summary}"}] + recent
        return compressed, cache

    def _summarize(self, prev_summary: str | None, messages: list[dict]) -> str:
        """
        调用LLM做滚动压缩: 有旧摘要时把"旧摘要+新增消息"再压一次, 否则直接压缩新增消息
        :param prev_summary: 上一次的摘要文本, None表示首次压缩
        :param messages: 需要并入摘要的消息列表
        :return: 新摘要文本, 失败返回空串
        """
        conversation = "\n".join(
            f"{'用户' if m['role'] == 'user' else '助手'}：{m['content']}" for m in messages
        )
        if prev_summary:
            conversation = f"已有摘要：\n{prev_summary}\n\n新增对话：\n{conversation}"
        try:
            response = chat_model.invoke(SUMMARY_PROMPT.format(conversation=conversation))
            summary = response.content.strip()
            logger.info(f"[multi_agent]生成滚动摘要: {summary}")
            return summary
        except Exception as e:
            logger.error(f"[multi_agent]摘要压缩失败, 本轮退回截断模式: {e}")
            return ""

    def execute_stream(self, query: str, history: list[dict] | None = None,
                       file_context: str | None = None, forced_intent: str | None = None,
                       user_context: str | None = None, user_id: int | None = None):
        """
        执行多智能体, 支持携带历史对话实现上下文记忆
        :param query: 当前用户输入
        :param history: 当前会话的历史消息列表, 格式 [{"role": "user"/"assistant", "content": xxx}, ...]
        :param file_context: 用户上传文件解析后的文本内容, 会作为额外上下文拼进 user message
        :param forced_intent: 用户在回答上一轮追问时锁定的意图(如 itinerary), 传入则跳过路由分类
        :param user_context: 用户长期偏好等跨会话上下文(来自「我的偏好」), 作为 system 消息置于最前
        :param user_id: 当前登录用户 id; 在生成器内写入 current_user_id, 供 remember_preference 等工具读取
                        (不能只在 HTTP 层 set: 流式生成器由看门狗后台线程消费, 新线程不继承外层 ContextVar)
        :return: (kind, text) 二元组流
                 kind="answer"   最终回答正文(逐 token)
                 kind="thinking" 思考过程(模型前置规划 / 工具返回)
                 kind="demote"   修正帧: 之前误作为回答发出的文本其实是思考, 前端需收回
                 kind="itinerary" 行程卡片的结构化 JSON
                 kind="clarify"  向用户追问的结构化 JSON(本轮到此暂停, 等待用户回答)
                 kind="trace"    内部埋点帧(意图/工具名/是否检索无命中), 只给上层统计, 不下发前端
        """
        token = current_user_id.set(user_id) if user_id is not None else None
        try:
            yield from self._execute_stream(
                query, history=history, file_context=file_context,
                forced_intent=forced_intent, user_context=user_context,
            )
        finally:
            if token is not None:
                current_user_id.reset(token)

    def _execute_stream(self, query: str, history: list[dict] | None = None,
                        file_context: str | None = None, forced_intent: str | None = None,
                        user_context: str | None = None):
        # 把文件上下文拼进当前 user message, 让模型在回答时能看到
        if file_context:
            query = (
                f"[用户上传的参考资料]\n{file_context}\n\n"
                f"[用户的问题]\n{query}"
            )

        # 注意: 此处绝不能再截断! 历史长度/压缩策略由compress_history统一负责,
        # 若在这里取[-N:]会把位于列表开头的摘要system消息切掉(双重截断bug)
        messages = (history or []) + [
            {"role": "user", "content": query}
        ]
        # 长期偏好放在最前, 在历史摘要之前; 内容里已注明「不是本轮刚说的」, 避免模型误当成本轮输入
        if user_context:
            messages = [{"role": "system", "content": user_context}] + messages
        # 诊断日志: 首条为system说明摘要已随行, 若为user说明压缩未触发或被截断
        logger.info(f"[multi_agent]发送模型{len(messages)}条消息, 首条: [{messages[0]['role']}]")

        # stream_mode="messages": 逐 token 透传子Agent内部模型的生成片段
        # subgraphs=True: 否则子Agent整个节点跑完才有一次输出
        #
        # 归类策略(逐 token 直发 + demote 修正):
        # ReAct 智能体里, 模型调用工具前会先输出一段"规划思考", 与 tool_call 在同一条 AI 消息中,
        # 而文本 token 一定先于 tool_call token 到达 —— 因此逐 token 阶段无法预判"这段文字最终是不是思考"。
        # 为保留"回答逐字打字机"体验, 文本先按 answer 直发; 一旦同一条消息内出现 tool_call 信号,
        # 就补发 demote 帧, 让前端把这段文字从回答区收回到思考区。
        current_id = None            # 当前模型消息ID, 用于识别"换了一条消息"
        answer_buf: list[str] = []   # 当前消息已作为"回答"发出的文本(供 demote 收回用)
        thinking = False             # 当前消息是否已判定为"思考"(即发起了工具调用)
        intent_sent = False          # 意图只需要上报一次

        initial_state: dict = {"messages": messages}
        if forced_intent in NODE_TO_INTENT.values():
            initial_state["forced_intent"] = forced_intent

        for ns, (chunk, _metadata) in self.graph.stream(
            initial_state, stream_mode="messages", subgraphs=True
        ):
            # ns 为空表示事件来自父图(含 router 的结构化分类输出与子Agent节点回填的消息),
            # 通常不应展示给用户; 唯一例外是追问标记消息(ask_user 结束时由节点回填),
            # 以及强制锁定意图时的 trace 帧——所以先识别追问标记再跳过
            if not ns:
                if isinstance(chunk, AIMessage):
                    marker_text = _extract_text(chunk.content)
                    if marker_text.startswith(ASK_USER_MARK):
                        yield ("trace", json.dumps({"tool": "ask_user"}, ensure_ascii=False))
                        yield ("clarify", marker_text[len(ASK_USER_MARK):])
                        return
                continue

            # 命名空间首段是子图节点名(带运行期 UUID 后缀), 据此反推本轮意图, 供问询埋点使用
            if not intent_sent:
                node = str(ns[0]).split(":")[0]
                if node in NODE_TO_INTENT:
                    intent_sent = True
                    yield ("trace", json.dumps(
                        {"intent": NODE_TO_INTENT[node]}, ensure_ascii=False))

            # 工具返回的是"思考素材", 归入思考过程而非最终回答
            if isinstance(chunk, ToolMessage):
                current_id = None
                thinking = False
                answer_buf = []
                text = _extract_text(chunk.content)
                tool_name = getattr(chunk, "name", None)
                if tool_name:
                    yield ("trace", json.dumps({"tool": tool_name}, ensure_ascii=False))
                # RAG 检索完全无命中 => 资料缺口, 埋点单独记一笔(不下发前端)
                if text.startswith(NO_HIT_MARK):
                    yield ("trace", json.dumps({"no_hit": True}, ensure_ascii=False))
                # 行程卡片工具: 交出结构化数据, 由上层落库并作为独立事件下发,
                # 既不进思考区也不进回答正文
                if text.startswith(ITINERARY_MARK):
                    yield ("itinerary", text[len(ITINERARY_MARK):])
                    continue
                if text:
                    yield ("thinking", f"\n【工具返回】{text}\n")
                continue

            text = _extract_text(chunk.content)
            msg_id = getattr(chunk, "id", None)

            # 新一条模型消息开始: 重置当前消息状态
            if msg_id != current_id:
                current_id = msg_id
                answer_buf = []
                thinking = False

            if text:
                if thinking:
                    yield ("thinking", text)
                else:
                    answer_buf.append(text)
                    yield ("answer", text)

            # 该消息发起了工具调用 => 它此前输出的文本其实是规划思考,
            # 先发 demote 让前端把这部分从回答区收回折叠区
            has_tool = bool(getattr(chunk, "tool_call_chunks", None)) or bool(
                getattr(chunk, "tool_calls", None)
            )
            if has_tool and not thinking:
                thinking = True
                if answer_buf:
                    yield ("demote", "".join(answer_buf))
                    answer_buf = []


if __name__ == '__main__':
    service = MultiAgentService()

    for question in ["柳州有哪些必去的景点", "推荐几家正宗的螺蛳粉店", "帮我规划一个柳州两日游", "今天天气怎么样"]:
        print(f"\n{'=' * 20} 用户: {question} {'=' * 20}")
        for kind, chunk in service.execute_stream(question):
            tag = {"answer": "回答", "thinking": "思考", "demote": "收回"}.get(kind, kind)
            print(f"[{tag}] {chunk}", end="", flush=True)
