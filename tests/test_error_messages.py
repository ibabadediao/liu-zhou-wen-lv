"""
异常分类测试: 把模型服务的底层错误翻译成用户看得懂、可操作的中文提示。
运行: pytest tests/test_error_messages.py -q
"""
import pytest

from utils.error_messages import classify_stream_error


class FakeApiError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def test_quota_exhausted_dashscope_403():
    """阿里云百炼免费额度用尽: 403 原文必须识别为 quota 且不可重试"""
    exc = FakeApiError(
        "Error code: 403 - {'error': {'message': 'Free quota exhausted. To continue accessing "
        "the model on a paid basis, please add funds or disable the \"use free tier only\" "
        "mode in the management console.', 'type': 'insufficient_quota'}}",
        status_code=403,
    )
    r = classify_stream_error(exc)
    assert r["code"] == "quota"
    assert r["retryable"] is False
    assert "免费额度已用尽" in r["message"]
    assert "重新发送" in r["message"]


def test_quota_by_text_only():
    """即使异常没带状态码, 仅凭错误文本也能识别额度耗尽"""
    r = classify_stream_error(RuntimeError("insufficient_quota: free tier limit reached"))
    assert r["code"] == "quota"
    assert r["retryable"] is False


def test_auth_failure_401_and_403_without_quota():
    r401 = classify_stream_error(FakeApiError("Unauthorized", status_code=401))
    assert r401["code"] == "auth" and r401["retryable"] is False
    assert "鉴权失败" in r401["message"]

    r403 = classify_stream_error(FakeApiError("Forbidden", status_code=403))
    assert r403["code"] == "auth" and r403["retryable"] is False


def test_rate_limit_429():
    r = classify_stream_error(FakeApiError("Rate limit reached: too many requests", status_code=429))
    assert r["code"] == "rate_limit"
    assert r["retryable"] is True


def test_timeout_keeps_existing_message():
    r = classify_stream_error(TimeoutError("本轮回答超过 180s 未完成"))
    assert r["code"] == "timeout"
    assert r["retryable"] is True
    assert "这次回答等太久了" in r["message"]


def test_network_and_server_errors():
    r_net = classify_stream_error(ConnectionError("Connection reset by peer"))
    assert r_net["code"] == "network" and r_net["retryable"] is True

    r_srv = classify_stream_error(FakeApiError("Service Unavailable", status_code=503))
    assert r_srv["code"] == "server" and r_srv["retryable"] is True


def test_unknown_falls_back_to_generic_message():
    r = classify_stream_error(ValueError("something odd"))
    assert r["code"] == "unknown"
    assert r["retryable"] is True
    assert r["message"] == "回答尚未完成，请点「重新发送」再试一次"


@pytest.mark.parametrize("exc", [RuntimeError(""), ValueError("x"), FakeApiError("x")])
def test_always_returns_complete_dict(exc):
    r = classify_stream_error(exc)
    assert set(r) == {"code", "retryable", "message"}
    assert isinstance(r["message"], str) and r["message"]
    assert isinstance(r["retryable"], bool)
