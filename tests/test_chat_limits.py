"""
对话接口入参限制的测试

覆盖:
1. utils.chat_limits.validate_chat_payload —— 提问长度、文件数量/字段/内容长度的校验与清洗
2. utils.body_limit.BodySizeLimitMiddleware —— Content-Length 快速拒绝、分块传输边收边计数、豁免路径

运行: pytest tests/test_chat_limits.py -v
说明: 全部纯函数/纯 ASGI 测试, 不依赖数据库、模型与真实服务
"""
import asyncio
import json

import pytest

from utils.body_limit import BodySizeLimitMiddleware
from utils.chat_limits import (
    ALLOWED_FILE_FIELDS,
    MAX_FILES,
    MAX_FILE_CHARS,
    MAX_QUERY_CHARS,
    MAX_TOTAL_FILE_CHARS,
    ChatRequestError,
    clean_uploaded_files,
    validate_chat_payload,
)


def _file(name="行程.txt", content="第一天去文庙", **extra):
    item = {"name": name, "file_type": "文本文件", "full_content": content}
    item.update(extra)
    return item


# ---------------- 提问长度 ----------------

def test_query_within_limit_is_stripped():
    query, files = validate_chat_payload("  柳州怎么玩  ", None)
    assert query == "柳州怎么玩"
    assert files == []


def test_query_at_limit_passes_and_over_limit_rejected():
    query, _ = validate_chat_payload("柳" * MAX_QUERY_CHARS, None)
    assert len(query) == MAX_QUERY_CHARS
    with pytest.raises(ChatRequestError) as exc:
        validate_chat_payload("柳" * (MAX_QUERY_CHARS + 1), None)
    assert str(MAX_QUERY_CHARS) in str(exc.value)


def test_query_length_checked_after_strip():
    """首尾空白不算用户输入的长度, 但内部空白照常计数"""
    query, _ = validate_chat_payload(" " * 100 + "柳" * MAX_QUERY_CHARS + " " * 100, None)
    assert len(query) == MAX_QUERY_CHARS


def test_non_string_query_rejected():
    with pytest.raises(ChatRequestError):
        validate_chat_payload(123, None)


def test_empty_query_allowed_when_files_present():
    """只传文件不写字是合法用法, 空文本检查交给接口层按原逻辑处理"""
    query, files = validate_chat_payload("   ", [_file()])
    assert query == ""
    assert len(files) == 1


# ---------------- 文件数量与结构 ----------------

def test_file_count_limit():
    files = [_file(name=f"{i}.txt") for i in range(MAX_FILES)]
    cleaned = clean_uploaded_files(files)
    assert len(cleaned) == MAX_FILES

    with pytest.raises(ChatRequestError) as exc:
        clean_uploaded_files(files + [_file(name="extra.txt")])
    assert str(MAX_FILES) in str(exc.value)


def test_uploaded_files_must_be_list_of_dicts():
    with pytest.raises(ChatRequestError):
        clean_uploaded_files("not-a-list")
    with pytest.raises(ChatRequestError):
        clean_uploaded_files(["not-a-dict"])
    with pytest.raises(ChatRequestError):
        clean_uploaded_files([_file(), 42])


# ---------------- 文件字段清洗 ----------------

def test_unknown_fields_are_dropped_and_input_untouched():
    """客户端塞进任意大对象不能随消息落库或进 prompt"""
    raw = [_file(extra="x" * 10_000, evil={"nested": True})]
    cleaned = clean_uploaded_files(raw)

    assert set(cleaned[0]) == {"name", "file_type", "content", "relative_path", "is_image"}
    assert set(cleaned[0]) <= set(ALLOWED_FILE_FIELDS)
    assert "evil" not in cleaned[0]
    # 原入参不被修改
    assert "evil" in raw[0]


def test_content_falls_back_from_full_content_to_content():
    assert clean_uploaded_files([{"name": "a.txt", "content": "旧字段"}])[0]["content"] == "旧字段"
    both = clean_uploaded_files([{"name": "a.txt", "content": "旧的", "full_content": "新的"}])
    assert both[0]["content"] == "新的"


def test_content_must_be_string_and_name_defaults():
    item = clean_uploaded_files([{"full_content": "内容"}])[0]
    assert item["name"] == "未命名文件"
    assert item["file_type"] == ""
    assert item["relative_path"] is None
    assert item["is_image"] is False

    with pytest.raises(ChatRequestError):
        clean_uploaded_files([{"name": "a.txt", "full_content": 123}])
    with pytest.raises(ChatRequestError):
        clean_uploaded_files([{"name": 123, "content": "x"}])
    with pytest.raises(ChatRequestError):
        clean_uploaded_files([{"name": "a.txt", "full_content": "x", "relative_path": 999}])


def test_file_name_and_path_length_limits():
    with pytest.raises(ChatRequestError):
        clean_uploaded_files([_file(name="名" * 201)])
    with pytest.raises(ChatRequestError):
        clean_uploaded_files([_file(relative_path="a" * 501)])


# ---------------- 文件内容长度 ----------------

def test_single_file_content_limit_names_the_file():
    clean_uploaded_files([_file(name="长文.txt", content="字" * MAX_FILE_CHARS)])
    with pytest.raises(ChatRequestError) as exc:
        clean_uploaded_files([_file(name="长文.txt", content="字" * (MAX_FILE_CHARS + 1))])
    assert "长文.txt" in str(exc.value)
    assert str(MAX_FILE_CHARS) in str(exc.value)


def test_total_content_limit_across_files():
    per_file = MAX_FILE_CHARS
    files = [_file(name=f"f{i}.txt", content="字" * per_file) for i in range(MAX_FILES)]
    # MAX_TOTAL_FILE_CHARS = 150000, 5 * 50000 超出合计上限
    assert per_file * MAX_FILES > MAX_TOTAL_FILE_CHARS
    with pytest.raises(ChatRequestError) as exc:
        clean_uploaded_files(files)
    assert str(MAX_TOTAL_FILE_CHARS) in str(exc.value)


# ---------------- 请求体上限中间件 ----------------

def _scope(path="/chat", headers=None):
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers or [],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }


def _make_inner(calls):
    """模拟读取完整请求体后返回 200 与请求体长度"""
    async def inner(scope, receive, send):
        calls.append(scope["path"])
        chunks = []
        while True:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunks.append(message.get("body", b""))
            if not message.get("more_body"):
                break
        body = b"".join(chunks)
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body",
                    "body": json.dumps({"len": len(body)}).encode()})
    return inner


def _run(middleware, scope, messages):
    sent = []

    async def receive():
        if messages:
            return messages.pop(0)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    asyncio.run(middleware(scope, receive, send))
    return sent


def _status(sent):
    return next(m["status"] for m in sent if m["type"] == "http.response.start")


def _body(sent):
    return b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


def test_declared_content_length_over_limit_rejected_before_app():
    calls = []
    mw = BodySizeLimitMiddleware(_make_inner(calls), max_bytes=100)
    sent = _run(mw, _scope(headers=[(b"content-length", b"101")]), [])
    assert _status(sent) == 413
    assert calls == []            # 连路由都没进
    assert "请求体过大" in json.loads(_body(sent))["detail"]


def test_declared_content_length_within_limit_passes():
    calls = []
    mw = BodySizeLimitMiddleware(_make_inner(calls), max_bytes=100)
    sent = _run(
        mw,
        _scope(headers=[(b"content-length", b"5")]),
        [{"type": "http.request", "body": b"hello", "more_body": False}],
    )
    assert _status(sent) == 200
    assert calls == ["/chat"]
    assert json.loads(_body(sent)) == {"len": 5}


def test_chunked_body_over_limit_rejected_before_router():
    """没有 Content-Length(分块传输)时边收边计数, 超限直接 413, 不再放行进路由"""
    calls = []
    mw = BodySizeLimitMiddleware(_make_inner(calls), max_bytes=100)
    sent = _run(
        mw,
        _scope(),
        [
            {"type": "http.request", "body": b"x" * 60, "more_body": True},
            {"type": "http.request", "body": b"x" * 60, "more_body": False},
        ],
    )
    assert _status(sent) == 413
    assert calls == []
    assert "请求体过大" in json.loads(_body(sent))["detail"]


def test_chunked_body_within_limit_is_replayed_intact():
    calls = []
    mw = BodySizeLimitMiddleware(_make_inner(calls), max_bytes=100)
    sent = _run(
        mw,
        _scope(),
        [
            {"type": "http.request", "body": b"x" * 40, "more_body": True},
            {"type": "http.request", "body": b"y" * 40, "more_body": False},
        ],
    )
    assert _status(sent) == 200
    assert calls == ["/chat"]
    assert json.loads(_body(sent)) == {"len": 80}


def test_invalid_content_length_header_falls_back_to_counting():
    calls = []
    mw = BodySizeLimitMiddleware(_make_inner(calls), max_bytes=100)
    sent = _run(
        mw,
        _scope(headers=[(b"content-length", b"abc")]),
        [{"type": "http.request", "body": b"x" * 200, "more_body": False}],
    )
    assert _status(sent) == 413
    assert calls == []


def test_exempt_prefix_bypasses_limit():
    calls = []
    mw = BodySizeLimitMiddleware(
        _make_inner(calls), max_bytes=100, exempt_prefixes=("/upload", "/admin/kb/documents")
    )
    sent = _run(
        mw,
        _scope(path="/upload", headers=[(b"content-length", b"999999")]),
        [{"type": "http.request", "body": b"x" * 10, "more_body": False}],
    )
    assert _status(sent) == 200
    assert calls == ["/upload"]

    # 前缀匹配按路径段, 不能误豁免 /upload-other
    calls2 = []
    mw2 = BodySizeLimitMiddleware(_make_inner(calls2), max_bytes=100, exempt_prefixes=("/upload",))
    sent2 = _run(mw2, _scope(path="/upload-other", headers=[(b"content-length", b"999")]), [])
    assert _status(sent2) == 413


def test_non_http_scope_passes_through():
    calls = []

    async def inner(scope, receive, send):
        calls.append(scope["type"])

    mw = BodySizeLimitMiddleware(inner, max_bytes=1)
    _run(mw, {"type": "lifespan", "asgi": {"version": "3.0"}}, [])
    assert calls == ["lifespan"]
