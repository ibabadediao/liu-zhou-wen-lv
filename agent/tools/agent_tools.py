import hashlib
import os
from datetime import datetime
from typing import Literal

import requests
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from rag.rag_service import RagSummarizeService
from utils.config_handler import agent_config
from utils.file_reader import list_project_documents, read_project_document
from utils.logger_handler import logger

rag = RagSummarizeService()

@tool(description="从向量数据库中检索柳州文旅参考资料(景点/美食/路线/交通/文化)。"
                 "query 必须写成脱离上下文也能看懂的完整检索词, 例如「程阳八寨 门票 交通」, "
                 "不要用「那门票呢」「这个怎么去」这类依赖上下文的简写")
def rag_summarize(query: str) -> str:
    return rag.rag_summarize(query)


def _amap_request(path: str, params: dict) -> dict:
    """
    调用高德 Web 服务接口(已开启数字签名校验):
    参数按 key 名升序拼接, 末尾拼上私钥后取 md5 作为 sig
    """
    api_key = os.getenv("AMAP_API_KEY") or agent_config.get("amap_api_key", "")
    private_key = os.getenv("AMAP_PRIVATE_KEY") or agent_config.get("amap_private_key", "")
    if not api_key:
        raise RuntimeError("未配置高德 API Key")

    query = dict(params)
    query["key"] = api_key
    raw = "&".join(f"{k}={v}" for k, v in sorted(query.items())) + private_key
    query["sig"] = hashlib.md5(raw.encode("utf-8")).hexdigest()

    resp = requests.get(f"https://restapi.amap.com{path}", params=query, timeout=10).json()
    if resp.get("status") != "1":
        raise RuntimeError(f"高德接口返回异常: {resp.get('info')}")
    return resp


def _aqi_text(city: str) -> str:
    """高德天气不含空气质量: 按经纬度补查实时AQI, 失败时留空不影响主流程"""
    try:
        geo = _amap_request("/v3/geocode/geo", {"address": city})
        lon, lat = geo["geocodes"][0]["location"].split(",")
        data = requests.get(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={"latitude": lat, "longitude": lon, "current": "us_aqi"},
            timeout=8,
        ).json()
        aqi = data["current"].get("us_aqi")
        return f",AQI{aqi}" if aqi is not None else ""
    except Exception:
        return ""


@tool(description="获取城市的天气,以字符串格式返回,包含当前实况与今天/明天的天气预报")
def get_weather(city: str) -> str:
    try:
        # 1. 实况天气(高德为国内直连接口, 比海外天气API稳定)
        live = (_amap_request(
            "/v3/weather/weatherInfo", {"city": city, "extensions": "base"}
        ).get("lives") or [{}])[0]
        if not live:
            return f"未查询到城市[{city}]的天气信息"

        # 2. 今明两天预报, 供行程规划参考(白天/夜间天气与气温)
        casts = (_amap_request(
            "/v3/weather/weatherInfo", {"city": city, "extensions": "all"}
        ).get("forecasts") or [{}])[0].get("casts") or []

        text = (
            f"{live.get('city', city)}当前{live.get('weather', '未知')},"
            f"气温{live.get('temperature', '未知')}摄氏度,"
            f"{live.get('winddirection', '')}风{live.get('windpower', '')}级,"
            f"湿度{live.get('humidity', '未知')}%{_aqi_text(city)}"
        )
        for cast in casts[:2]:
            text += (
                f";{cast['date']}白天{cast['dayweather']}/夜间{cast['nightweather']},"
                f"{cast['nighttemp']}~{cast['daytemp']}摄氏度,"
                f"{cast['daywind']}风{cast['daypower']}级"
            )
        return text
    except Exception as e:
        logger.warning(f"[get_weather]获取城市{city}天气失败: {e}")
        return f"获取{city}天气失败,请稍后重试"


@tool(description="获取今天的日期和星期,以字符串格式返回,如'2026-10-26 星期一'")
def get_current_date() -> str:
    """行程规划用: 把'明天/这周末'等相对时间换算成具体日期"""
    now = datetime.now()
    weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    return f"{now.strftime('%Y-%m-%d')} {weekdays[now.weekday()]}"


@tool(description="获取用户所在城市名称,以纯字符串格式返回")
def get_user_location() -> str:
    try:
        # 高德IP定位,返回用户真实所在省市(国内直连)
        # key开启了数字签名校验:参数按key名排序拼接,末尾拼上私钥后取md5作为sig
        # 密钥优先从环境变量读取(AMAP_API_KEY/AMAP_PRIVATE_KEY), 未设置时回退config/agent.yml
        api_key = os.getenv("AMAP_API_KEY") or agent_config.get("amap_api_key", "")
        private_key = os.getenv("AMAP_PRIVATE_KEY") or agent_config.get("amap_private_key", "")
        params = {"key": api_key}
        raw = "&".join(f"{k}={v}" for k, v in sorted(params.items())) + private_key
        params["sig"] = hashlib.md5(raw.encode("utf-8")).hexdigest()
        resp = requests.get(
            "https://restapi.amap.com/v3/ip",
            params=params,
            timeout=10,
        ).json()
        city = resp.get("city") or resp.get("province") or ""
        # 直辖市city字段为空数组时兜底用省份;非国内IP返回"局域网"视为失败
        if not city or city == "局域网":
            logger.warning(f"[get_user_location]IP定位失败: {resp}")
            return "IP定位失败"
        # 去掉"市"后缀(高德返回"广州市",天气接口用短名"广州"更易解析)
        return city.removesuffix("市")
    except Exception as e:
        logger.warning(f"[get_user_location]IP定位异常: {e}")
        return "IP定位失败"


@tool(description="列出项目内置的柳州文旅资料文件(景点/美食/行程/文化等), 返回文件名列表供后续读取")
def list_documents() -> str:
    docs = list_project_documents()
    if not docs:
        return "项目资料目录为空"
    lines = [f"{d['name']}  ({d['size']} 字节)" for d in docs]
    return "项目内置资料文件:\n" + "\n".join(lines)


@tool(description="读取项目内置资料文件的完整内容, filename 必须是 list_documents 返回的文件名之一")
def view_document(filename: str) -> str:
    content = read_project_document(filename)
    return content


def _poi_type(raw: str) -> str:
    """高德 type 形如 '餐饮服务;中餐厅;中餐厅', 取最后一段作为可读类型"""
    parts = [p for p in (raw or "").split(";") if p.strip()]
    return parts[-1] if parts else ""


def _fmt_poi(poi: dict, idx: int) -> str:
    """把单个高德 POI 格式化成一行紧凑文本, 跳过空字段避免噪音"""
    biz = poi.get("biz_ext") or {}
    segments = [f"{idx}. {poi.get('name', '未知地点')}"]

    ptype = _poi_type(poi.get("type", ""))
    if ptype:
        segments.append(f"类型:{ptype}")

    rating = str(biz.get("rating") or "").strip()
    if rating:
        segments.append(f"评分:{rating}")

    cost = str(biz.get("cost") or "").strip()
    if cost and cost not in ("0", "0.00"):
        segments.append(f"人均¥{cost}")

    address = poi.get("address")
    if isinstance(address, str) and address.strip():
        segments.append(f"地址:{address.strip()}")

    tel = poi.get("tel")
    if isinstance(tel, str) and tel.strip():
        segments.append(f"电话:{tel.strip()}")

    # 营业时间并非所有 POI 都有, 高德字段名为 opentime2 / open_time
    opentime = biz.get("opentime2") or biz.get("open_time")
    if isinstance(opentime, str) and opentime.strip():
        segments.append(f"营业:{opentime.strip()}")

    return " | ".join(segments)


@tool(description="搜索柳州(或其他城市)的真实地点, 返回名称、类型、评分、人均消费、地址、营业时间、电话。"
                 "适合回答'推荐某类餐厅/酒店''某景点在哪''有什么好去处'等需要真实商户与地点信息的问题")
def search_places(keyword: str, city: str = "柳州") -> str:
    """
    按关键词检索高德 POI(地点), 用于获取真实的景点/餐厅/酒店/购物等地点信息
    :param keyword: 检索关键词, 如 "螺蛳粉"、"窑埠古镇"、"五星级酒店"
    :param city: 限定城市, 默认柳州
    :return: 格式化后的地点列表文本
    """
    try:
        resp = _amap_request("/v3/place/text", {
            "keywords": keyword,
            "city": city,
            "citylimit": "true",     # 只返回该城市内的地点, 避免搜到外地的同名商户
            "offset": "8",           # 每页 8 条, 够用且不撑爆上下文
            "page": "1",
            "extensions": "all",     # 取详细信息(含评分、人均、电话、营业时间)
        })
        pois = resp.get("pois") or []
        if not pois:
            return f"未在{city}找到与「{keyword}」相关的地点"

        total = resp.get("count", len(pois))
        lines = [f"在{city}搜索「{keyword}」共 {total} 个结果, 以下为相关度最高的 {len(pois)} 个:"]
        for i, poi in enumerate(pois, 1):
            lines.append(_fmt_poi(poi, i))
        return "\n".join(lines)
    except Exception as e:
        logger.warning(f"[search_places]搜索{keyword}失败: {e}")
        return f"搜索「{keyword}」失败, 请稍后重试"


# 联网搜索密钥: 优先环境变量, 未配置时工具直接返回提示而非报错
BOCHA_SEARCH_URL = "https://api.bochaai.com/v1/web-search"


@tool(description="联网搜索实时公开信息(旅游攻略、节庆活动、门票政策、交通公告、新闻资讯等), "
                 "返回标题、摘要与来源链接。适合知识库没有的最新或时效性信息; 查具体商户/地点请改用 search_places")
def web_search(query: str) -> str:
    """
    调用博查(Bocha)搜索 API 获取网页结果
    :param query: 搜索词
    :return: 格式化后的搜索结果文本(标题 + 摘要 + 链接)
    """
    api_key = os.getenv("BOCHA_API_KEY", "").strip()
    if not api_key:
        return "未配置联网搜索密钥(BOCHA_API_KEY), 暂时无法联网搜索, 请基于已有资料回答或告知用户稍后再试"

    try:
        resp = requests.post(
            BOCHA_SEARCH_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"query": query, "summary": True, "count": 5, "freshness": "noLimit"},
            timeout=15,
        )
        data = resp.json()
        if data.get("code") != 200:
            msg = data.get("msg") or data.get("message") or "未知错误"
            logger.warning(f"[web_search]接口返回异常: {msg}")
            return f"联网搜索失败: {msg}"

        pages = (((data.get("data") or {}).get("webPages") or {}).get("value")) or []
        if not pages:
            return f"未搜索到与「{query}」相关的网页结果"

        lines = [f"联网搜索「{query}」结果:"]
        for i, page in enumerate(pages[:5], 1):
            title = (page.get("name") or "无标题").strip()
            snippet = (page.get("summary") or page.get("snippet") or "").strip()
            url = (page.get("url") or "").strip()
            # 摘要过长时截断, 控制上下文占用
            if len(snippet) > 300:
                snippet = snippet[:300] + "..."
            lines.append(f"{i}. {title}\n   {snippet}\n   来源: {url}")
        return "\n".join(lines)
    except Exception as e:
        logger.warning(f"[web_search]搜索{query}失败: {e}")
        return "联网搜索失败, 请稍后重试"


# ============ 行程结构化输出 ============
# 工具返回值以此标记开头, 上层(execute_stream)据此识别并把行程数据作为独立事件下发,
# 而不是当成"工具返回"塞进思考过程
ITINERARY_MARK = "__ITINERARY__"


class ItineraryItem(BaseModel):
    """行程中的一个时段安排"""
    time: str = Field(description='开始时间, 如 "08:30" 或 "上午"')
    title: str = Field(description="地点或事项名称, 如 '龙潭公园'")
    kind: Literal["景点", "美食", "交通", "住宿", "体验", "其他"] = Field(
        default="景点", description="安排类型")
    duration: str = Field(default="", description="预计停留时长, 如 '2小时'")
    transport: str = Field(default="", description="到下一站的交通方式与耗时, 如 '打车 15 分钟'")
    note: str = Field(default="", description="门票、预约、注意事项等, 尽量简短")
    cost: str = Field(default="", description="本项花费, 如 '人均 20 元'")


class ItineraryDay(BaseModel):
    """一天行程"""
    day: int = Field(description="第几天, 从 1 开始")
    date: str = Field(default="", description="具体日期, 如 '2026-12-12'; 用户未指定时留空")
    theme: str = Field(default="", description="当天主题, 如 '市区经典线'")
    items: list[ItineraryItem] = Field(description="按时间顺序排列的当天安排")


class ItineraryDraft(BaseModel):
    """一份完整行程"""
    title: str = Field(description="行程标题, 如 '柳州两日游'")
    days: list[ItineraryDay] = Field(description="按天数顺序排列")
    tips: str = Field(default="", description="实用贴士: 住宿区域、总花费预估、天气提醒、备选方案")


@tool(args_schema=ItineraryDraft,
      description="把已经规划好的行程输出为结构化行程卡片, 供用户在界面上查看、导出 PDF 和分享。"
                  "只要形成了完整行程方案(一日或多日), 必须在回答末尾调用本工具一次, 把每天的时段安排按结构填好; "
                  "纯咨询、闲聊或尚未形成完整行程时不要调用")
def emit_itinerary(title: str, days: list, tips: str = "") -> str:
    """
    把行程整理成结构化数据返回给上层渲染成卡片
    :return: 以 ITINERARY_MARK 开头 + JSON, 由 execute_stream 解析后作为独立事件下发
    """
    import json as _json

    # args_schema 校验后的元素可能是 BaseModel 也可能是 dict, 统一转成纯字典
    normalized = []
    for day in days or []:
        d = day.model_dump() if hasattr(day, "model_dump") else dict(day)
        d["items"] = [
            it.model_dump() if hasattr(it, "model_dump") else dict(it)
            for it in (d.get("items") or [])
        ]
        normalized.append(d)

    payload = {"title": title, "days": normalized, "tips": tips or ""}
    logger.info(f"[emit_itinerary]生成行程卡片: {title}, {len(normalized)} 天")
    # 返回给模型的只是回执, 真正的数据在上层被截取
    return f"{ITINERARY_MARK}{_json.dumps(payload, ensure_ascii=False)}"


if __name__ == "__main__":
    print(get_current_date.invoke({}))
    print(get_weather.invoke({"city": "柳州"}))
    print(get_user_location.invoke({}))
    print(search_places.invoke({"keyword": "螺蛳粉", "city": "柳州"}))
    print(web_search.invoke({"query": "柳州 2026 水上狂欢节 时间"}))
