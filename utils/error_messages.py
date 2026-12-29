"""
把对话流的底层异常翻译成用户看得懂、可操作的中文提示。

/chat 的中断收尾对所有异常只能给一句“回答尚未完成”, 但模型服务额度耗尽、鉴权失败、
限流、网络/服务端故障的处理方式完全不同: 额度用尽时反复点“重新发送”没有用,
必须去控制台充值或换 Key。这里集中做确定性分类(纯函数, 便于单测):
- code: quota / auth / rate_limit / timeout / network / server / unknown
- retryable: 原样重试是否有意义(额度/鉴权为 False, 其它 True)
- message: 直接展示给用户的中文说明与下一步动作
"""
from __future__ import annotations

_QUOTA_HINTS = ("free quota exhausted", "insufficient_quota", "quota exhausted",
                "quota exceeded", "free tier", "allocation quota", "余额不足", "额度用尽")
_AUTH_HINTS = ("invalid api key", "invalid_api_key", "incorrect api key",
               "api key not valid", "unauthorized", "authentication", "invalid token")
_RATE_HINTS = ("rate limit", "rate_limit", "too many requests", "throttl")
_TIMEOUT_HINTS = ("timed out", "timeout", "read timeout", "connect timeout")
_NETWORK_HINTS = ("connection error", "connection refused", "connection reset",
                  "getaddrinfo", "max retries exceeded", "network is unreachable")
_SERVER_HINTS = ("internal server error", "service unavailable", "bad gateway",
                 "gateway timeout", "server error")


def _status_code(exc: BaseException) -> int | None:
    """从异常自身/响应对象里取 HTTP 状态码(不同 SDK 字段名不同), 取不到返回 None"""
    for attr in ("status_code", "status", "http_status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    code = getattr(response, "status_code", None) if response is not None else None
    return code if isinstance(code, int) else None


def classify_stream_error(exc: BaseException) -> dict:
    """
    根据异常类型、HTTP 状态码与错误文本分类, 返回 {code, retryable, message}。
    判定顺序: 额度耗尽 → 鉴权 → 限流 → 超时 → 服务端 → 网络 → 未知兜底。
    """
    status = _status_code(exc)
    text = f"{type(exc).__name__} {exc}".lower()

    if isinstance(exc, TimeoutError) or any(h in text for h in _TIMEOUT_HINTS):
        return {"code": "timeout", "retryable": True,
                "message": "这次回答等太久了，已中断；请点「重新发送」再试一次"}

    if any(h in text for h in _QUOTA_HINTS) or (
            status in (402, 403) and any(
                w in text for w in ("quota", "free", "insufficient", "balance", "billing"))):
        return {
            "code": "quota",
            "retryable": False,
            "message": "模型服务的免费额度已用尽，暂时无法生成回答。请到模型服务控制台充值，"
                       "或关闭“仅使用免费额度”模式（或更换可用的 API Key）后再点「重新发送」",
        }

    if status in (401, 403) or any(h in text for h in _AUTH_HINTS):
        return {"code": "auth", "retryable": False,
                "message": "模型服务鉴权失败：API Key 无效、已停用或没有该模型权限，请检查配置后再试"}

    if status == 429 or any(h in text for h in _RATE_HINTS):
        return {"code": "rate_limit", "retryable": True,
                "message": "模型服务请求太频繁，请稍等几秒再点「重新发送」"}

    if status in (500, 502, 503, 504) or any(h in text for h in _SERVER_HINTS):
        return {"code": "server", "retryable": True,
                "message": "模型服务暂时不可用（服务端异常），请稍后点「重新发送」再试一次"}

    if isinstance(exc, ConnectionError) or any(h in text for h in _NETWORK_HINTS):
        return {"code": "network", "retryable": True,
                "message": "连接模型服务失败，请检查网络后再点「重新发送」"}

    return {"code": "unknown", "retryable": True,
            "message": "回答尚未完成，请点「重新发送」再试一次"}
