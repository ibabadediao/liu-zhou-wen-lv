"""
登录与注册防护(进程内状态, 纯逻辑可单测)

- 登录失败锁定: 同一用户名 / 同一 IP 在时间窗口内失败达到阈值后临时锁定
- 注册频率限制: 同一 IP 在时间窗口内最多尝试发起若干次注册
- 注册策略: 开放开关 + 可选邀请码, 由部署方通过环境变量控制

为什么用进程内计数而不是落库:
- 当前部署固定单 worker(Dockerfile --workers 1), 进程内状态即可生效
- 重启后计数清零只会让攻击者多一次机会, 不影响正常用户
- 不增加数据库写放大, 也不引入新的表迁移
"""
import hmac
import os
import threading
import time

# ---------- 默认参数(可用环境变量覆盖) ----------
LOGIN_MAX_FAILURES = 5            # 同一用户名窗口内允许的失败次数
LOGIN_WINDOW_SECONDS = 900        # 失败计数窗口: 15 分钟
LOGIN_LOCK_SECONDS = 300          # 用户名达到阈值后的锁定时长: 5 分钟
IP_MAX_FAILURES = 20              # 同一 IP 窗口内允许的失败次数(覆盖多账号撞库)
IP_LOCK_SECONDS = 900             # IP 达到阈值后的锁定时长: 15 分钟
REGISTER_MAX_PER_WINDOW = 10      # 同一 IP 注册窗口内最多尝试次数
REGISTER_WINDOW_SECONDS = 3600    # 注册计数窗口: 1 小时
MAX_KEYS = 20000                  # 内存上限, 超过后清理过期项


class AttemptLock:
    """
    失败计数 + 临时锁定。

    - fail(key): 记一次失败; 达到阈值时进入锁定并返回剩余锁定秒数(0 表示未锁定)
    - retry_after(key): 当前锁定剩余秒数; 未锁定返回 0; 锁定过期后自动清零计数
    - succeed(key): 清除该 key 的失败记录
    """

    def __init__(self, max_failures: int, window_seconds: float, lock_seconds: float,
                 max_keys: int = MAX_KEYS, clock=time.monotonic):
        self._max_failures = max(1, int(max_failures))
        self._window = float(window_seconds)
        self._lock_seconds = float(lock_seconds)
        self._max_keys = max(1, int(max_keys))
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[str, dict] = {}

    def retry_after(self, key: str) -> int:
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if not entry:
                return 0
            if entry["locked_until"] > now:
                return max(1, int(entry["locked_until"] - now + 0.999))
            if entry["locked_until"]:
                # 锁定已到期: 清空记录, 下次失败重新计数
                self._entries.pop(key, None)
            return 0

    def fail(self, key: str) -> int:
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry and entry["locked_until"]:
                if entry["locked_until"] > now:
                    # 锁定期间重复请求不延长锁定, 只回报剩余时间
                    return max(1, int(entry["locked_until"] - now + 0.999))
                entry = None  # 锁定到期, 重新开始

            if entry is None:
                entry = {"failures": [], "locked_until": 0.0}
                self._entries[key] = entry

            failures = [t for t in entry["failures"] if now - t <= self._window]
            failures.append(now)
            if len(failures) >= self._max_failures:
                entry["locked_until"] = now + self._lock_seconds
                entry["failures"] = []
                locked = max(1, int(self._lock_seconds + 0.999))
            else:
                entry["failures"] = failures
                locked = 0
            self._prune(now, keep=key)
            return locked

    def succeed(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def _expired(self, entry: dict, now: float) -> bool:
        if entry["locked_until"] > now:
            return False
        if entry["locked_until"]:
            return True
        return all(now - t > self._window for t in entry["failures"])

    def _prune(self, now: float, keep: str = "") -> None:
        if len(self._entries) <= self._max_keys:
            return
        expired = [k for k, e in self._entries.items() if self._expired(e, now)]
        for k in expired:
            self._entries.pop(k, None)
        # 仍然超限(大量活跃 key): 丢弃最早插入且未锁定的记录
        overflow = len(self._entries) - self._max_keys
        if overflow <= 0:
            return
        for k in list(self._entries.keys()):
            if overflow <= 0:
                break
            if k == keep or self._entries[k]["locked_until"] > now:
                continue
            self._entries.pop(k, None)
            overflow -= 1

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


class RateLimiter:
    """滑动窗口限流: window_seconds 内同一 key 最多 max_events 次"""

    def __init__(self, max_events: int, window_seconds: float,
                 max_keys: int = MAX_KEYS, clock=time.monotonic):
        self._max_events = max(1, int(max_events))
        self._window = float(window_seconds)
        self._max_keys = max(1, int(max_keys))
        self._clock = clock
        self._lock = threading.Lock()
        self._events: dict[str, list[float]] = {}

    def hit(self, key: str) -> tuple[bool, int]:
        """记一次请求并返回 (是否放行, 被拒时重试等待秒数)"""
        now = self._clock()
        with self._lock:
            events = [t for t in self._events.get(key, []) if now - t < self._window]
            if len(events) >= self._max_events:
                retry = max(1, int(self._window - (now - events[0]) + 0.999))
                self._events[key] = events
                return False, retry
            events.append(now)
            self._events[key] = events
            self._prune(now)
            return True, 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def _prune(self, now: float) -> None:
        if len(self._events) <= self._max_keys:
            return
        expired = [k for k, ev in self._events.items()
                   if not ev or now - ev[-1] >= self._window]
        for k in expired:
            self._events.pop(k, None)
        overflow = len(self._events) - self._max_keys
        if overflow <= 0:
            return
        for k in list(self._events.keys()):
            if overflow <= 0:
                break
            self._events.pop(k, None)
            overflow -= 1

    def __len__(self) -> int:
        with self._lock:
            return len(self._events)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(1, int(str(raw).strip()))
    except ValueError:
        return default


# ---------- 模块级实例(整个进程共享, 线程安全) ----------
_user_guard = AttemptLock(
    max_failures=_env_int("LOGIN_MAX_FAILURES", LOGIN_MAX_FAILURES),
    window_seconds=LOGIN_WINDOW_SECONDS,
    lock_seconds=_env_int("LOGIN_LOCK_SECONDS", LOGIN_LOCK_SECONDS),
)
_ip_guard = AttemptLock(
    max_failures=_env_int("IP_MAX_FAILURES", IP_MAX_FAILURES),
    window_seconds=LOGIN_WINDOW_SECONDS,
    lock_seconds=IP_LOCK_SECONDS,
)
_register_limiter = RateLimiter(
    max_events=_env_int("REGISTER_MAX_PER_HOUR", REGISTER_MAX_PER_WINDOW),
    window_seconds=REGISTER_WINDOW_SECONDS,
)


def _user_key(username: str) -> str:
    return "user:" + (username or "").strip().lower()


def _ip_key(ip: str) -> str:
    return "ip:" + (ip or "unknown").strip()


def login_retry_after(username: str, ip: str) -> int:
    """当前是否处于登录锁定, 返回剩余秒数(0 表示可继续尝试)"""
    return max(_user_guard.retry_after(_user_key(username)),
               _ip_guard.retry_after(_ip_key(ip)))


def record_login_failure(username: str, ip: str) -> int:
    """记录一次登录失败, 返回本次触发后的剩余锁定秒数(0 表示未锁定)"""
    return max(_user_guard.fail(_user_key(username)),
               _ip_guard.fail(_ip_key(ip)))


def record_login_success(username: str) -> None:
    """
    登录成功: 清除该用户名的失败计数。
    不清 IP 计数, 避免拿一个正常账号把撞库 IP 的失败记录"洗白"。
    """
    _user_guard.succeed(_user_key(username))


def register_attempt(ip: str) -> tuple[bool, int]:
    """登记一次注册请求, 返回 (是否放行, 被拒时等待秒数)"""
    return _register_limiter.hit(_ip_key(ip))


def _flag(value, default: bool) -> bool:
    if value is None or not str(value).strip():
        return default
    return str(value).strip().lower() not in {"0", "false", "off", "no"}


def registration_policy(env=None) -> dict:
    """
    注册策略: 是否开放注册 + 是否需要邀请码(供接口与前端登录页共用)。
    默认开放注册; ALLOW_REGISTRATION=0 关闭; 配置 REGISTER_INVITE_CODE 后必须填对邀请码。
    """
    source = os.environ if env is None else env
    code = str(source.get("REGISTER_INVITE_CODE", "") or "").strip()
    return {
        "allow_register": _flag(source.get("ALLOW_REGISTRATION"), True),
        "invite_required": bool(code),
    }


def invite_ok(got: str | None, expected: str | None) -> bool:
    """常量时间比较邀请码; 未配置邀请码时保守返回 False(调用方不应走到这里)"""
    expected = str(expected or "").strip()
    if not expected:
        return False
    return hmac.compare_digest(str(got or "").strip(), expected)
