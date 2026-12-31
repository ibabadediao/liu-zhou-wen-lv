"""
柳州文旅智能体 - FastAPI 服务入口
- 认证: 注册 / 登录 / 登出 / 当前用户 (JWT 存 httpOnly Cookie)
- 对话: SSE 流式, 会话按登录用户隔离, 越权访问一律 404
- 静态: 构建后的 Vue 前端由本服务同源托管 (frontend/dist)

启动(开发): uvicorn main:app --host 0.0.0.0 --port 8000
启动(前端): cd frontend && npm run dev   # Vite 5173, /auth /chat /sessions 代理到 8000
"""
import hmac
import json
import os
import time
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """
    本地直接用 uvicorn 启动时读取项目根目录 .env(如 AMAP_JS_KEY 等);
    已存在的环境变量优先(容器 env_file / 系统环境变量不会被覆盖)
    """
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(Path(__file__).resolve().parent / ".env")

from fastapi import Depends, FastAPI, File, HTTPException, Path as PathDep, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent.multi_agent import MultiAgentService, NODE_TO_INTENT
from rag.kb_manager import KnowledgeBaseManager
from utils import auth, auth_guard
from utils.chat_history import (
    add_message,
    create_session,
    delete_itinerary,
    delete_session,
    delete_user_sessions,
    get_feedback_analytics,
    get_itinerary,
    get_itinerary_by_token,
    get_messages,
    get_query_analytics,
    get_retryable_message,
    get_session,
    get_stats,
    list_itineraries,
    list_sessions,
    log_query,
    resolve_clarify_intent,
    save_feedback,
    save_itinerary,
    update_itinerary,
)
from utils.analytics import FEEDBACK_REASONS, normalize_reasons
from utils.amap_client import amap_configured
from utils.body_limit import BodySizeLimitMiddleware
from utils.chat_limits import (
    MAX_BODY_BYTES,
    MAX_FILE_CHARS,
    ChatRequestError,
    validate_chat_payload,
)
from utils.clarify import clarify_as_text
from utils.error_messages import classify_stream_error
from utils.stream_guard import HEARTBEAT_TAG, iter_with_watchdog
from utils.file_reader import UPLOAD_ROOT, IMAGE_EXTS, is_allowed, read_file, save_uploaded_file
from utils.itinerary_check import check_itinerary
from utils.itinerary_geo import (
    BASE_MAP_MAX_SIZE,
    BASE_MAP_MAX_ZOOM,
    BASE_MAP_MIN_ZOOM,
    build_itinerary_map,
    static_base_png,
    static_map_png,
)
from utils.itinerary_route import plan_itinerary_routes
from utils.itinerary_schema import (
    ItineraryValidationError,
    clean_text,
    normalize_days,
)
from datetime import datetime
from utils.logger_handler import logger
from utils.path_tool import get_abs_path
from utils import attractions, kb_tasks, preferences, settings_manager
from utils import season as season_guide
from utils.itinerary_budget import build_budget

app = FastAPI(title="柳州文旅智能体", description="景点咨询 / 美食推荐 / 行程规划 多智能体服务")

# 请求体大小上限: 先挡住超大 JSON 再进 Pydantic 解析; 文件上传接口单独豁免(各有自己的上限)。
# 注册顺序在 CORS 之前 => CORS 包在最外层, 413 响应在开发期也能带上跨域头
app.add_middleware(
    BodySizeLimitMiddleware,
    max_bytes=MAX_BODY_BYTES,
    exempt_prefixes=("/upload", "/admin/kb/documents"),
)

# 开发期允许 Vite 本地端口跨域携带 Cookie; 生产同源部署时该中间件不参与
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 全局唯一智能体实例: 模型与向量库只初始化一次, 所有请求复用
service = MultiAgentService()
# 滚动摘要缓存: 按会话ID隔离, 记录每个会话已生成的摘要与覆盖进度, 避免重复压缩
# (进程内缓存, 重启后自动重建, 不影响正确性——最多多做一次压缩)
summary_caches: dict[int, dict] = {}

# 知识库管理服务: 复用 RAG 的向量库单例, 供管理员接口增删查文档
kb_manager = KnowledgeBaseManager()


@app.exception_handler(RequestValidationError)
async def _validation_error_handler(request: Request, exc: RequestValidationError):
    """
    把 Pydantic 校验错误收敛成一句人话放进 detail(字符串):
    前端统一用 data.detail 作为错误提示, 原始 422 的 detail 是数组, 直接展示会变成 [object Object]
    """
    parts = []
    for err in exc.errors()[:3]:
        loc = ".".join(
            str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path")
        )
        msg = err.get("msg", "参数不合法")
        parts.append(f"{loc}: {msg}" if loc else msg)
    detail = "参数校验失败：" + ("；".join(parts) if parts else "请求格式不正确")
    return JSONResponse(status_code=422, content={"detail": detail})


class ChatRequest(BaseModel):
    query: str
    session_id: int | None = None
    # 用户上传并解析过的文件: [{name, full_content, file_type, ...}]
    # 前端上传后把解析结果(文本)直接带过来, 后端不再重复解析。
    # query 与 uploaded_files 的长度/数量上限在 utils/chat_limits.py 统一校验(超限返回 400)
    uploaded_files: list[dict] | None = None
    # 用户是在回答某条追问卡片时, 带上那张追问的助手消息ID:
    # 后端据此把本轮锁定到原智能体, 避免"两日游""带父母"这种简短回答被路由到闲聊
    reply_to: int | None = None
    # 重试一条"已落库但没有收到助手回复"的末尾用户消息(超时/断线后刷新或点击重发):
    # 后端复用该消息而非重复插入, 并按其 reply_to 恢复追问意图
    retry_of: int | None = None


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=64)
    invite_code: str | None = Field(default=None, max_length=64)


class LoginRequest(BaseModel):
    username: str
    password: str


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=64)
    is_admin: bool = False


class ResetPasswordRequest(BaseModel):
    password: str = Field(min_length=6, max_length=64)


class SetAdminRequest(BaseModel):
    is_admin: bool


class SettingsUpdateRequest(BaseModel):
    values: dict[str, str | int]


class PromptUpdateRequest(BaseModel):
    content: str


class ItineraryUpdateRequest(BaseModel):
    """用户手工编辑行程卡片时提交的字段, 只传需要改的部分"""
    title: str | None = Field(default=None, max_length=120)
    days: list[dict] | None = None
    tips: str | None = Field(default=None, max_length=4000)


class FeedbackRequest(BaseModel):
    """用户对一条回答的评价: rating 1=有用, -1=没帮助"""
    rating: int
    reasons: list[str] = Field(default_factory=list)
    comment: str = Field(default="", max_length=500)


# 回答里出现这些说法, 说明模型自己承认"资料没覆盖到" => 疑似资料缺口。
# 只用于问询分析打标, 不影响对话本身; 命中即标记为 1 级, 由管理员人工判断是否真缺。
GAP_HINTS = (
    "未包含", "没有相关", "未提及", "无法据此", "暂无相关",
    "资料中没有", "查不到相关", "没有找到相关", "资料未涉及",
)


def _sse(event: str, data: dict) -> str:
    """按 SSE 规范格式化一帧事件"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _public_user(user: dict) -> dict:
    """只向前端暴露必要字段, 不返回密码哈希等敏感信息"""
    return {"id": user["id"], "username": user["username"], "is_admin": bool(user.get("is_admin"))}


def _client_ip(request: Request) -> str:
    """客户端 IP: uvicorn 启动带 --proxy-headers, 反向代理后 request.client.host 已是真实来源"""
    return request.client.host if request.client else "unknown"


def _too_many(detail: str, retry_after: int) -> HTTPException:
    """429 统一附带 Retry-After, 便于前端/调用方知道多久后可重试"""
    return HTTPException(
        status_code=429,
        detail=detail,
        headers={"Retry-After": str(max(1, int(retry_after)))},
    )


def _wait_text(seconds: int) -> str:
    seconds = max(1, int(seconds))
    if seconds >= 60:
        return f"{(seconds + 59) // 60} 分钟"
    return f"{seconds} 秒"


def _safe_username(username: str) -> str:
    """日志里的用户名去掉空白与换行并截断, 防止伪造日志行"""
    return " ".join((username or "").split())[:32]


def _assert_owned_session(session_id: int, user: dict) -> dict:
    """
    校验会话归属: 不存在或不属于当前用户统一返回 404,
    避免通过状态码差异探测他人会话是否存在
    """
    session = get_session(session_id)
    if not session or session["user_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session


# ============ 认证接口 ============

@app.post("/auth/register")
def register(req: RegisterRequest, request: Request, response: Response):
    """注册并直接登录, 下发 httpOnly Cookie; 受注册开关、邀请码与频率限制约束"""
    policy = auth_guard.registration_policy()
    if not policy["allow_register"]:
        raise HTTPException(status_code=403, detail="当前未开放注册")

    allowed, retry_after = auth_guard.register_attempt(_client_ip(request))
    if not allowed:
        raise _too_many(f"注册过于频繁，请 {_wait_text(retry_after)}后再试", retry_after)
    # 频率限制放在邀请码校验之前: 猜邀请码同样消耗配额, 不能无限试
    if policy["invite_required"]:
        expected = os.environ.get("REGISTER_INVITE_CODE", "")
        if not auth_guard.invite_ok(req.invite_code, expected):
            raise HTTPException(status_code=403, detail="邀请码不正确")

    try:
        user = auth.create_user(req.username, req.password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    auth.set_auth_cookie(response, auth.issue_token(user))
    return {"user": _public_user(user)}


@app.get("/auth/config")
def auth_config():
    """登录页读取的注册策略(公开), 不含敏感信息"""
    return auth_guard.registration_policy()


@app.post("/auth/login")
def login(req: LoginRequest, request: Request, response: Response):
    ip = _client_ip(request)
    retry_after = auth_guard.login_retry_after(req.username, ip)
    if retry_after > 0:
        raise _too_many(f"登录尝试次数过多，请 {_wait_text(retry_after)}后再试", retry_after)

    user = auth.authenticate(req.username, req.password)
    if not user:
        locked = auth_guard.record_login_failure(req.username, ip)
        logger.warning(f"[auth]登录失败 username={_safe_username(req.username)} ip={ip}")
        if locked > 0:
            raise _too_many(f"登录尝试次数过多，请 {_wait_text(locked)}后再试", locked)
        # 不区分"用户不存在"与"密码错误", 防止账号枚举
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    auth_guard.record_login_success(req.username)
    auth.set_auth_cookie(response, auth.issue_token(user))
    return {"user": _public_user(user)}


@app.post("/auth/logout")
def logout(response: Response):
    auth.clear_auth_cookie(response)
    return {"ok": True}


@app.get("/auth/me")
def me(user: dict = Depends(auth.get_current_user)):
    return {"user": _public_user(user)}


# ============ 对话接口 ============

@app.get("/health")
def health():
    return {"status": "ok", "service": "柳州文旅智能体"}


@app.get("/config/map")
def map_config():
    """
    前端地图初始化配置(公开):
    - JS API key 由部署方通过环境变量 AMAP_JS_KEY / AMAP_JS_SECURITY_CODE 注入, 不写进代码仓库
    - 未配置 JS key 时 amapJsKey 为空, 前端自动退化为后端生成的静态路线图(复用 Web 服务 key)
    """
    return {
        "provider": "amap",
        "coordSystem": "GCJ-02",
        "amapJsKey": os.environ.get("AMAP_JS_KEY", "").strip(),
        "amapJsSecurityCode": os.environ.get("AMAP_JS_SECURITY_CODE", "").strip(),
        "staticMap": amap_configured(),
    }


# ============ 文件上传接口 ============

@app.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    user: dict = Depends(auth.get_current_user),
):
    """
    单文件上传 + 即时解析: 保存后用 file_reader 提取内容返回给前端,
    前端再把解析文本塞进 /chat 的 uploaded_files 字段
    """
    filename = file.filename or "unnamed"
    if not is_allowed(filename):
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {filename}")

    content = await file.read()
    if len(content) > 15 * 1024 * 1024:   # 15MB 上限
        raise HTTPException(status_code=400, detail="文件过大, 限制 15MB")

    abs_path, ext = save_uploaded_file(filename, content, user_id=user["id"])
    file_type, text = read_file(abs_path)
    # 解析文本兜底截断: 与 /chat 的单文件上限保持一致(截断提示算在上限内), 避免上传成功却在发消息时被拒
    if len(text) > MAX_FILE_CHARS:
        note = f"\n...(内容过长, 仅保留前 {MAX_FILE_CHARS} 字)"
        text = text[:MAX_FILE_CHARS - len(note)] + note

    # 计算相对路径: 前端用 /files/{relative_path} 就能访问 (同源托管)
    relative_path = os.path.relpath(abs_path, UPLOAD_ROOT).replace(os.sep, "/")

    # 截取过长内容 (传给前端的是预览, 完整内容在 /chat 里再用)
    preview = text[:2000] + ("\n...(内容过长, 仅显示前 2000 字)" if len(text) > 2000 else "")

    return {
        "name": filename,
        "file_type": file_type,
        "size": len(content),
        "preview": preview,
        "relative_path": relative_path,   # 持久化访问路径, 刷新后仍可用
        "is_image": ext in IMAGE_EXTS,
        # 完整内容也返回给前端, 发送消息时会一并带回来
        "full_content": text,
    }


# ============ 对话接口 ============

@app.post("/chat")
def chat(req: ChatRequest, user: dict = Depends(auth.get_current_user)):
    """
    SSE 流式对话接口(需登录):
    1. session_id 为空则新建会话, 否则先校验归属再加载历史
    2. 历史超阈值时先做滚动摘要压缩, 再交给多智能体流式执行
    3. 思考/工具/回答的每个片段以 chunk 事件推送, 最终回答以 end 事件推送并落库
    4. uploaded_files 里的文件解析文本会作为额外上下文拼进 user message
    """
    # 入参长度/数量校验: 提问文本上限、文件个数与解析文本长度上限, 超限返回 400 并给出人话原因
    try:
        query, uploaded_files = validate_chat_payload(req.query, req.uploaded_files)
    except ChatRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # 会话归属先校验(重试场景也需要在落库/组装上下文前确认是本会话)
    if req.session_id is not None:
        _assert_owned_session(req.session_id, user)

    # 重试: 仅当 retry_of 是本会话最后一条用户消息(其后没有任何助手回复)时才复用,
    # 否则忽略并按普通新消息处理, 避免客户端误传导致重复发送历史问答
    retry_msg = None
    if req.session_id is not None and req.retry_of is not None:
        retry_msg = get_retryable_message(req.retry_of, req.session_id)
        if retry_msg:
            query = (retry_msg.get("content") or "").strip()
            logger.info(f"[chat]重试未完成的用户消息 {retry_msg['id']}")
        else:
            logger.info(f"[chat]retry_of={req.retry_of} 非末尾未答用户消息, 忽略重试标记")

    if not query and not uploaded_files:
        raise HTTPException(status_code=400, detail="query 或上传文件不能为空")

    # 把上传文件解析的文本合并成一段上下文
    file_context = None
    if uploaded_files:
        parts = []
        for f in uploaded_files:
            name = f.get("name", "未命名文件")
            ftype = f.get("file_type", "")
            content = f.get("content") or ""
            if content:
                parts.append(f"【{ftype}】{name}\n{content}")
        if parts:
            file_context = "\n\n---\n\n".join(parts)
            logger.info(f"[chat]合并 {len(uploaded_files)} 个上传文件, 共 {len(file_context)} 字")

    # 首条消息发送时才创建会话, 避免空会话
    if req.session_id is None:
        title = query.strip()[:20] or "新对话"
        session_id = create_session(user_id=user["id"], title=title)
        history: list[dict] = []
    else:
        session_id = req.session_id
        history = get_messages(session_id)
        if retry_msg:
            # 那条待重试的用户消息已在历史末尾, 去掉它再由 execute_stream 作为本轮提问追加,
            # 既不算重复上下文, 也不会在数据库里插入两条相同的回答
            history = [m for m in history if m.get("id") != retry_msg["id"]]

    # 用户回答的是上一轮追问卡片: 校验"尚未被新助手回答覆盖的最新追问"后锁定原子智能体。
    # 必须在本次用户消息落库之前校验。重试场景从原用户消息保存的 reply_to 恢复追问意图,
    # 这样刷新后再次发送仍沿用原智能体, 不会把"两天、带父母"错路由到闲聊。
    forced_intent = None
    reply_to_id = req.reply_to
    if reply_to_id is None and retry_msg:
        reply_to_id = retry_msg.get("reply_to")
    if reply_to_id is not None and req.session_id is not None:
        forced_intent = resolve_clarify_intent(
            reply_to_id, session_id, set(NODE_TO_INTENT.values())
        )
        if forced_intent:
            logger.info(f"[chat]回复追问消息 {reply_to_id}, 沿用意图: {forced_intent}")
        else:
            logger.info(f"[chat]reply_to={reply_to_id} 非最新追问, 按普通消息路由")

    # 滚动摘要压缩: 超过阈值时把旧消息压成摘要(system消息), 缓存按会话隔离复用
    cache = summary_caches.setdefault(session_id, {"summary": None, "count": 0})
    try:
        history, cache = service.compress_history(history, cache)
    except Exception as e:
        # 压缩失败不阻断对话, 退回未压缩历史
        logger.error(f"[chat]历史压缩失败, 使用原始历史: {e}")
        history = get_messages(session_id) if req.session_id is not None else []
    summary_caches[session_id] = cache

    # 消息落库: query 可能为空(仅上传文件), 此时用默认文案
    display_query = query or "（仅查看上传的文件）"

    # 组装上传文件的持久化元信息 (用于刷新后恢复图片预览)
    files_json = None
    if uploaded_files:
        meta_list = []
        for f in uploaded_files:
            item = {
                "name": f.get("name", ""),
                "file_type": f.get("file_type", ""),
                "relative_path": f.get("relative_path"),  # 可持久化访问路径
            }
            # 只有后端 upload 接口返回的文件才可能有 is_image 标识
            name_lower = item["name"].lower()
            item["is_image"] = item.get("is_image") or any(
                name_lower.endswith(ext) for ext in IMAGE_EXTS
            )
            if item["relative_path"]:   # 有可访问路径才存 (确保刷新后能恢复)
                meta_list.append(item)
        if meta_list:
            files_json = json.dumps(meta_list, ensure_ascii=False)

    if retry_msg:
        # 重试复用原用户消息: 不重复落库, 也保证消息ID与埋点/重试入口一致
        user_message_id = retry_msg["id"]
    else:
        user_message_id = add_message(
            session_id, "user", display_query, files_json=files_json,
            reply_to=reply_to_id if forced_intent else None,
        )

    # 用户长期偏好(跨会话): 作为 system 上下文置顶注入本轮对话;
    # 读取失败不影响对话, 只是本轮不带偏好
    prefs_text = ""
    try:
        prefs_text = preferences.format_for_prompt(user["id"])
    except Exception as e:
        logger.warning(f"[chat]读取用户偏好失败, 本轮不注入: {e}")

    def event_stream():
        started = time.perf_counter()
        # 本轮埋点: 意图由子图命名空间反推, 工具名与"检索无命中"由 trace 帧累积
        trace = {"intent": None, "no_hit": False, "tools": []}

        # 首帧先告知会话ID与落库后的用户消息ID: 前者供后续请求携带,
        # 后者让前端在回答中断后能定位"未获回复的那条消息"并一键重试
        first_frame = {"session_id": session_id, "user_message_id": user_message_id}
        if uploaded_files:
            first_frame["uploaded_names"] = [f.get("name") for f in uploaded_files]

        process_parts: list[str] = []   # 思考过程(前置规划 + 工具返回), 折叠展示
        answer_parts: list[str] = []    # 最终回答正文
        itinerary_id = None             # 本轮产出的行程卡片ID(若有)
        clarify_payload = None          # 本轮发起的追问卡片(若有): 等待用户回答
        # 当前登录用户 id 透传给 execute_stream: 它在看门狗线程内写 current_user_id,
        # 供 remember_preference 等工具读取(此处 set 不会传到后台线程, 见 stream_guard)
        try:
            yield _sse("session", first_frame)
            try:
                # 看门狗: 任何工具/模型调用挂起都不会让 SSE 无限卡住。
                # 空闲期产出注释心跳保活; 超过总时限抛 TimeoutError 走下面统一的中断收尾,
                # 前端据此结束 loading 并给出"重新发送"入口
                stream_factory = lambda: service.execute_stream(
                    query, history, file_context=file_context, forced_intent=forced_intent,
                    user_context=prefs_text or None, user_id=user["id"]
                )
                for kind, text in iter_with_watchdog(stream_factory):
                    if kind == HEARTBEAT_TAG:
                        # SSE 注释帧: 前端解析器自动忽略, 只用于保活与重置空闲超时
                        yield ": ping\n\n"
                        continue
                    if kind == "thinking":
                        process_parts.append(text)
                    elif kind == "demote":
                        # 修正帧: 该文本先前误发进回答区, 现收回思考过程
                        process_parts.append(text)
                        answer_parts = []
                    elif kind == "trace":
                        # 内部埋点帧: 只累积统计, 绝不下发前端
                        try:
                            info = json.loads(text)
                        except Exception:
                            continue
                        if info.get("intent"):
                            trace["intent"] = info["intent"]
                        if info.get("no_hit"):
                            trace["no_hit"] = True
                        tool_name = info.get("tool")
                        if tool_name and tool_name not in trace["tools"]:
                            trace["tools"].append(tool_name)
                        continue
                    elif kind == "itinerary":
                        # 行程卡片: 结构已由工具 schema 校验, 这里落库并生成分享令牌,
                        # 以独立事件下发, 不计入回答正文
                        try:
                            data = json.loads(text)
                            saved = save_itinerary(
                                session_id, user["id"],
                                data.get("title") or "行程方案",
                                data.get("days") or [],
                                data.get("tips") or "",
                            )
                            itinerary_id = saved["id"]
                            yield _sse("itinerary", {
                                "id": saved["id"],
                                "shareToken": saved["share_token"],
                                **data,
                            })
                        except Exception as e:
                            logger.error(f"[chat]行程卡片保存失败, 降级为纯文本: {e}")
                        continue
                    elif kind == "clarify":
                        # 向用户追问: 带上提出追问的意图(下一轮锁定原智能体用), 以独立事件下发;
                        # 追问文本在 end 帧/落库内容里, 不计入回答正文
                        try:
                            data = json.loads(text)
                        except Exception as e:
                            logger.error(f"[chat]追问数据解析失败: {e}")
                            continue
                        data["intent"] = trace.get("intent")
                        clarify_payload = data
                        yield _sse("clarify", data)
                        continue
                    else:
                        answer_parts.append(text)
                    yield _sse("chunk", {"text": text, "kind": kind})
            except Exception as e:
                # 网络瞬断/模型超时/看门狗超时等: 已有片段仍落库 + 正常发 end, 前端至少能看到已生成的内容;
                # 完全没有产出时前端会移除空的助手占位, 在最后一条用户消息下给出"重新发送"
                logger.error(f"[chat]对话执行中断: {e}", exc_info=True)
                partial = "".join(answer_parts).strip()
                process_text = "".join(process_parts).strip()
                if partial or itinerary_id:
                    partial_id = add_message(session_id, "assistant", partial, process=process_text,
                                             itinerary_id=itinerary_id)
                    yield _sse("end", {"answer": partial, "process": process_text,
                                       "message_id": partial_id})
                else:
                    yield _sse("end", {"answer": "", "process": process_text})
                err = classify_stream_error(e)
                yield _sse("error", {
                    "message": err["message"],
                    "code": err["code"],
                    "retryable": err["retryable"],
                })
                return

            # 逐token流式下最终回答由 answer 片段拼接而成, 落库供下轮作为历史
            answer = "".join(answer_parts).strip()
            process_text = "".join(process_parts).strip()
            if clarify_payload:
                # 追问消息的正文用问题文本落库: 刷新后卡片可恢复, 下一轮模型也能看懂用户在回答什么
                answer = clarify_as_text(clarify_payload)
            # 只有卡片/追问没有文字时也要落库, 否则刷新后会丢失
            message_id = None
            if answer or itinerary_id:
                message_id = add_message(
                    session_id, "assistant", answer, process=process_text,
                    itinerary_id=itinerary_id,
                    clarify_json=(json.dumps(clarify_payload, ensure_ascii=False)
                                  if clarify_payload else None),
                )
            # message_id 回传前端: 反馈按钮/追问卡片都靠它定位这条助手消息
            yield _sse("end", {"answer": answer, "process": process_text,
                               "message_id": message_id,
                               "clarify": clarify_payload})
        finally:
            # 无论正常结束、异常还是客户端中途断开, 都把本轮提问记进埋点, 保证统计不丢样本
            answer_text = "".join(answer_parts).strip()
            if clarify_payload:
                answer_text = clarify_as_text(clarify_payload)
            # 缺口分级: 检索完全落空最确定; 回答里自认"资料未包含/无法据此"算疑似,
            # 这类问题检索往往返回了不相关资料, 只靠检索状态识别不到, 必须看回答措辞
            if trace["no_hit"]:
                gap_level = 2
            elif any(hint in answer_text for hint in GAP_HINTS):
                gap_level = 1
            else:
                gap_level = 0
            log_query(
                message_id=user_message_id,
                session_id=session_id,
                user_id=user["id"],
                query=display_query,
                intent=trace["intent"],
                gap_level=gap_level,
                tools=trace["tools"],
                answer_len=len(answer_text),
                has_itinerary=bool(itinerary_id),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/sessions")
def get_session_list(user: dict = Depends(auth.get_current_user)):
    """当前用户的会话列表, 按最近更新倒序; 他人的会话永远不会出现在结果中"""
    return list_sessions(user["id"])


@app.get("/sessions/{session_id}/messages")
def get_session_messages(session_id: int, user: dict = Depends(auth.get_current_user)):
    """指定会话的全部历史消息(仅限本人)"""
    _assert_owned_session(session_id, user)
    return get_messages(session_id)


@app.delete("/sessions/{session_id}")
def remove_session(session_id: int, user: dict = Depends(auth.get_current_user)):
    """删除会话及其全部消息(仅限本人), 同步清理摘要缓存"""
    _assert_owned_session(session_id, user)
    delete_session(session_id)
    summary_caches.pop(session_id, None)
    return {"deleted": session_id}


# ============ 回答反馈 ============

@app.post("/messages/{message_id}/feedback")
def submit_feedback(message_id: int, payload: FeedbackRequest,
                    user: dict = Depends(auth.get_current_user)):
    """
    对一条助手回答点赞/点踩, 可带原因码与补充说明。
    同一用户对同一条消息重复提交是覆盖(改主意), 不是追加。
    """
    if payload.rating not in (1, -1):
        raise HTTPException(status_code=400, detail="rating 只能是 1(有用) 或 -1(没帮助)")

    reasons = normalize_reasons(payload.reasons, payload.rating)
    comment = (payload.comment or "").strip()
    saved = save_feedback(message_id, user["id"], payload.rating, reasons, comment)
    if not saved:
        raise HTTPException(status_code=404, detail="消息不存在")
    return saved


# ============ 行程卡片接口 ============

@app.get("/itineraries")
def get_my_itineraries(
    q: str | None = Query(default=None, max_length=60),
    user: dict = Depends(auth.get_current_user),
):
    """
    当前用户的行程列表(仅限本人), 按最近修改倒序; q 可按标题/主题/条目/贴士过滤。
    只返回列表页需要的摘要(天数、条目数、每天前 3 条标题), 完整内容走 GET /itineraries/{id}
    """
    return list_itineraries(user["id"], q or "")


@app.get("/itineraries/{itinerary_id}")
def get_itinerary_detail(itinerary_id: int, user: dict = Depends(auth.get_current_user)):
    """行程详情(仅限本人); 不存在或非本人统一返回 404, 避免探测他人行程"""
    item = get_itinerary(itinerary_id)
    if not item or item["userId"] != user["id"]:
        raise HTTPException(status_code=404, detail="行程不存在")
    return item


@app.patch("/itineraries/{itinerary_id}")
def update_itinerary_detail(itinerary_id: int, payload: ItineraryUpdateRequest,
                            user: dict = Depends(auth.get_current_user)):
    """
    保存用户对行程卡片的修改(改标题/调顺序/增删安排/改贴士)。
    只允许改自己的行程, 不存在与非本人统一 404; 分享令牌不变, 已发出的链接继续有效。
    """
    if payload.title is None and payload.days is None and payload.tips is None:
        raise HTTPException(status_code=400, detail="没有需要更新的内容")

    title = None
    if payload.title is not None:
        title = payload.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="行程标题不能为空")

    days = None
    if payload.days is not None:
        try:
            days = normalize_days(payload.days)
        except ItineraryValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    tips = clean_text(payload.tips, 4000) if payload.tips is not None else None

    updated = update_itinerary(itinerary_id, user["id"],
                               title=title, days=days, tips=tips)
    if not updated:
        raise HTTPException(status_code=404, detail="行程不存在")
    return updated


@app.delete("/itineraries/{itinerary_id}")
def remove_itinerary(itinerary_id: int, user: dict = Depends(auth.get_current_user)):
    """删除本人的行程(仅限本人); 不存在或非本人统一 404, 避免探测他人行程"""
    if not delete_itinerary(itinerary_id, user["id"]):
        raise HTTPException(status_code=404, detail="行程不存在")
    return {"deleted": itinerary_id}


@app.get("/share/itinerary/{token}")
def share_itinerary(token: str):
    """
    免登录访问分享的行程: 令牌由服务端随机生成、不可枚举,
    拿到链接即可查看, 便于游客把行程发给同行旅伴
    """
    item = get_itinerary_by_token(token)
    if not item:
        raise HTTPException(status_code=404, detail="行程不存在或分享已失效")
    # 分享页只需展示所需字段, 不暴露归属用户等内部信息
    return {
        "title": item["title"],
        "days": item["days"],
        "tips": item["tips"],
        "createdAt": item["createdAt"],
    }


def _owned_itinerary(itinerary_id: int, user: dict) -> dict:
    """行程归属校验: 不存在与非本人统一 404, 避免通过状态码探测他人行程"""
    item = get_itinerary(itinerary_id)
    if not item or item["userId"] != user["id"]:
        raise HTTPException(status_code=404, detail="行程不存在")
    return item


@app.get("/itineraries/{itinerary_id}/map")
def get_itinerary_map(itinerary_id: int, user: dict = Depends(auth.get_current_user)):
    """
    行程地图数据(仅限本人): 把每天的条目解析为经纬度, 返回点位与按顺序连成的路径。
    同一地点有缓存, 首次解析未定位过的地点会慢一些。
    """
    item = _owned_itinerary(itinerary_id, user)
    return build_itinerary_map(item)


@app.get("/itineraries/{itinerary_id}/map.png")
def get_itinerary_map_png(itinerary_id: int, day: int | None = None,
                          user: dict = Depends(auth.get_current_user)):
    """行程静态路线图(仅限本人), 用于未配置前端 JS 地图密钥时的降级展示; day 为空表示全部天"""
    if day is not None and not 1 <= day <= 30:
        raise HTTPException(status_code=400, detail="day 取值范围为 1-30")
    item = _owned_itinerary(itinerary_id, user)
    png = static_map_png(item, day)
    if not png:
        raise HTTPException(status_code=404, detail="暂无可展示的行程地图")
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=300"})


@app.get("/share/itinerary/{token}/map")
def share_itinerary_map(token: str):
    """分享页行程地图数据(免登录, 凭分享令牌访问)"""
    item = get_itinerary_by_token(token)
    if not item:
        raise HTTPException(status_code=404, detail="行程不存在或分享已失效")
    return build_itinerary_map(item)


@app.get("/itineraries/{itinerary_id}/check")
def get_itinerary_check(itinerary_id: int, user: dict = Depends(auth.get_current_user)):
    """行程可行性检查(仅限本人): 闭馆日冲突/行程偏满/午餐空缺/远郊混排, 纯规则不调用外部接口"""
    return check_itinerary(_owned_itinerary(itinerary_id, user))


@app.get("/share/itinerary/{token}/check")
def share_itinerary_check(token: str):
    """分享页行程可行性检查(免登录, 凭分享令牌访问)"""
    item = get_itinerary_by_token(token)
    if not item:
        raise HTTPException(status_code=404, detail="行程不存在或分享已失效")
    return check_itinerary(item)


@app.get("/itineraries/{itinerary_id}/routes")
def get_itinerary_routes(itinerary_id: int, user: dict = Depends(auth.get_current_user)):
    """行程相邻地点之间的真实路线/距离/耗时(仅限本人), 步行≤1.2km 其余驾车, 结果有缓存"""
    return plan_itinerary_routes(_owned_itinerary(itinerary_id, user))


@app.get("/share/itinerary/{token}/routes")
def share_itinerary_routes(token: str):
    """分享页行程路线与用时(免登录, 凭分享令牌访问)"""
    item = get_itinerary_by_token(token)
    if not item:
        raise HTTPException(status_code=404, detail="行程不存在或分享已失效")
    return plan_itinerary_routes(item)


@app.get("/itineraries/{itinerary_id}/budget")
def get_itinerary_budget(
    itinerary_id: int,
    people: int = Query(1),
    level: str = Query("comfort"),
    user: dict = Depends(auth.get_current_user),
):
    """行程预算单(仅限本人): 按人数与住宿档位估算门票/餐饮/住宿/市内交通, 纯计算不调外部接口"""
    item = _owned_itinerary(itinerary_id, user)
    try:
        return build_budget(item, people=people, level=level)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/share/itinerary/{token}/budget")
def share_itinerary_budget(
    token: str,
    people: int = Query(1),
    level: str = Query("comfort"),
):
    """分享页行程预算单(免登录, 凭分享令牌访问)"""
    item = get_itinerary_by_token(token)
    if not item:
        raise HTTPException(status_code=404, detail="行程不存在或分享已失效")
    try:
        return build_budget(item, people=people, level=level)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============ 当季推荐 / 景点客观信息表 / 用户长期偏好 ============

@app.get("/season")
def get_season(
    date: str | None = Query(None),
    days: int = Query(30),
    user: dict = Depends(auth.get_current_user),
):
    """当季推荐: 进行中与未来 N 天即将开始的花季/节庆/时令物产; date 缺省取今天"""
    on = None
    if date:
        try:
            on = datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="date 格式应为 YYYY-MM-DD")
    return season_guide.get_season(on=on, days=days)


@app.get("/attractions")
def get_attractions(q: str = Query(""), user: dict = Depends(auth.get_current_user)):
    """结构化景点信息表(只读): 开放时间/门票/闭馆日/预约/电话, 带数据截至日期"""
    meta = attractions.meta()
    items = attractions.search_attractions(q, limit=50) if q.strip() else attractions.all_attractions()
    return {"meta": meta, "total": len(items), "items": items}


class PreferencesUpdateRequest(BaseModel):
    # 只提交变化的键; 值为空串表示删除该项
    values: dict[str, str] = Field(default_factory=dict)


def _preferences_payload(user_id: int) -> dict:
    return {
        "items": preferences.list_preferences(user_id),
        "fields": [
            {"key": k, "label": v[0], "hint": v[1]}
            for k, v in preferences.PREF_FIELDS.items()
        ],
    }


@app.get("/preferences")
def get_user_preferences(user: dict = Depends(auth.get_current_user)):
    """我的偏好: 已保存的长期偏好 + 可填写的字段说明"""
    return _preferences_payload(user["id"])


@app.put("/preferences")
def update_user_preferences(
    req: PreferencesUpdateRequest,
    user: dict = Depends(auth.get_current_user),
):
    """合并保存长期偏好(值传空串即删除该项); 保存后对后续对话生效"""
    try:
        preferences.set_preferences(user["id"], req.values)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _preferences_payload(user["id"])


@app.delete("/preferences")
def clear_user_preferences(user: dict = Depends(auth.get_current_user)):
    """一键清空我的全部长期偏好"""
    count = preferences.clear_preferences(user["id"])
    return {"cleared": count, **_preferences_payload(user["id"])}


@app.get("/share/itinerary/{token}/map.png")
def share_itinerary_map_png(token: str, day: int | None = None):
    """分享页静态路线图(免登录)"""
    if day is not None and not 1 <= day <= 30:
        raise HTTPException(status_code=400, detail="day 取值范围为 1-30")
    item = get_itinerary_by_token(token)
    if not item:
        raise HTTPException(status_code=404, detail="行程不存在或分享已失效")
    png = static_map_png(item, day)
    if not png:
        raise HTTPException(status_code=404, detail="暂无可展示的行程地图")
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=300"})


def _base_map_response(lng: float, lat: float, zoom: int, w: int, h: int) -> Response:
    """行程底图统一响应: 参数约束交给 FastAPI Query 校验, 失败统一 502 方便前端重试"""
    try:
        png = static_base_png(lng, lat, zoom, w, h)
    except Exception as e:
        logger.warning(f"[map_base]底图生成失败: {e}")
        raise HTTPException(status_code=502, detail="地图底图暂时无法加载，请稍后重试")
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=600"})


@app.get("/itineraries/{itinerary_id}/map/base.png")
def get_itinerary_map_base(
    itinerary_id: int,
    lng: float = Query(..., ge=-180, le=180),
    lat: float = Query(..., ge=-85, le=85),
    zoom: int = Query(..., ge=BASE_MAP_MIN_ZOOM, le=BASE_MAP_MAX_ZOOM),
    w: int = Query(..., ge=64, le=BASE_MAP_MAX_SIZE),
    h: int = Query(..., ge=64, le=BASE_MAP_MAX_SIZE),
    user: dict = Depends(auth.get_current_user),
):
    """
    行程地图底图(仅限本人): 前端未配置 JS API key 时, 用它在任意中心/缩放级别取底图,
    点位与路线由前端按同一投影叠加, 从而支持拖动地图和缩放
    """
    _owned_itinerary(itinerary_id, user)
    return _base_map_response(lng, lat, zoom, w, h)


@app.get("/share/itinerary/{token}/map/base.png")
def share_itinerary_map_base(
    token: str,
    lng: float = Query(..., ge=-180, le=180),
    lat: float = Query(..., ge=-85, le=85),
    zoom: int = Query(..., ge=BASE_MAP_MIN_ZOOM, le=BASE_MAP_MAX_ZOOM),
    w: int = Query(..., ge=64, le=BASE_MAP_MAX_SIZE),
    h: int = Query(..., ge=64, le=BASE_MAP_MAX_SIZE),
):
    """分享页地图底图(免登录, 凭分享令牌访问)"""
    item = get_itinerary_by_token(token)
    if not item:
        raise HTTPException(status_code=404, detail="行程不存在或分享已失效")
    return _base_map_response(lng, lat, zoom, w, h)


# ============ 上传文件访问接口 (同源托管) ============

@app.get("/files/{file_path:path}")
def serve_uploaded_file(file_path: str, user: dict = Depends(auth.get_current_user)):
    """
    访问用户上传的文件(图片/文档等), 同源托管;
    仅允许访问 data/uploads/ 下的文件, 防止路径穿越
    """
    upload_root = os.path.normpath(UPLOAD_ROOT)
    target = os.path.normpath(os.path.join(upload_root, file_path))

    # 路径穿越检查
    if not target.startswith(upload_root + os.sep) and target != upload_root:
        raise HTTPException(status_code=400, detail="路径非法")
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="文件不存在")

    # 额外安全: 如果路径形如 "<user_id>/filename", 确认 user_id 匹配
    # 让用户只能访问自己上传的文件
    rel = os.path.relpath(target, upload_root).replace(os.sep, "/")
    parts = rel.split("/")
    if parts and parts[0].isdigit() and int(parts[0]) != user["id"]:
        raise HTTPException(status_code=403, detail="无权访问此文件")

    return FileResponse(target)


# ============ 知识库管理接口 (仅管理员) ============

@app.get("/admin/kb/documents")
def admin_list_documents(user: dict = Depends(auth.require_admin)):
    """列出知识库文档及入库状态"""
    return kb_manager.list_documents()


@app.post("/admin/kb/documents")
async def admin_add_document(
    file: UploadFile = File(...),
    user: dict = Depends(auth.require_admin),
):
    """上传并入库一个知识库文档(txt/pdf)"""
    filename = file.filename or "unnamed"
    content = await file.read()
    if len(content) > 30 * 1024 * 1024:   # 30MB 上限
        raise HTTPException(status_code=400, detail="文件过大, 限制 30MB")

    try:
        return kb_manager.add_document(filename, content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/admin/kb/documents/ingest-pending")
def admin_ingest_pending(user: dict = Depends(auth.require_admin)):
    """批量入库 data/ 下所有尚未入库的文档"""
    return kb_manager.ingest_pending()


@app.post("/admin/kb/reingest-all")
def admin_reingest_all(user: dict = Depends(auth.require_admin)):
    """全量重建: 按当前源文件重新切分入库全部文档"""
    return kb_manager.reingest_all()


@app.post("/admin/kb/documents/{name}/ingest")
def admin_reingest_document(name: str, user: dict = Depends(auth.require_admin)):
    """重新入库单个文档: 清掉旧向量后按当前内容重新切分"""
    try:
        return kb_manager.reingest_document(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="文档不存在")


@app.delete("/admin/kb/documents/{name}")
def admin_delete_document(name: str, user: dict = Depends(auth.require_admin)):
    """删除知识库文档(源文件 + 向量 + 去重记录)"""
    try:
        return kb_manager.delete_document(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="文档不存在")


# ============ 用户管理接口 (仅管理员) ============

@app.get("/admin/users")
def admin_list_users(user: dict = Depends(auth.require_admin)):
    """列出全部用户"""
    return auth.list_users()


@app.post("/admin/users")
def admin_create_user(req: CreateUserRequest, user: dict = Depends(auth.require_admin)):
    """新建用户, 可直接指定为管理员"""
    try:
        return auth.create_user(req.username, req.password, req.is_admin)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/admin/users/{user_id}/password")
def admin_reset_password(
    user_id: int,
    req: ResetPasswordRequest,
    user: dict = Depends(auth.require_admin),
):
    """重置指定用户的密码"""
    try:
        ok = auth.set_password(user_id, req.password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not ok:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True}


@app.post("/admin/users/{user_id}/admin")
def admin_set_admin(
    user_id: int,
    req: SetAdminRequest,
    user: dict = Depends(auth.require_admin),
):
    """设置/取消指定用户的管理员身份(不能操作自己, 防止自锁)"""
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="不能修改自己的管理员权限")
    if not auth.set_admin(user_id, req.is_admin):
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True}


@app.delete("/admin/users/{user_id}")
def admin_delete_user(user_id: int, user: dict = Depends(auth.require_admin)):
    """删除用户, 同时清理其全部会话、消息与长期偏好"""
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="不能删除当前登录的账号")
    if not auth.delete_user(user_id):
        raise HTTPException(status_code=404, detail="用户不存在")
    delete_user_sessions(user_id)
    preferences.clear_preferences(user_id)
    return {"deleted": user_id}


@app.get("/admin/users/{user_id}/sessions")
def admin_list_user_sessions(user_id: int, user: dict = Depends(auth.require_admin)):
    """查看指定用户的会话列表(按最近更新倒序)"""
    if not auth.get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="用户不存在")
    return list_sessions(user_id)


@app.get("/admin/sessions/{session_id}/messages")
def admin_session_messages(session_id: int, user: dict = Depends(auth.require_admin)):
    """查看任意会话的问答详情(管理员不受会话归属限制)"""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"session": session, "messages": get_messages(session_id)}


# ============ 运营数据看板 (仅管理员) ============

@app.get("/admin/stats")
def admin_stats(user: dict = Depends(auth.require_admin)):
    """汇总用户/会话/知识库的运营指标与近 7 天趋势"""
    users = auth.list_users()
    docs = kb_manager.list_documents()
    chat = get_stats(days=7)

    return {
        "users": {
            "total": len(users),
            "admins": sum(1 for u in users if u["is_admin"]),
        },
        "chat": chat,
        "kb": {
            "documents": len(docs),
            "ingested": sum(1 for d in docs if d["ingested"]),
            "pending": sum(1 for d in docs if not d["ingested"]),
            "chunks": sum(d["chunks"] for d in docs),
        },
    }


@app.get("/admin/analytics")
def admin_analytics(days: int = 30, user: dict = Depends(auth.require_admin)):
    """
    问询热力图 + 资料缺口分析。

    - top_questions: 高频提问(相似问法聚类), 看用户真正关心什么
    - gaps: 检索完全无命中的提问聚类, 即"该补哪些资料"的清单
    - intents: 意图分布, 看各类需求占比
    """
    days = max(1, min(days, 180))
    return get_query_analytics(days=days)


@app.get("/admin/feedback")
def admin_feedback(days: int = 30, user: dict = Depends(auth.require_admin)):
    """答案反馈统计: 好评率、点踩原因分布、最近点踩清单与评测集候选"""
    days = max(1, min(days, 180))
    return {
        **get_feedback_analytics(days=days),
        "reason_options": [
            {"code": code, "label": label} for code, label in FEEDBACK_REASONS.items()
        ],
    }


@app.get("/admin/feedback/candidates")
def admin_feedback_candidates(days: int = 30, user: dict = Depends(auth.require_admin)):
    """
    把用户点踩过的提问导出成 tests/golden_set.json 的候选条目。

    expected 用当前检索 top-1 作为"建议来源", 只做参考 —— 点踩恰恰说明这个结果
    可能不对, 所以每条都标 needs_review, 必须人工确认后才能进评测集。
    没有这一步, 导出的样本会把现有错误固化成"标准答案"。
    """
    days = max(1, min(days, 180))
    data = get_feedback_analytics(days=days)

    retriever = None
    try:
        from agent.tools.agent_tools import rag

        retriever = rag.retriever
    except Exception as e:
        logger.warning(f"[feedback]检索建议不可用, 仅导出问题: {e}")

    items = []
    for i, row in enumerate(data["candidates"][:30], 1):
        suggested: list[str] = []
        if retriever is not None:
            try:
                docs = retriever.retrieve(row["question"], k=1)
                for doc in docs:
                    source = (doc.metadata or {}).get("source", "")
                    name = os.path.basename(source) if source else ""
                    if name:
                        suggested.append(name)
            except Exception as e:
                logger.warning(f"[feedback]候选检索失败: {e}")
        items.append({
            "id": i,
            "question": row["question"],
            "expected": suggested,
            "type": "反馈导入",
            "needs_review": True,
            "reasons": row["reasons"],
            "comment": row["comment"],
        })
    return {"days": days, "total": len(items), "items": items}


# ============ 资料补充任务 (仅管理员): 反馈与缺口 -> 可领取/可完成的待补资料清单 ============

class KbTaskNoteRequest(BaseModel):
    note: str = ""


class KbTaskAssignRequest(BaseModel):
    assignee: str = ""


@app.get("/admin/kb-tasks")
def admin_kb_tasks(
    status: str | None = Query(None),
    q: str = Query(""),
    user: dict = Depends(auth.require_admin),
):
    """资料任务列表与状态统计; status 可筛 open/claimed/done/dropped, q 按标题/提问/主题过滤"""
    status_val = status if status in kb_tasks.STATUS_LABELS else None
    tasks = kb_tasks.list_tasks(status=status_val, keyword=q)
    return {"tasks": tasks, "summary": kb_tasks.summary()}


@app.post("/admin/kb-tasks/generate")
def admin_kb_tasks_generate(days: int = Query(30), user: dict = Depends(auth.require_admin)):
    """从近 N 天的资料缺口聚类与用户点踩聚类生成/更新任务; 幂等, 不重复建同问题任务"""
    days = max(1, min(days, 180))
    result = kb_tasks.generate_tasks(days=days)
    return {**result, "tasks": kb_tasks.list_tasks(), "summary": kb_tasks.summary()}


@app.post("/admin/kb-tasks/{task_id}/claim")
def admin_kb_task_claim(
    task_id: int,
    req: KbTaskAssignRequest | None = None,
    user: dict = Depends(auth.require_admin),
):
    """领取任务 -> 进行中; 已完成/已忽略的任务不允许领取"""
    assignee = (req.assignee if req else "") or user.get("username", "管理员")
    try:
        task = kb_tasks.claim_task(task_id, assignee=assignee)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task": task, "summary": kb_tasks.summary()}


@app.post("/admin/kb-tasks/{task_id}/complete")
def admin_kb_task_complete(
    task_id: int,
    req: KbTaskNoteRequest | None = None,
    user: dict = Depends(auth.require_admin),
):
    """标记完成, 可填备注(补了哪个文档/改了哪条数据)"""
    task = kb_tasks.complete_task(task_id, note=(req.note if req else ""))
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task": task, "summary": kb_tasks.summary()}


@app.post("/admin/kb-tasks/{task_id}/reopen")
def admin_kb_task_reopen(task_id: int, user: dict = Depends(auth.require_admin)):
    """重新打开任务 -> 待处理"""
    task = kb_tasks.reopen_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task": task, "summary": kb_tasks.summary()}


@app.post("/admin/kb-tasks/{task_id}/drop")
def admin_kb_task_drop(task_id: int, user: dict = Depends(auth.require_admin)):
    """忽略任务(不成立或无需补资料)"""
    task = kb_tasks.drop_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task": task, "summary": kb_tasks.summary()}


@app.delete("/admin/kb-tasks/{task_id}")
def admin_kb_task_delete(task_id: int, user: dict = Depends(auth.require_admin)):
    """删除任务"""
    if not kb_tasks.delete_task(task_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"deleted": task_id, "summary": kb_tasks.summary()}


# ============ 配置在线管理 (仅管理员) ============

@app.get("/admin/settings")
def admin_get_settings(user: dict = Depends(auth.require_admin)):
    """读取可在线修改的配置项与提示词"""
    return {
        "config": settings_manager.get_settings(),
        "prompts": settings_manager.list_prompts(),
    }


@app.put("/admin/settings")
def admin_save_settings(req: SettingsUpdateRequest, user: dict = Depends(auth.require_admin)):
    """保存配置项, 返回是否需要重启后端"""
    try:
        return settings_manager.save_settings(req.values)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/admin/settings/prompts/{name}")
def admin_save_prompt(name: str, req: PromptUpdateRequest, user: dict = Depends(auth.require_admin)):
    """保存单个提示词文件"""
    try:
        return settings_manager.save_prompt(name, req.content)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="提示词不存在")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============ 前端静态资源(构建产物存在时同源托管) ============
DIST_DIR = get_abs_path("frontend/dist")

if os.path.isdir(DIST_DIR):
    assets_dir = os.path.join(DIST_DIR, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        """SPA 路由回退: 静态文件存在则返回文件, 否则交给前端路由处理"""
        candidate = os.path.join(DIST_DIR, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(DIST_DIR, "index.html"))


if __name__ == "__main__":
    import uvicorn
    # 端口优先读 PORT 环境变量(云端沙箱注入), 本地无该变量时回落到 8000
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
