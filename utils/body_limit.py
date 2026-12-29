"""
请求体大小限制中间件(纯 ASGI)

用途: 对话等 JSON 接口在进入 Pydantic 解析前就拦住超大请求体,
避免构造几十 MB 的 JSON 把内存吃满; 文件上传接口单独豁免, 由上传逻辑自己限流。

三条路径:
1. 声明了 Content-Length 且超限: 连请求体都不读, 直接 413
2. 声明了 Content-Length 且未超限: 按 HTTP 语义服务端会按该长度收包, 直接放行
3. 没有 Content-Length(分块传输): 边收边累计, 超限立即 413; 未超限则缓冲后原样交给内层应用
   (必须在中间件里把响应定成 413: 若靠抛异常中断内层读包, FastAPI 会把它吞成 400 "error parsing the body")
"""
import json


class BodySizeLimitMiddleware:
    def __init__(self, app, max_bytes: int, exempt_prefixes: tuple[str, ...] = ()):
        self.app = app
        self.max_bytes = max(1, int(max_bytes))
        self.exempt_prefixes = tuple(exempt_prefixes)

    def _is_exempt(self, path: str) -> bool:
        for prefix in self.exempt_prefixes:
            base = prefix.rstrip("/")
            if path == base or path.startswith(base + "/"):
                return True
        return False

    async def _reject(self, send) -> None:
        body = json.dumps(
            {"detail": f"请求体过大，最多 {self.max_bytes // 1024}KB"},
            ensure_ascii=False,
        ).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or self._is_exempt(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        declared = None
        for key, value in scope.get("headers") or ():
            if key == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = None
                break

        # 路径 1/2: 有合法 Content-Length 时按声明值判断即可, 无需缓冲
        if declared is not None:
            if declared > self.max_bytes:
                await self._reject(send)
                return
            await self.app(scope, receive, send)
            return

        # 路径 3: 没有 Content-Length(分块传输), 先收到完整请求体并计数
        messages = []
        received = 0
        while True:
            message = await receive()
            messages.append(message)
            if message.get("type") != "http.request":
                break
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                await self._reject(send)
                return
            if not message.get("more_body"):
                break

        async def replay_receive():
            if messages:
                return messages.pop(0)
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)
