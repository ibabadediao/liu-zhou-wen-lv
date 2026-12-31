"""
行程路径规划: 相邻两站之间的真实路线、距离与耗时(步行/驾车)

- 地点解析复用 utils.itinerary_geo.resolve_place(同一份 place_geo_cache 缓存)
- 路线调用高德「方向」接口: 直线距离 ≤ 1.2km 先查步行, 失败或更远查驾车
- 结果按 (模式, 起点坐标, 终点坐标) 缓存到聊天库的 route_cache 表:
  成功缓存 30 天(路况耗时属于估算值, 过期重算), 查无路线缓存 1 天避免反复请求
- 接口异常不写缓存, 下次请求可重试; 折线点做等距抽稀(≤80 点)控制响应体大小

坐标均为 GCJ-02; 复用已有 AMAP_API_KEY / AMAP_PRIVATE_KEY, 不新增密钥。
"""
import json
import math
import sqlite3
import threading
from datetime import datetime, timedelta

from utils import chat_history
from utils.amap_client import amap_configured, amap_request
from utils.itinerary_geo import _paced_call, normalize_place_name, resolve_place
from utils.logger_handler import logger

# 直线距离在该值以内优先步行(米)
WALK_MAX_M = 1200
# 跨城/超远距离不做步行尝试, 直接驾车(米)
DRIVING_ONLY_M = 8000
# 折线最多保留的点数
MAX_POLYLINE_POINTS = 80

MODE_LABELS = {"walking": "步行", "driving": "驾车"}

_ROUTE_CACHE_VERSION = "v1"
_OK_TTL = timedelta(days=30)
_FAIL_TTL = timedelta(days=1)

_ROUTE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS route_cache (
    cache_key  TEXT PRIMARY KEY,
    status     TEXT NOT NULL,      -- ok / fail
    mode       TEXT,
    distance   INTEGER,            -- 米
    duration   INTEGER,            -- 秒
    polyline   TEXT,               -- JSON [[lng, lat], ...]
    updated_at TEXT NOT NULL
)
"""
_route_init_paths: set[str] = set()
_route_lock = threading.Lock()


def haversine_m(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    """两点球面直线距离(米)"""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def pick_mode(straight_m: float) -> str:
    """按直线距离选出行方式: 1.2km 内步行, 更远驾车"""
    return "walking" if straight_m <= WALK_MAX_M else "driving"


# ============ 路线缓存(与聊天库同一个 SQLite) ============

def _connect() -> sqlite3.Connection:
    db_path = chat_history.DB_PATH
    conn = chat_history._connect()
    with _route_lock:
        if db_path not in _route_init_paths:
            with conn:
                conn.execute(_ROUTE_TABLE_SQL)
            _route_init_paths.add(db_path)
    return conn


def _cache_key(mode: str, origin: tuple[float, float], dest: tuple[float, float]) -> str:
    return (f"{_ROUTE_CACHE_VERSION}:{mode}:"
            f"{origin[0]:.6f},{origin[1]:.6f}->{dest[0]:.6f},{dest[1]:.6f}")


def _cache_get(key: str) -> dict | None:
    """命中返回 {distance, duration, polyline} 或 {failed: True}; 未命中/过期返回 None"""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT status, distance, duration, polyline, updated_at FROM route_cache WHERE cache_key = ?",
            (key,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    try:
        age = datetime.now() - datetime.strptime(row["updated_at"], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None
    if row["status"] == "fail":
        return {"failed": True} if age < _FAIL_TTL else None
    if age >= _OK_TTL:
        return None
    try:
        polyline = json.loads(row["polyline"] or "[]")
    except Exception:
        polyline = []
    return {"distance": row["distance"] or 0, "duration": row["duration"] or 0,
            "polyline": polyline}


def _cache_put(key: str, status: str, mode: str, distance: int | None = None,
               duration: int | None = None, polyline: list | None = None) -> None:
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO route_cache(cache_key, status, mode, distance, duration, polyline, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(cache_key) DO UPDATE SET "
                "status = excluded.status, mode = excluded.mode, distance = excluded.distance, "
                "duration = excluded.duration, polyline = excluded.polyline, updated_at = excluded.updated_at",
                (key, status, mode, distance, duration,
                 json.dumps(polyline or [], ensure_ascii=False),
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
    finally:
        conn.close()


# ============ 高德方向接口 ============

def _to_int(value) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _parse_lnglat(text: str) -> list[float] | None:
    if not isinstance(text, str) or "," not in text:
        return None
    try:
        lng, lat = (float(x) for x in text.split(",")[:2])
    except ValueError:
        return None
    if not (70 < lng < 140 and 0 < lat < 60):
        return None
    return [round(lng, 6), round(lat, 6)]


def _extract_polyline(steps: list) -> list[list[float]]:
    """把 steps[].polyline("lng,lat;lng,lat") 合并成一条折线, 去重并抽稀"""
    points: list[list[float]] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        raw = str(step.get("polyline") or "")
        for seg in raw.split(";"):
            pt = _parse_lnglat(seg.strip())
            if not pt:
                continue
            if points and points[-1] == pt:
                continue
            points.append(pt)
    return _simplify(points, MAX_POLYLINE_POINTS)


def _simplify(points: list[list[float]], max_points: int) -> list[list[float]]:
    """等距抽稀: 保留首尾, 中间按步长取样"""
    if len(points) <= max_points:
        return points
    step = (len(points) - 1) / (max_points - 1)
    idx = sorted({int(round(i * step)) for i in range(max_points)})
    return [points[i] for i in idx]


def _fetch_direction(mode: str, origin: tuple[float, float], dest: tuple[float, float]) -> dict:
    """请求高德方向接口(步行/驾车), 返回距离(米)/耗时(秒)/折线"""
    path = "/v3/direction/walking" if mode == "walking" else "/v3/direction/driving"
    resp = _paced_call(amap_request, path, {
        "origin": f"{origin[0]:.6f},{origin[1]:.6f}",
        "destination": f"{dest[0]:.6f},{dest[1]:.6f}",
    })
    paths = (resp.get("route") or {}).get("paths") or []
    if not paths or not isinstance(paths[0], dict):
        raise RuntimeError("高德路径规划未返回路线")
    first = paths[0]
    distance, duration = _to_int(first.get("distance")), _to_int(first.get("duration"))
    if distance is None or duration is None:
        raise RuntimeError("高德路径规划缺少距离/耗时")
    return {"distance": distance, "duration": duration,
            "polyline": _extract_polyline(first.get("steps") or [])}


def _route_between(mode: str, origin: tuple[float, float],
                   dest: tuple[float, float]) -> dict | None:
    """带缓存的两点路线; 失败写短期 fail 缓存并返回 None"""
    key = _cache_key(mode, origin, dest)
    cached = _cache_get(key)
    if cached is not None:
        return None if cached.get("failed") else cached
    try:
        route = _fetch_direction(mode, origin, dest)
    except Exception as e:
        logger.warning(f"[itinerary_route]{MODE_LABELS.get(mode, mode)}路线失败 "
                       f"{origin}->{dest}: {e}")
        _cache_put(key, "fail", mode)
        return None
    _cache_put(key, "ok", mode, route["distance"], route["duration"], route["polyline"])
    return route


# ============ 行程级路径规划 ============

def plan_itinerary_routes(itinerary: dict) -> dict:
    """
    为每天相邻的已定位地点规划真实路线与用时
    :return: {"available": bool, "days": [{day, date, theme, segments, totalDistance,
              totalDuration, failed}], "resolved", "total", "failed"}
             segment: {fromIdx, toIdx, from, to, fromPlace, toPlace, mode, modeLabel,
                       distance(米), duration(秒), polyline([[lng,lat],...]), straightDistance}
    """
    days_in = itinerary.get("days") or []
    memo: dict[str, dict] = {}
    out_days = []
    resolved_total = total = failed_total = 0
    configured = amap_configured()

    for di, day in enumerate(days_in):
        items = day.get("items") or []
        located: list[dict] = []
        for ii, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            key = normalize_place_name(title)
            if key not in memo:
                memo[key] = resolve_place(title) if key else {
                    "resolved": False, "reason": "not_place", "query": ""
                }
            res = memo[key]
            total += 1
            if res.get("resolved"):
                resolved_total += 1
                located.append({
                    "idx": ii, "title": title,
                    "place": res.get("place") or title,
                    "lng": res["lng"], "lat": res["lat"],
                })

        segments = []
        day_failed = 0
        for a, b in zip(located, located[1:]):
            straight = haversine_m(a["lng"], a["lat"], b["lng"], b["lat"])
            mode = pick_mode(straight)
            origin, dest = (a["lng"], a["lat"]), (b["lng"], b["lat"])
            route = _route_between(mode, origin, dest) if configured else None
            # 步行没规划出来(过街/封路等)时退回驾车再试一次
            if not route and configured and mode == "walking" and straight <= DRIVING_ONLY_M:
                mode = "driving"
                route = _route_between(mode, origin, dest)
            if not route:
                day_failed += 1
                continue
            segments.append({
                "fromIdx": a["idx"],
                "toIdx": b["idx"],
                "from": a["title"],
                "to": b["title"],
                "fromPlace": a["place"],
                "toPlace": b["place"],
                "mode": mode,
                "modeLabel": MODE_LABELS[mode],
                "distance": route["distance"],
                "duration": route["duration"],
                "straightDistance": int(round(straight)),
                "polyline": route["polyline"],
            })

        failed_total += day_failed
        out_days.append({
            "day": day.get("day", di + 1),
            "date": day.get("date") or "",
            "theme": day.get("theme") or "",
            "segments": segments,
            "totalDistance": sum(s["distance"] for s in segments),
            "totalDuration": sum(s["duration"] for s in segments),
            "failed": day_failed,
        })

    return {
        "available": configured,
        "days": out_days,
        "resolved": resolved_total,
        "total": total,
        "failed": failed_total,
    }
