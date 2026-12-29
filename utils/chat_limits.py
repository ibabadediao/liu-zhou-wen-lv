"""
对话接口(/chat)入参的长度与数量上限

目的: 防止超长提问或超大上传文本把模型上下文打爆、拖慢落库/SSE,
也避免恶意构造的超大 JSON 撑爆内存。所有上限集中在这里,
接口层与前端提示使用同一组数字; 可用环境变量覆盖便于部署调整。

校验失败抛 ChatRequestError, 接口层转成 400, message 直接展示给用户。
"""
import os


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


# 单条提问的字符数上限(含标点/换行), 4000 字足够写一段详细需求
MAX_QUERY_CHARS = _env_int("CHAT_MAX_QUERY_CHARS", 4000)
# 单次对话最多携带的文件数
MAX_FILES = _env_int("CHAT_MAX_FILES", 5)
# 单个文件解析文本的字符上限(与 file_reader 的 30000 字截断配套, 留出余量)
MAX_FILE_CHARS = _env_int("CHAT_MAX_FILE_CHARS", 50_000)
# 所有文件解析文本合计的字符上限: 单个文件解析器最多产出约 30000 字,
# 5 个文件约 150000 字, 留出截断提示文字的余量
MAX_TOTAL_FILE_CHARS = _env_int("CHAT_MAX_TOTAL_FILE_CHARS", 160_000)
# 文件元信息字段长度上限
MAX_FILE_NAME_CHARS = 200
MAX_FILE_TYPE_CHARS = 32
MAX_RELATIVE_PATH_CHARS = 500
# 非上传接口请求体的硬上限(字节): 在 JSON 解析前拦住超大请求, 约 2MB
MAX_BODY_BYTES = _env_int("CHAT_MAX_BODY_BYTES", 2 * 1024 * 1024)

# uploaded_files 允许透传的字段: 其余字段一律丢弃,
# 防止客户端塞入任意大对象随消息落库或进入 prompt
ALLOWED_FILE_FIELDS = ("name", "file_type", "content", "full_content", "relative_path", "is_image")


class ChatRequestError(ValueError):
    """对话入参不合法, 接口层转 400, str(exc) 可直接给用户看"""


def _clean_str(value, label: str, max_chars: int, default: str = "") -> str:
    """校验可选字符串字段: None 视为空串, 非字符串或超长都拒绝"""
    if value is None:
        return default
    if not isinstance(value, str):
        raise ChatRequestError(f"{label}格式不正确")
    if len(value) > max_chars:
        raise ChatRequestError(f"{label}过长，最多 {max_chars} 字")
    return value


def clean_uploaded_files(raw) -> list[dict]:
    """校验并清洗 uploaded_files, 返回只含白名单字段的新列表(不修改入参)"""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ChatRequestError("uploaded_files 必须是数组")
    if len(raw) > MAX_FILES:
        raise ChatRequestError(f"一次最多携带 {MAX_FILES} 个文件")

    cleaned: list[dict] = []
    total_chars = 0
    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise ChatRequestError(f"第 {idx} 个文件格式不正确")
        name = _clean_str(item.get("name"), f"第 {idx} 个文件名", MAX_FILE_NAME_CHARS).strip()
        name = name or "未命名文件"
        file_type = _clean_str(item.get("file_type"), f"「{name}」的类型", MAX_FILE_TYPE_CHARS).strip()
        relative_path = item.get("relative_path")
        if relative_path is not None:
            relative_path = _clean_str(relative_path, f"「{name}」的路径", MAX_RELATIVE_PATH_CHARS)

        content = item.get("full_content")
        if content is None:
            content = item.get("content")
        if content is not None and not isinstance(content, str):
            raise ChatRequestError(f"「{name}」的内容格式不正确")
        content = content or ""
        if len(content) > MAX_FILE_CHARS:
            raise ChatRequestError(
                f"「{name}」解析内容过长（{len(content)} 字），单个文件最多 {MAX_FILE_CHARS} 字"
            )
        total_chars += len(content)
        if total_chars > MAX_TOTAL_FILE_CHARS:
            raise ChatRequestError(
                f"上传文件的解析内容合计过长，本次最多 {MAX_TOTAL_FILE_CHARS} 字，请减少文件数量或精简内容"
            )

        cleaned.append({
            "name": name,
            "file_type": file_type,
            "relative_path": relative_path,
            "is_image": bool(item.get("is_image")),
            # 统一成 content: 调用方不必再判断 full_content / content 哪个有值
            "content": content,
        })
    return cleaned


def validate_chat_payload(query, uploaded_files) -> tuple[str, list[dict]]:
    """
    校验 /chat 的两个用户输入入口: 提问文本与上传文件

    返回 (去掉首尾空白后的 query, 清洗后的文件列表);
    不合法时抛 ChatRequestError。query 与文件同时为空由接口层按原逻辑报错。
    """
    if not isinstance(query, str):
        raise ChatRequestError("query 必须是字符串")
    stripped = query.strip()
    if len(stripped) > MAX_QUERY_CHARS:
        raise ChatRequestError(f"问题过长（{len(stripped)} 字），最多 {MAX_QUERY_CHARS} 字，请精简后再发送")
    return stripped, clean_uploaded_files(uploaded_files)
