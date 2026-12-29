"""
登录与注册防护单测(不依赖 FastAPI/数据库, 用假时钟驱动)
"""
import threading
import uuid

from utils.auth_guard import (
    AttemptLock,
    RateLimiter,
    invite_ok,
    registration_policy,
)


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# ---------- AttemptLock: 登录失败锁定 ----------

def test_locks_after_threshold():
    guard = AttemptLock(3, 60, 30, clock=FakeClock())
    assert guard.fail("u") == 0
    assert guard.fail("u") == 0
    assert guard.fail("u") == 30       # 第 3 次触发锁定
    assert guard.retry_after("u") == 30


def test_retry_after_counts_down_and_unlocks():
    clock = FakeClock()
    guard = AttemptLock(2, 60, 30, clock=clock)
    guard.fail("u")
    guard.fail("u")
    clock.advance(10)
    assert guard.retry_after("u") == 20
    clock.advance(20)
    assert guard.retry_after("u") == 0
    # 解锁后重新计数, 第一次失败不再立即锁
    assert guard.fail("u") == 0


def test_failures_outside_window_expire():
    clock = FakeClock()
    guard = AttemptLock(3, 60, 30, clock=clock)
    guard.fail("u")
    clock.advance(61)
    guard.fail("u")
    assert guard.retry_after("u") == 0
    assert guard.fail("u") == 0        # 窗口内只有 2 次, 未达 3 次
    assert guard.fail("u") == 30       # 第 3 次达到阈值


def test_fail_during_lock_does_not_extend():
    clock = FakeClock()
    guard = AttemptLock(1, 60, 30, clock=clock)
    assert guard.fail("u") == 30
    clock.advance(20)
    assert guard.fail("u") == 10       # 锁定期间失败只回报剩余 10 秒, 不重置为 30
    clock.advance(10)
    assert guard.retry_after("u") == 0


def test_success_clears_failures():
    guard = AttemptLock(3, 60, 30, clock=FakeClock())
    guard.fail("u")
    guard.fail("u")
    guard.succeed("u")
    assert guard.fail("u") == 0        # 计数从 1 重新开始


def test_keys_are_independent():
    guard = AttemptLock(2, 60, 30, clock=FakeClock())
    guard.fail("a")
    guard.fail("a")
    assert guard.retry_after("a") == 30
    assert guard.retry_after("b") == 0


def test_memory_is_bounded():
    clock = FakeClock()
    guard = AttemptLock(5, 60, 30, max_keys=10, clock=clock)
    for i in range(50):
        guard.fail(f"k{i}")
    assert len(guard) <= 10
    clock.advance(120)
    guard.fail("current")
    assert len(guard) <= 10


def test_concurrent_failures_are_counted_exactly_once():
    guard = AttemptLock(5, 60, 30)
    results: list[int] = []

    def worker():
        results.append(guard.fail("shared"))

    threads = [threading.Thread(target=worker) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # 12 次并发失败: 前 4 次返回 0, 第 5 次触发锁定, 其余 8 次处于锁定中
    assert len(results) == 12
    assert sum(1 for r in results if r == 0) == 4
    assert sum(1 for r in results if r > 0) == 8


# ---------- RateLimiter: 注册频率限制 ----------

def test_rate_limiter_allows_then_blocks_with_retry_after():
    clock = FakeClock()
    limiter = RateLimiter(3, 100, clock=clock)
    assert limiter.hit("ip") == (True, 0)
    assert limiter.hit("ip") == (True, 0)
    assert limiter.hit("ip") == (True, 0)

    allowed, retry = limiter.hit("ip")
    assert allowed is False
    assert retry == 100

    clock.advance(40)
    allowed, retry = limiter.hit("ip")
    assert allowed is False
    assert retry == 60


def test_rate_limiter_window_slides():
    clock = FakeClock()
    limiter = RateLimiter(2, 100, clock=clock)
    limiter.hit("ip")                  # t=1000
    clock.advance(50)
    limiter.hit("ip")                  # t=1050
    assert limiter.hit("ip")[0] is False
    clock.advance(50)                  # t=1100, 第一条记录已满 100 秒出窗
    assert limiter.hit("ip") == (True, 0)


def test_rate_limiter_keys_are_independent():
    limiter = RateLimiter(1, 100, clock=FakeClock())
    assert limiter.hit("a") == (True, 0)
    assert limiter.hit("a")[0] is False
    assert limiter.hit("b") == (True, 0)


def test_rate_limiter_memory_is_bounded():
    clock = FakeClock()
    limiter = RateLimiter(2, 60, max_keys=10, clock=clock)
    for i in range(50):
        limiter.hit(f"ip{i}")
    assert len(limiter) <= 10


# ---------- 注册策略与邀请码 ----------

def test_registration_policy_defaults_open_without_invite():
    assert registration_policy({}) == {"allow_register": True, "invite_required": False}


def test_registration_can_be_disabled():
    for value in ("0", "false", "OFF", "no"):
        policy = registration_policy({"ALLOW_REGISTRATION": value})
        assert policy["allow_register"] is False


def test_registration_invite_code_enables_requirement():
    policy = registration_policy({"REGISTER_INVITE_CODE": "lz2026"})
    assert policy["invite_required"] is True


def test_blank_invite_code_means_not_required():
    for blank in ("", "   "):
        policy = registration_policy({"REGISTER_INVITE_CODE": blank})
        assert policy["invite_required"] is False


def test_invite_ok_uses_exact_match():
    assert invite_ok("lz2026", "lz2026") is True
    assert invite_ok(" lz2026 ", "lz2026") is True
    assert invite_ok("LZ2026", "lz2026") is False
    assert invite_ok("", "lz2026") is False
    assert invite_ok(None, "lz2026") is False


def test_invite_ok_false_when_not_configured():
    assert invite_ok("anything", "") is False
    assert invite_ok("", None) is False


# ---------- 模块级封装(登录锁定) ----------

def test_module_login_guard_locks_username_after_five_failures():
    from utils import auth_guard

    name = "guard_" + uuid.uuid4().hex[:8]
    ip = "192.0.2.10"
    for _ in range(4):
        assert auth_guard.record_login_failure(name, ip) == 0
    locked = auth_guard.record_login_failure(name, ip)
    assert locked > 0
    assert auth_guard.login_retry_after(name, ip) > 0

    # 登录成功清掉用户名计数: 用户名侧解锁(IP 失败 5 次未达 20 次阈值)
    auth_guard.record_login_success(name)
    assert auth_guard.login_retry_after(name, ip) == 0


# ---------- 默认管理员口令 ----------

def test_default_admin_uses_random_password_not_hardcoded(tmp_path, monkeypatch):
    """未配置 ADMIN_PASSWORD 时生成随机口令, 不再落到硬编码的 admin123"""
    from utils import auth

    monkeypatch.setattr(auth, "DB_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setattr(auth, "agent_config", {})
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.setattr(auth.secrets, "token_urlsafe", lambda n: "GeneratedPass123")

    auth._init_db()
    auth.ensure_default_admin()

    user = auth.authenticate("admin", "GeneratedPass123")
    assert user is not None and user["is_admin"] is True
    assert auth.authenticate("admin", "admin123") is None

    # 再次启动不覆盖既有管理员密码
    auth.ensure_default_admin()
    assert auth.authenticate("admin", "GeneratedPass123") is not None


def test_default_admin_respects_configured_password(tmp_path, monkeypatch):
    from utils import auth

    monkeypatch.setattr(auth, "DB_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setattr(auth, "agent_config", {})
    monkeypatch.setenv("ADMIN_PASSWORD", "ConfiguredPass456")
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)

    auth._init_db()
    auth.ensure_default_admin()
    assert auth.authenticate("admin", "ConfiguredPass456") is not None
