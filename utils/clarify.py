"""
行前追问(ask_user)的规范化与文本渲染。

工具 ask_user 把模型生成的结构化追问交给上层渲染成卡片, 模型输出并不可信:
问题/选项可能为空、重复或超长。这里集中做清洗与数量上限, 并提供:
- normalize_clarify: 清洗为前端卡片可直接消费的 {intro, questions}
- clarify_as_text: 把追问渲染成纯文本, 用于落库的 assistant 消息内容与后续模型上下文
"""
from typing import Any

from langgraph.errors import GraphBubbleUp

MAX_INTRO_LEN = 120
MAX_QUESTIONS = 4
MAX_QUESTION_LEN = 80
MAX_OPTIONS = 4
MAX_OPTION_LEN = 16


class ClarifyRequested(GraphBubbleUp):
    """
    ask_user 工具用它中止本轮 ReAct 循环, 并携带追问 JSON。

    必须继承 GraphBubbleUp: ToolNode 对普通异常会转成"工具报错"的 ToolMessage 让模型继续,
    只有 GraphBubbleUp 会原样向上冒泡。子智能体节点捕获它后把追问交回父图流式输出,
    彻底停下本轮(不会在追问之后再调用一次模型去排行程)。
    """
    def __init__(self, payload_json: str):
        super().__init__(payload_json)
        self.payload_json = payload_json


def _clean(value: Any, limit: int) -> str:
    """压平空白并截断; 非字符串一律当空, 避免 None/数字把渲染搞崩"""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _as_dict(raw: Any) -> dict | None:
    """工具入参可能是 dict 也可能是 pydantic 模型(取决于调用路径), 统一成 dict"""
    if isinstance(raw, dict):
        return raw
    if hasattr(raw, "model_dump"):
        try:
            data = raw.model_dump()
            return data if isinstance(data, dict) else None
        except Exception:
            return None
    return None


def normalize_clarify(intro: Any = "", questions: Any = None) -> dict | None:
    """
    把模型给出的追问清洗成可展示、可落库的结构; 没有任何有效问题时返回 None,
    调用方据此拒绝发卡片(改为继续正常回答), 而不是给用户弹一张空卡片。
    :param intro: 引导语, 如 "为了帮你排得更合适, 先确认几个问题"
    :param questions: [{question, options, multiple, allow_custom}], 支持 dict / BaseModel
    :return: {"intro": str, "questions": [{"id","question","options","multiple","allowCustom"}]} 或 None
    """
    if not isinstance(questions, (list, tuple)):
        questions = []
    cleaned: list[dict] = []
    seen_questions: set[str] = set()

    for raw in questions:
        item = _as_dict(raw)
        if not item:
            continue
        question = _clean(item.get("question"), MAX_QUESTION_LEN)
        if not question or question in seen_questions:
            continue
        seen_questions.add(question)

        options: list[str] = []
        raw_options = item.get("options")
        if isinstance(raw_options, (list, tuple)):
            for opt in raw_options:
                text = _clean(opt, MAX_OPTION_LEN)
                if text and text not in options:
                    options.append(text)
                if len(options) >= MAX_OPTIONS:
                    break

        # 兼容 pydantic 的 allow_custom 与前端风格的 allowCustom
        allow_custom = item.get("allowCustom", item.get("allow_custom", True))
        cleaned.append({
            "id": f"q{len(cleaned) + 1}",
            "question": question,
            "options": options,
            "multiple": bool(item.get("multiple", False)),
            "allowCustom": bool(allow_custom),
        })
        if len(cleaned) >= MAX_QUESTIONS:
            break

    if not cleaned:
        return None
    return {"intro": _clean(intro, MAX_INTRO_LEN), "questions": cleaned}


def clarify_as_text(payload: Any) -> str:
    """
    把追问渲染成纯文本(引导语 + 编号问题 + 选项), 作为助手消息内容落库,
    下一轮模型看到这段历史时能理解用户在回答什么。
    """
    if not isinstance(payload, dict):
        return ""
    lines: list[str] = []
    intro = _clean(payload.get("intro"), MAX_INTRO_LEN)
    if intro:
        lines.append(intro)
    for idx, q in enumerate(payload.get("questions") or [], 1):
        if not isinstance(q, dict):
            continue
        lines.append(f"{idx}. {q.get('question', '')}")
        options = [o for o in (q.get("options") or []) if isinstance(o, str) and o]
        if options:
            hint = "（可多选）" if q.get("multiple") else ""
            lines.append(f"   选项{hint}：" + " / ".join(options))
    return "\n".join(lines).strip()
