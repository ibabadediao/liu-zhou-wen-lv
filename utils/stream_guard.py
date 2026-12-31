"""
对话流看门狗: 防止工具/模型单次调用偶发挂起把整轮 SSE 无限卡住。

背景:
    execute_stream 是同步阻塞生成器, 一旦内部某次网络调用长时间无响应(如嵌入接口),
    后端既不会发送 end 也不会断开连接, 前端只能一直等。这里把生成器放到后台线程消费,
    主线程按心跳间隔轮询:
    - 有事件立即按原样产出
    - 长时间无事件产出心跳标记, 上层据此写 SSE 注释保活, 同时让前端知道连接还活着
    - 超过总时限抛出 TimeoutError, 上层走统一的"中断 + 前端可重试"收尾
"""
import contextvars
import queue
import threading
import time

HEARTBEAT_TAG = "__heartbeat__"
DEFAULT_HEARTBEAT_SECONDS = 10
DEFAULT_TURN_TIMEOUT_SECONDS = 180


def iter_with_watchdog(factory, *, timeout: float = DEFAULT_TURN_TIMEOUT_SECONDS,
                       heartbeat: float = DEFAULT_HEARTBEAT_SECONDS):
    """
    包装一个返回迭代器的工厂函数, 增加心跳与总超时保护。

    :param factory: 无参函数, 返回 (kind, text) 二元组生成器; 放到后台线程里执行
    :param timeout: 本轮总时限(秒), 超过后抛出 TimeoutError
    :param heartbeat: 心跳间隔(秒), 期间没有事件时产出 (HEARTBEAT_TAG, None)
    :yield: 原生成器的 (kind, text), 以及心跳标记
    """
    events: "queue.Queue[tuple[str, object]]" = queue.Queue()

    def worker():
        try:
            for item in factory():
                events.put(("item", item))
            events.put(("done", None))
        except BaseException as e:  # noqa: BLE001 - 原样转交给消费端抛出
            events.put(("error", e))

    # daemon 线程: 即使超时被上层放弃, 也不会阻止进程退出
    # 复制调用方 Context 后再运行: 新线程默认空上下文, 不复制会让 current_user_id 等 ContextVar 丢失
    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(worker,), daemon=True, name="chat-stream-worker").start()

    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"本轮回答超过 {timeout:g}s 未完成")
        try:
            tag, payload = events.get(timeout=min(heartbeat, remaining))
        except queue.Empty:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"本轮回答超过 {timeout:g}s 未完成")
            yield (HEARTBEAT_TAG, None)
            continue

        if tag == "item":
            yield payload
        elif tag == "error":
            raise payload
        else:
            return
