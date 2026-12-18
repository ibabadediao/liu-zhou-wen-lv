"""
行程地图: 把行程条目里的文字地点解析为经纬度, 并生成地图接口所需的数据

- 地点解析: 高德 POI 文本检索(限柳州) → 输入提示联想(俗称/别称召回) → 地理编码兜底;
  文本/联想候选按名称匹配分重排取最优; 结果按地点名缓存在聊天库里
  (复用已有 AMAP_API_KEY / AMAP_PRIVATE_KEY, 不新增密钥; 首次解析后命中缓存不再请求)
- 静态路线图: 复用高德静态地图 Web 服务接口生成 PNG, 无 JS 密钥时前端降级展示
- 坐标全部为高德 GCJ-02, 地图服务为高德(合规白名单内)

边界约定:
1. 只有"像地点"的条目才解析; 「酒店休息」「返回酒店」「午餐」这类事务性安排不强行打到
   模糊匹配的 POI 上(高德会把"返回酒店"匹到某个同名酒店, 钉错位置比不钉更糟)
2. 接口异常/未配置 key 不写缓存, 下次请求可恢复; 明确查无此地才写 miss 缓存(7 天过期)
3. 条目可被用户编辑, 地图数据始终按当前标题实时解析, 不做行程级缓存
"""
import math
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from functools import lru_cache

from utils import chat_history
from utils.amap_client import amap_configured, amap_request, amap_request_bytes
from utils.logger_handler import logger

# 柳州城区中心(高德 GCJ-02), 没有任何可定位条目时作为地图默认中心
LIUZHOU_CENTER = (109.4146, 24.3264)
CITY = "柳州"

# 每天一种路线/标注颜色, 对应设计令牌: 碧水深 / 紫荆粉深 / 金 / 柳绿 / 红
DAY_COLORS = ["0x35697A", "0xA3476A", "0xA2802F", "0x5E8A5C", "0xA83A2E"]

# 静态地图单次请求的最小间隔(秒): 个人 key 有 QPS 限制, 串行化 + 间隔避免 10021 限流
_MIN_INTERVAL = 0.35
_pace_lock = threading.Lock()
_last_call = 0.0

# 坐标圆点上的标注字符(高德静态地图 label 只支持英文/数字)
_LABELS = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


# ============ 地点名清洗 ============

_BRACKET_RE = re.compile(r"[（(【\[][^）)】\]]*[）)】\]]")
_LABEL_PREFIX_RE = re.compile(
    r"^(?:早餐|午餐|晚餐|夜宵|住宿|交通|景点|上午|中午|下午|晚上|Day\s*\d+|D\d+)\s*[：:]\s*",
    re.IGNORECASE,
)
_ACTION_PREFIX_RE = re.compile(
    r"^(?:乘车前往|驾车前往|步行前往|前往|抵达|到达|出发前往|出发去|出发|返回|回到|入住|参观|游览|打卡|品尝|体验|去)"
)
_ACTION_SUFFIX_RE = re.compile(
    r"(?:游玩|游览|参观|打卡|逛吃|散步|看夜景|看日出|夜景|休整|休息|办理入住|入住|寄存行李|用餐|就餐|夜宵|早餐|午餐|晚餐|自由活动|拍照|返程"
    r"|(?:坐|乘|搭)(?:水上公交|游船|游轮|轮渡|公交|地铁|观光车|缆车))$"
)

# 纯事务性/泛称, 不是可定位的地点
_GENERIC_NAMES = {
    "酒店", "住宿", "民宿", "客栈", "宾馆", "午餐", "晚餐", "早餐", "夜宵",
    "休息", "自由活动", "返程", "回家", "出发", "抵达", "办理入住", "入住",
    "柳州", "柳州市", "市区", "附近", "酒店附近", "住宿酒店", "酒店休息",
}

# 地名常见通缀, 比对名称相似度时先去掉再比
_PLACE_SUFFIXES = (
    "游客中心", "风景区", "旅游区", "景区", "公园", "广场", "古镇", "古寨",
    "博物馆", "纪念馆", "步行街", "美食街", "菜市", "市场", "火车站",
    "高铁站", "汽车站", "总店", "分店", "旗舰店", "店", "站", "码头",
)


def normalize_place_name(title: str) -> str:
    """
    把行程条目标题清洗成适合检索的地点名; 不是地点时返回空串

    「午餐：聚宝螺蛳粉（总店）」→「聚宝螺蛳粉」
    「返回酒店休息」→「」（泛称, 不定位）
    """
    text = str(title or "").strip()
    if not text:
        return ""
    text = _LABEL_PREFIX_RE.sub("", text)
    text = _BRACKET_RE.sub("", text)
    # 「五星步行街—风情港宵夜」「柳州站→酒店」这类串联写法只取第一个地点去定位
    text = re.split(r"[—–→]|->|－", text, maxsplit=1)[0].strip()
    # 反复去前缀动词/后缀动作词, 最多 4 轮避免死循环
    for _ in range(4):
        before = text
        text = _ACTION_PREFIX_RE.sub("", text).strip()
        text = _ACTION_SUFFIX_RE.sub("", text).strip()
        if text == before:
            break
    text = text.strip(" ·-—/｜|,，。.")
    if len(text) < 2 or text in _GENERIC_NAMES:
        return ""
    if len(text) > 40:
        text = text[:40]
    return text


def _norm_name(text: str) -> str:
    """比对用: 去括号、空格与标点"""
    s = _BRACKET_RE.sub("", str(text or ""))
    return re.sub(r"[\s·\-—_/、,，。\.\"'“”‘’《》<>]+", "", s)


def _strip_place_suffix(name: str) -> str:
    """去掉结尾通缀, 但至少留 2 个字"""
    out = name
    changed = True
    while changed and len(out) > 2:
        changed = False
        for suf in _PLACE_SUFFIXES:
            if out.endswith(suf) and len(out) - len(suf) >= 2:
                out = out[: -len(suf)]
                changed = True
                break
    return out


def _is_subsequence(short: str, long: str) -> bool:
    """short 的字符是否按顺序出现在 long 里(中文简称对全称常见这种省略)"""
    it = iter(long)
    return all(ch in it for ch in short)


def _name_score(query: str, candidate: str) -> int:
    """
    检索词与候选名的匹配分, 0 表示不接受; 分数越高越可信

    规则收得比较紧:
    - 名字完全相同 / 或候选项以检索词开头(「马鞍山」→「马鞍山公园」)才算
    - 检索词是候选项的一部分且检索词 ≥4 字(「聚宝螺蛳粉」→「正宗老牌聚宝螺蛳粉」)
    - 简称对全称: 检索词是候选名的有序子序列(「五星步行街」→「五星商业步行街」)
    - 去掉"公园/景区/店"等通缀后完全相同(「五星步行街」≈「五星美食街」, 但分数最低,
      多个候选同时命中时会被「五星商业步行街」压过)
    避免「螺蛳粉」这种品类词被随手钉到某一家同名店上
    """
    q = _norm_name(query)
    c = _norm_name(candidate)
    if not q or not c:
        return 0
    if q == c:
        return 100
    if len(q) >= 3 and c.startswith(q):
        extra = c[len(q):]
        # 只有"检索词 + 通用地名后缀"才算同一地点(马鞍山→马鞍山公园);
        # 仅是前缀碰巧的商家名(五星步行街→五星步行街美宿酒店)给低分
        if any(extra == suf for suf in _PLACE_SUFFIXES) or extra in ("", "附近", "路口"):
            return 92
        return 62
    if len(q) >= 4 and q in c:
        prefix = c[: c.find(q)]
        # 仅当"地名前带行政区划前缀"(广西…鱼峰区龙潭公园)或检索词够长(≥5字品牌名)时接受包含;
        # 防止品类词被嵌在其他地名里的设施名带偏(水上公交→窑埠古镇水上公交码头)
        if len(q) >= 5 or re.search(r"(省|市|区|县)$", prefix):
            return max(70, 88 - 2 * (len(c) - len(q)))
        return 0
    if len(q) >= 4 and _is_subsequence(q, c):
        # 子序列: 检索词占候选名比例越高越可信, 5/7 的「五星商业步行街」高于 5/9 的分店口
        return 66 + int(18 * len(q) / len(c))
    if len(q) >= 3 and c in q:
        return 82
    sq, sc = _strip_place_suffix(q), _strip_place_suffix(c)
    if len(sq) >= 2 and sq == sc:
        return 60
    return 0


def _name_matches(query: str, candidate: str) -> bool:
    """检索词与结果名是否对得上, 防止模糊检索钉错地方(例: 搜「水上公交」不能钉到「龙潭公园」)"""
    return _name_score(query, candidate) > 0


# ============ 地点解析缓存(与聊天库同一个 SQLite) ============

_GEO_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS place_geo_cache (
    query_key  TEXT PRIMARY KEY,
    status     TEXT NOT NULL,      -- ok / miss
    lng        REAL,
    lat        REAL,
    place      TEXT,
    address    TEXT,
    updated_at TEXT NOT NULL
)
"""
_init_paths: set[str] = set()
_MISS_TTL = timedelta(days=7)
# 解析规则升级后递增, 旧缓存键自动作废重新解析一次(避免沿用旧规则钉错的结果)
_CACHE_VERSION = "v4"


def _cache_key(cleaned: str) -> str:
    return f"{_CACHE_VERSION}:{cleaned}"


def _connect() -> sqlite3.Connection:
    db_path = chat_history.DB_PATH
    conn = chat_history._connect()
    if db_path not in _init_paths:
        with conn:
            conn.execute(_GEO_TABLE_SQL)
        _init_paths.add(db_path)
    return conn


def _cache_get(key: str) -> dict | None:
    """读缓存; miss 记录过期后视为未命中(允许重新检索)"""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT status, lng, lat, place, address, updated_at "
            "FROM place_geo_cache WHERE query_key = ?",
            (key,),
        ).fetchone()
        if not row:
            return None
        if row["status"] == "ok":
            return {"resolved": True, "lng": row["lng"], "lat": row["lat"],
                    "place": row["place"] or "", "address": row["address"] or ""}
        try:
            updated = datetime.strptime(row["updated_at"], "%Y-%m-%d %H:%M:%S")
            if datetime.now() - updated < _MISS_TTL:
                return {"resolved": False}
        except Exception:
            return {"resolved": False}
        return None
    finally:
        conn.close()


def _cache_put(key: str, status: str, lng=None, lat=None, place="", address=""):
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO place_geo_cache(query_key, status, lng, lat, place, address, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(query_key) DO UPDATE SET "
                "status = excluded.status, lng = excluded.lng, lat = excluded.lat, "
                "place = excluded.place, address = excluded.address, updated_at = excluded.updated_at",
                (key, status, lng, lat, place, address,
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
    finally:
        conn.close()


# ============ 高德检索 ============

def _paced_call(fn, path: str, params: dict):
    """串行化所有高德调用并保持最小间隔, 防止触发 QPS 限流"""
    global _last_call
    with _pace_lock:
        wait = _MIN_INTERVAL - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            return fn(path, params)
        finally:
            _last_call = time.monotonic()


def _parse_location(raw) -> tuple[float, float] | None:
    if not isinstance(raw, str) or "," not in raw:
        return None
    try:
        lng, lat = (float(x) for x in raw.split(",")[:2])
    except ValueError:
        return None
    # 防脏数据: 经纬度必须在合理范围内
    if not (70 < lng < 140 and 0 < lat < 60):
        return None
    return round(lng, 6), round(lat, 6)


def _search_poi(name: str) -> dict | None:
    """高德 POI 文本检索(限柳州城区及辖县), 在候选里按名称匹配分选最优"""
    resp = _paced_call(amap_request, "/v3/place/text", {
        "keywords": name,
        "city": CITY,
        "citylimit": "true",
        "offset": "10",
        "page": "1",
        "extensions": "base",
    })
    return _pick_best_candidate(name, resp.get("pois") or [], is_tip=False)


def _search_inputtips(name: str) -> dict | None:
    """
    高德输入提示联想: 对俗称/长名称/别称召回更准
    (例: 搜「柳江音乐喷泉」POI 检索 0 条, 输入提示直接给出「柳江大型音乐喷泉」)
    """
    resp = _paced_call(amap_request, "/v3/assistant/inputtips", {
        "keywords": name,
        "city": CITY,
        "citylimit": "true",
        "datatype": "all",
    })
    return _pick_best_candidate(name, resp.get("tips") or [], is_tip=True)


def _candidate_fields(item: dict, is_tip: bool) -> dict | None:
    """统一 pois / tips 两种结构的名称、坐标、地址; 无效或对不上名称的丢弃"""
    name = str(item.get("name") or "").strip()
    loc = _parse_location(item.get("location"))
    if not name or not loc:
        return None
    address = item.get("address")
    if isinstance(address, list):          # 输入提示的 1 号线等线路会返回空数组
        address = ""
    if is_tip and not address:
        district = item.get("district")
        address = district if isinstance(district, str) else ""
    addr = address.strip() if isinstance(address, str) else ""
    return {"name": name, "lng": loc[0], "lat": loc[1], "address": addr}


def _pick_best_candidate(query: str, raw_items: list[dict], is_tip: bool = False) -> dict | None:
    """
    在候选列表中按 _name_score 选分数最高者; 分数相同按接口原顺序(通常相关度更高),
    避免高德把近似但不同性质的 POI 排在前面时被首条命中带偏(如「五星步行街」→「五星美食街」)
    """
    best, best_score = None, 0
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        cand = _candidate_fields(item, is_tip)
        if not cand:
            continue
        score = _name_score(query, cand["name"])
        if score > best_score:
            best, best_score = cand, score
    if not best:
        return None
    return {
        "lng": best["lng"], "lat": best["lat"],
        "place": best["name"], "address": best["address"],
    }


def _geocode(name: str) -> dict | None:
    """POI 检索无匹配时用地理编码兜底, 同样要求结果名能对上"""
    address = name if name.startswith("柳州") else f"柳州市{name}"
    resp = _paced_call(amap_request, "/v3/geocode/geo", {"address": address})
    geocodes = resp.get("geocodes") or []
    if not geocodes:
        return None
    first = geocodes[0]
    loc = _parse_location(first.get("location"))
    formatted = first.get("formatted_address") or ""
    # 只接受落到兴趣点/门牌号/乡镇/村庄等具体级别, 且名称对得上; 落到"柳州市"或某区级不采用
    level = first.get("level") or ""
    if not loc or level in ("省", "市", "区县", "开发区"):
        return None
    if not _name_matches(name, formatted):
        return None
    return {"lng": loc[0], "lat": loc[1], "place": name, "address": formatted}


def resolve_place(title: str) -> dict:
    """
    把单个行程条目解析为坐标

    :return: {"resolved": True, "lng", "lat", "place", "address", "query"}
             或 {"resolved": False, "reason": not_place / not_found / unavailable, ...}
    """
    cleaned = normalize_place_name(title)
    if not cleaned:
        return {"resolved": False, "reason": "not_place", "query": ""}

    cache_key = _cache_key(cleaned)
    cached = _cache_get(cache_key)
    if cached is not None:
        if cached["resolved"]:
            return {**cached, "query": cleaned, "reason": ""}
        return {"resolved": False, "reason": "not_found", "query": cleaned}

    if not amap_configured():
        return {"resolved": False, "reason": "unavailable", "query": cleaned}

    # 三个接口依次兜底: POI 文本检索 → 输入提示联想(俗称/别称召回更强) → 地理编码;
    # 各接口独立捕获异常, 限流/网络等异常不写 miss 缓存, 下次请求可重试
    errors = 0
    found = None
    try:
        found = _search_poi(cleaned)
    except Exception as e:
        if "ENGINE_RESPONSE_DATA_ERROR" in str(e):
            logger.info(f"[itinerary_geo]POI 检索「{cleaned}」无有效结果: {e}")
        else:
            errors += 1
            logger.warning(f"[itinerary_geo]POI 检索「{cleaned}」异常: {e}")
    if not found:
        try:
            found = _search_inputtips(cleaned)
        except Exception as e:
            if "ENGINE_RESPONSE_DATA_ERROR" in str(e):
                logger.info(f"[itinerary_geo]输入提示「{cleaned}」无有效结果: {e}")
            else:
                errors += 1
                logger.warning(f"[itinerary_geo]输入提示「{cleaned}」异常: {e}")
    if not found:
        try:
            found = _geocode(cleaned)
        except Exception as e:
            if "ENGINE_RESPONSE_DATA_ERROR" in str(e):
                logger.info(f"[itinerary_geo]地理编码「{cleaned}」无有效结果: {e}")
            else:
                errors += 1
                logger.warning(f"[itinerary_geo]地理编码「{cleaned}」异常: {e}")

    if found:
        _cache_put(cache_key, "ok", found["lng"], found["lat"], found["place"], found["address"])
        return {"resolved": True, "query": cleaned, "reason": "", **found}

    # 任一接口是暂时性异常且最终没找到: 不能断定"查无此地", 不写 miss 缓存
    if errors:
        return {"resolved": False, "reason": "unavailable", "query": cleaned}

    _cache_put(cache_key, "miss")
    return {"resolved": False, "reason": "not_found", "query": cleaned}


# ============ 地图数据 ============

def build_itinerary_map(itinerary: dict) -> dict:
    """
    生成前端地图组件所需数据: 每天的点位(含坐标)与按顺序连成的路径

    同一地点在本次请求内只解析一次; 结果缓存在 place_geo_cache 里跨请求复用
    """
    days_in = itinerary.get("days") or []
    memo: dict[str, dict] = {}
    out_days = []
    resolved_total = 0
    total = 0
    lngs, lats = [], []

    for di, day in enumerate(days_in):
        items = day.get("items") or []
        points = []
        for ii, item in enumerate(items):
            title = str(item.get("title") or "").strip()
            key = normalize_place_name(title)
            if key not in memo:
                memo[key] = resolve_place(title) if key else {
                    "resolved": False, "reason": "not_place", "query": ""
                }
            res = memo[key]
            pt = {
                "idx": ii,
                "time": str(item.get("time") or ""),
                "title": title,
                "kind": str(item.get("kind") or ""),
                "resolved": bool(res.get("resolved")),
                "lng": res.get("lng"),
                "lat": res.get("lat"),
                "place": res.get("place") or "",
                "address": res.get("address") or "",
                "reason": res.get("reason") or "",
            }
            points.append(pt)
            total += 1
            if pt["resolved"]:
                resolved_total += 1
                lngs.append(pt["lng"])
                lats.append(pt["lat"])

        path = [[p["lng"], p["lat"]] for p in points if p["resolved"]]
        out_days.append({
            "day": day.get("day", di + 1),
            "date": day.get("date") or "",
            "theme": day.get("theme") or "",
            "points": points,
            "path": path,
        })

    if lngs:
        center = {"lng": round(sum(lngs) / len(lngs), 6),
                  "lat": round(sum(lats) / len(lats), 6)}
    else:
        center = {"lng": LIUZHOU_CENTER[0], "lat": LIUZHOU_CENTER[1]}

    configured = amap_configured()
    return {
        "available": configured,
        "city": CITY,
        "coordSystem": "GCJ-02",
        "center": center,
        "days": out_days,
        "resolved": resolved_total,
        "total": total,
        "resolvedRatio": round(resolved_total / total, 4) if total else 0.0,
    }


# ============ 静态路线图(后端生成 PNG, 无 JS 密钥时降级) ============

def _fit_center_zoom(lngs: list[float], lats: list[float], width: int, height: int):
    """按点集包围盒估算静态地图所需的中心点与缩放级别"""
    min_lng, max_lng = min(lngs), max(lngs)
    min_lat, max_lat = min(lats), max(lats)
    center_lng = (min_lng + max_lng) / 2
    center_lat = (min_lat + max_lat) / 2
    # 留出边距, 避免边缘标注被裁掉
    span_lng = max(max_lng - min_lng, 0.005) * 1.35
    span_lat = max(max_lat - min_lat, 0.005) * 1.6
    cos_lat = math.cos(math.radians(center_lat))
    z_lng = math.log2(360 * width / (256 * span_lng))
    z_lat = math.log2(360 * cos_lat * height / (256 * span_lat))
    zoom = int(min(z_lng, z_lat))
    zoom = max(3, min(zoom, 15))
    return round(center_lng, 6), round(center_lat, 6), zoom


def _collect_route_layers(days: list[tuple[int, dict]]) -> tuple[list[str], list[str], list[float], list[float]]:
    """
    把行程天数据拼成静态地图的 markers / paths 参数, 返回 (markers, paths, lngs, lats)
    入参为 (该天在完整行程中的序号, 天数据), 颜色按完整行程中的天序号取, 与前端一致;
    每天从 1 开始编号, 不可定位的条目跳过
    """
    markers, paths = [], []
    all_lngs, all_lats = [], []
    for di, day in days:
        color = DAY_COLORS[di % len(DAY_COLORS)]
        coords = []
        label_idx = 0
        for p in day.get("points") or []:
            if not p.get("resolved") or p.get("lng") is None or p.get("lat") is None:
                continue
            lng, lat = float(p["lng"]), float(p["lat"])
            coords.append((lng, lat))
            all_lngs.append(lng)
            all_lats.append(lat)
            if label_idx < len(_LABELS):
                label = _LABELS[label_idx]
                markers.append(f"large,{color},{label}:{lng:.6f},{lat:.6f}")
            label_idx += 1
        # 同一天按时间顺序连成折线(至少两个点才画)
        if len(coords) >= 2:
            line = ";".join(f"{lng:.6f},{lat:.6f}" for lng, lat in coords[:100])
            # pathsStyle 必须是 5 段: 线宽,颜色,透明度,填充色(空=不封闭),填充透明度
            paths.append(f"5,{color},0.9,,0:{line}")
    return markers, paths, all_lngs, all_lats


@lru_cache(maxsize=64)
def _fetch_static_png(markers: str, paths: str, center_lng: float, center_lat: float,
                      zoom: int, width: int, height: int) -> bytes:
    params = {
        "location": f"{center_lng:.6f},{center_lat:.6f}",
        "zoom": str(zoom),
        "size": f"{width}*{height}",
        "scale": "2",
        "markers": markers,
    }
    if paths:
        params["paths"] = paths
    return amap_request_bytes("/v3/staticmap", params, timeout=15)


def static_map_png(itinerary: dict, day: int | None = None,
                   width: int = 640, height: int = 360) -> bytes | None:
    """
    生成行程(某一天或全部天数)的静态路线图 PNG; 无可用点位/未配置 key 时返回 None
    :param day: 指定第几天(1 起); None 表示全部天
    """
    if not amap_configured():
        return None
    # 复用统一的地点解析(含缓存); 颜色按完整行程的天序号取, 再截取指定天
    all_days = build_itinerary_map(itinerary)["days"]
    picked = list(enumerate(all_days))
    if day is not None:
        picked = [(i, d) for i, d in picked if int(d.get("day", 0)) == int(day)]
        if not picked:
            return None

    markers, paths, lngs, lats = _collect_route_layers(picked)
    if not markers or not lngs:
        return None

    center_lng, center_lat, zoom = _fit_center_zoom(lngs, lats, width, height)
    try:
        return _fetch_static_png("|".join(markers), "|".join(paths),
                                 center_lng, center_lat, zoom, width, height)
    except Exception as e:
        logger.warning(f"[itinerary_geo]生成静态路线图失败: {e}")
        return None


# ============ 交互底图(前端自行叠加标注, 支持拖动/缩放后按新视野取图) ============

BASE_MAP_MAX_SIZE = 1024      # 高德静态图单边上限(实测超过会被官方截断)
BASE_MAP_MIN_ZOOM = 3
BASE_MAP_MAX_ZOOM = 18


@lru_cache(maxsize=96)
def _fetch_static_base(center_lng: float, center_lat: float, zoom: int,
                       width: int, height: int) -> bytes:
    """
    纯底图 PNG(不含标注/路线), scale=2 返回 2 倍清晰度, 逻辑尺寸仍为 width*height
    高德静态图 zoom 每级像素翻倍(世界像素 = 512 * 2^zoom), 前端叠加标注按同一投影换算
    """
    params = {
        "location": f"{center_lng:.6f},{center_lat:.6f}",
        "zoom": str(int(zoom)),
        "size": f"{int(width)}*{int(height)}",
        "scale": "2",
    }
    return amap_request_bytes("/v3/staticmap", params, timeout=15)


def static_base_png(lng: float, lat: float, zoom: int, width: int, height: int) -> bytes:
    """
    指定中心/缩放/画布逻辑尺寸的底图; 供前端无 JS API 密钥时自行叠加点位与路线。
    同一视野会命中缓存, 拖动后再次回到同一位置不重复消耗高德额度
    :raises RuntimeError: 未配置高德 key 或接口异常
    """
    if not amap_configured():
        raise RuntimeError("未配置高德 API Key")
    return _fetch_static_base(round(float(lng), 6), round(float(lat), 6),
                              int(zoom), int(width), int(height))
