"""
对话流看门狗测试: 心跳保活、正常结束、总超时中断、后台异常透传
运行: pytest tests/test_stream_guard.py -q
"""
import threading
import time

import pytest

from utils.stream_guard import HEARTBEAT_TAG, iter_with_watchdog


def test_watchdog_passes_events_and_emits_heartbeat():
    def factory():
        def gen():
            yield ("answer", "a")
            time.sleep(0.16)
            yield ("answer", "b")
        return gen()

    events = list(iter_with_watchdog(factory, timeout=2.0, heartbeat=0.04))
    payloads = [item for item in events if item[0] != HEARTBEAT_TAG]
    assert payloads == [("answer", "a"), ("answer", "b")]
    # 等待生成器期间必须产出注释心跳
    assert any(item == (HEARTBEAT_TAG, None) for item in events)


def test_watchdog_times_out_when_generator_hangs():
    release = threading.Event()

    def factory():
        def gen():
            yield ("answer", "partial")
            release.wait(3)
            yield ("answer", "late")
        return gen()

    started = time.monotonic()
    got = []
    try:
        with pytest.raises(TimeoutError):
            for item in iter_with_watchdog(factory, timeout=0.15, heartbeat=0.03):
                got.append(item)
    finally:
        release.set()
    elapsed = time.monotonic() - started
    assert ("answer", "partial") in got
    assert elapsed < 2.0


def test_watchdog_propagates_worker_exception():
    def factory():
        def gen():
            yield ("answer", "x")
            raise ValueError("boom")
        return gen()

    events = iter_with_watchdog(factory, timeout=2.0, heartbeat=0.05)
    assert next(events) == ("answer", "x")
    with pytest.raises(ValueError, match="boom"):
        next(events)
