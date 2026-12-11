"""
问询分析的纯函数: 文本归一化、问题聚类、话题识别

为什么不是把同类问题交给模型聚类:
1. 运营看板要能随时刷新, 每次聚类都调模型既慢又花钱;
2. 聚类结果需要稳定可解释——同一批数据每次算出来应该一样, 便于对比趋势;
3. 中文短问句用 bigram 相似度已经够用(实测"文庙门票多少钱"与"文庙门票"能并到一起)。

话题识别没有走 n-gram: 字符 n-gram 会切出"么定""际会"这种跨词边界的碎片,
放在看板上只会误导人。这里用柳州领域词表做子串匹配, 命中即真实存在的主题,
未命中的宁可留空, 也不给一个看起来像答案的假线索。

单独成模块, 便于脱离数据库做单元测试。
"""
import re
import unicodedata
from collections import Counter

# 与"问什么"无关、对"该补什么资料"没指导意义的片段
STOPWORDS = {
    "柳州", "请问", "有什", "什么", "哪些", "怎么", "如何", "多少", "可以", "推荐",
    "一下", "告诉", "我想", "知道", "有没有", "哪个", "为什", "么样", "这个", "那个",
}

# 柳州文旅领域词表: 既是"话题标签", 也是"该补什么资料"的检索词。
# 按长度降序匹配, 保证"程阳八寨"优先于"八寨"这类子串重叠。
LEXICON = (
    # 景点/地标
    "程阳八寨", "程阳风雨桥", "龙潭公园", "大龙潭", "马鞍山公园", "马鞍山", "窑埠古镇",
    "柳州文庙", "文庙", "柳侯公园", "柳侯祠", "东门城楼", "蟠龙山", "蟠龙双塔",
    "白莲洞", "都乐岩", "雀儿山", "园博园", "卡乐星球", "奇石馆", "工业博物馆",
    "柳州博物馆", "水上运动中心", "百里柳江", "柳江", "音乐喷泉", "凤凰河", "君武森林公园",
    "三江", "融水", "侗寨", "苗寨", "风雨桥", "鼓楼", "侗族", "苗族",
    # 美食
    "螺蛳粉", "云片糕", "牛杂", "螺蛳鸭脚煲", "酸笋", "油茶", "糯米", "五色糯米饭",
    "青云市场", "五星步行街", "夜市", "小吃", "早市", "糖水", "烧烤",
    # 交通/住宿/服务
    "水上公交", "游船", "夜游", "高铁", "动车", "火车站", "机场", "公交", "打车",
    "停车", "自驾", "包车", "租车", "住宿", "酒店", "民宿", "青旅",
    # 出行决策
    "门票", "预约", "开放时间", "营业时间", "优惠政策", "学生票", "老人", "儿童",
    "联票", "免票", "天气", "雨天", "排队", "旺季", "节庆",
)

# 点踩原因: 固定选项而不是自由文本。
# 只有固定码才能统计成分布(看"到底是答错了还是资料没有"), 自由文本只作为补充说明。
# 顺序即前端展示顺序: 先内容错误类, 再体验类。
FEEDBACK_REASONS = {
    "wrong": "信息有误",
    "missing": "资料里没有答案",
    "outdated": "信息过时",
    "off_topic": "没回答我的问题",
    "unclear": "表达混乱/太啰嗦",
}

# 每条反馈最多选几个原因, 防止前端被绕过后一次塞进大量垃圾码
MAX_FEEDBACK_REASONS = 4

_KEEP = re.compile(r"[^\w\u4e00-\u9fff]+")


def normalize(text: str) -> str:
    """
    归一化: 全角转半角、转小写、去掉标点与空白。
    只用于比较与去重, 展示时仍用原文。
    """
    s = unicodedata.normalize("NFKC", text or "").lower()
    return _KEEP.sub("", s)


def bigrams(text: str) -> set[str]:
    """中文短句按 2-gram 切分; 极短文本退化为整串, 避免空集合导致相似度恒为 0"""
    s = normalize(text)
    if not s:
        return set()
    if len(s) <= 2:
        return {s}
    return {s[i:i + 2] for i in range(len(s) - 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def match_topics(texts: list[str], limit: int = 3) -> list[str]:
    """
    从一组提问里识别涉及的领域话题(景点/美食/交通/出行决策)。

    用词表子串匹配而不是 n-gram 统计: 命中的一定是真实存在的主题词,
    不会出现"际会""么定"这类跨词碎片; 没命中就返回空列表, 由前端显示占位符。
    同一组问题里, 出现次数多的话题排前面。
    """
    if not texts:
        return []
    joined = " ".join(normalize(t) for t in texts)
    counter = Counter()
    used_spans: list[tuple[int, int]] = []

    # 长词优先, 已被长词覆盖的位置不再重复匹配("程阳八寨"命中后不再算"八寨")
    for term in sorted(LEXICON, key=len, reverse=True):
        key = normalize(term)
        if not key:
            continue
        start = 0
        while True:
            idx = joined.find(key, start)
            if idx < 0:
                break
            span = (idx, idx + len(key))
            if not any(span[0] < e and s < span[1] for s, e in used_spans):
                used_spans.append(span)
                counter[term] += 1
            start = idx + len(key)

    ranked = sorted(counter.items(), key=lambda x: (-x[1], -len(x[0])))
    return [term for term, _ in ranked[:limit]]


def normalize_reasons(codes, rating: int) -> list[str]:
    """
    校验前端提交的反馈原因码。

    - 只认词表里的码, 未知码直接丢弃(不报错: 前端版本更新不该让旧反馈提交失败);
    - 去重并截断到上限;
    - 点赞不带原因, 直接返回空列表——好评归因没有运营价值, 不必让用户多点几下。
    """
    if rating > 0 or not codes:
        return []
    result: list[str] = []
    for code in codes:
        if isinstance(code, str) and code in FEEDBACK_REASONS and code not in result:
            result.append(code)
    return result[:MAX_FEEDBACK_REASONS]


def reason_labels(codes: list[str]) -> list[str]:
    """原因码转中文标签, 供看板与导出使用"""
    return [FEEDBACK_REASONS[c] for c in codes if c in FEEDBACK_REASONS]


def cluster_questions(rows: list[dict], threshold: float = 0.5,
                      limit: int = 20) -> list[dict]:
    """
    把相似提问并成一组, 用于"高频问题"与"资料缺口"两块看板。

    :param rows: [{"query": str, "gap_level": int, "created_at": str, "intent": str|None}]
                 gap_level: 0 正常 / 1 疑似缺口 / 2 确定缺口
                 调用方按时间倒序传入即可, 内部按出现次数排序输出
    :param threshold: bigram Jaccard 相似度阈值, 0.5 表示"一半关键词重叠"
    :return: [{"question", "count", "gap_count", "strict_count", "examples",
               "last_seen", "topics", "intents"}], 按 count 降序

    用贪心法而不是 k-means: 无需预设簇数、增量可解释, 也避免每次重算时簇心漂移。
    """
    groups: list[dict] = []

    for row in rows:
        text = (row.get("query") or "").strip()
        if not text:
            continue
        level = int(row.get("gap_level") or 0)
        tokens = bigrams(text)
        best = None
        best_sim = 0.0
        for g in groups:
            sim = jaccard(tokens, g["_tokens"])
            if sim >= threshold and sim > best_sim:
                best, best_sim = g, sim

        if best is None:
            groups.append({
                "_tokens": tokens,
                "texts": Counter({text: 1}),
                "count": 1,
                "gap_count": 1 if level >= 1 else 0,
                "strict_count": 1 if level >= 2 else 0,
                "last_seen": row.get("created_at") or "",
                "intents": Counter({row.get("intent") or "未分类": 1}),
            })
        else:
            best["texts"][text] += 1
            best["count"] += 1
            if level >= 1:
                best["gap_count"] += 1
            if level >= 2:
                best["strict_count"] += 1
            seen = row.get("created_at") or ""
            if seen > best["last_seen"]:
                best["last_seen"] = seen
            best["intents"][row.get("intent") or "未分类"] += 1

    result = []
    for g in groups:
        # 簇内出现最多的原始问法作为代表, 比取第一个更稳定
        canonical, _ = g["texts"].most_common(1)[0]
        examples = [t for t, _ in g["texts"].most_common(3) if t != canonical][:2]
        result.append({
            "question": canonical,
            "count": g["count"],
            "gap_count": g["gap_count"],
            "strict_count": g["strict_count"],
            "examples": examples,
            "last_seen": g["last_seen"],
            "topics": match_topics(list(g["texts"].elements())),
            "intents": [
                {"intent": k, "count": v}
                for k, v in g["intents"].most_common()
            ],
        })

    result.sort(key=lambda x: (x["count"], x["gap_count"]), reverse=True)
    return result[:limit]
