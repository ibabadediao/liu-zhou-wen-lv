"""当前请求的用户上下文(ContextVar): 供工具层读取「正在对话的是谁」。

为什么不用全局变量: SSE 对话在生成器里执行, 多个请求可能并发;
ContextVar 随 Python 上下文(线程/协程)自动隔离, main.py 在 event_stream 入口 set、
finally reset, 工具(remember_preference 等)在同一个上下文里读取即可。
"""
from contextvars import ContextVar

current_user_id: ContextVar[int | None] = ContextVar("current_user_id", default=None)
current_username: ContextVar[str | None] = ContextVar("current_username", default=None)
