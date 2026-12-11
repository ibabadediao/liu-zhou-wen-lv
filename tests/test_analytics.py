"""
问询分析(热力图 + 资料缺口)的测试

覆盖三层:
1. utils.analytics 的归一化 / 聚类 / 关键词(纯函数)
2. utils.chat_history.log_query 的幂等与容错
3. get_query_analytics 的统计口径(缺口只认 no_hit, 回填数据不污染缺口)

运行: pytest tests/test_analytics.py -v
"""
import pytest

from utils import chat_history
from utils.analytics import bigrams, cluster_questions, jaccard, match_topics, normalize


# ---------------- 纯函数 ----------------

def test_normalize_strips_punct_and_width():
    """全角/半角、大小写、标点都不该影响聚类"""
    assert normalize("柳州文庙，门票多少钱？") == "柳州文庙门票多少钱"
    assert normalize("ＡＢＣ　１２３") == "abc123"
    assert normalize(None) == ""


def test_bigrams_for_short_text():
    """两个字的问题不能切出空集合, 否则相似度恒为 0、永远聚不到一起"""
    assert bigrams("文庙") == {"文庙"}
    assert bigrams("a") == {"a"}
    assert bigrams("柳州文庙") == {"柳州", "州文", "文庙"}
    assert bigrams("") == set()


def test_jaccard_bounds():
    assert jaccard({"a", "b"}, {"a", "b"}) == 1.0
    assert jaccard({"a"}, {"b"}) == 0.0
    assert jaccard(set(), {"a"}) == 0.0


def test_cluster_merges_similar_questions():
    """同一件事的近义问法要并成一组, 组内取出现最多的问法作代表"""
    rows = [
        {"query": "文庙门票多少钱", "gap_level": 2, "created_at": "2026-12-10 10:00:00", "intent": "tour_qa"},
        {"query": "柳州文庙门票多少钱？", "gap_level": 2, "created_at": "2026-12-10 11:00:00", "intent": "tour_qa"},
        {"query": "文庙门票", "gap_level": 0, "created_at": "2026-12-10 12:00:00", "intent": "tour_qa"},
        {"query": "程阳八寨怎么去", "gap_level": 0, "created_at": "2026-12-10 13:00:00", "intent": "tour_qa"},
    ]
    groups = cluster_questions(rows)

    assert len(groups) == 2
    top = groups[0]
    assert top["count"] == 3
    assert top["gap_count"] == 2        # 两条确定缺口 + 一条正常
    assert top["strict_count"] == 2
    assert top["last_seen"] == "2026-12-10 12:00:00"
    assert groups[1]["question"] == "程阳八寨怎么去"


def test_different_phrasings_may_stay_apart():
    """
    刻意保留的边界: 阈值偏保守, 用词差别大的近义问法不会被合并。
    宁可多出一行让人一眼看懂, 也不要把两个不同景点错并成一条,
    否则"该补什么资料"的线索会互相污染。
    """
    rows = [
        {"query": "文庙门票多少钱", "gap_level": 0, "created_at": "", "intent": "tour_qa"},
        {"query": "文庙要门票吗", "gap_level": 0, "created_at": "", "intent": "tour_qa"},
    ]
    assert len(cluster_questions(rows)) == 2


def test_cluster_keeps_unrelated_apart():
    """阈值要能区分"同一景点的不同问法"和"不同景点", 不要把什么都并起来"""
    rows = [
        {"query": "螺蛳粉哪家好吃", "gap_level": 0, "created_at": "", "intent": "food_qa"},
        {"query": "柳江夜游船票价格", "gap_level": 0, "created_at": "", "intent": "tour_qa"},
        {"query": "窑埠古镇几点亮灯", "gap_level": 0, "created_at": "", "intent": "tour_qa"},
    ]
    assert len(cluster_questions(rows)) == 3


def test_cluster_skips_empty_and_orders_by_count():
    rows = [
        {"query": "   ", "gap_level": 0, "created_at": ""},
        {"query": "青云市场早市几点", "gap_level": 0, "created_at": ""},
        {"query": "青云市场早市几点", "gap_level": 0, "created_at": ""},
        {"query": "水上公交几块钱", "gap_level": 0, "created_at": ""},
    ]
    groups = cluster_questions(rows)
    assert groups[0]["question"] == "青云市场早市几点"
    assert groups[0]["count"] == 2
    assert all(g["question"].strip() for g in groups)


def test_match_topics_uses_domain_lexicon():
    """话题必须来自领域词表, 命中即真实主题; 不能切出跨词边界的碎片"""
    topics = match_topics(["柳州国际会展中心停车收费标准怎么定"])
    assert "停车" in topics
    # 反例: 字符 n-gram 会切出"际会""么定"这类碎片, 这里必须一个都不出现
    assert all(t not in {"际会", "么定", "标准"} for t in topics)


def test_match_topics_prefers_long_term():
    """长词优先: 命中"程阳八寨"后不再重复算作"八寨"这类子串"""
    topics = match_topics(["程阳八寨门票多少钱"])
    assert "程阳八寨" in topics
    assert "门票" in topics


def test_match_topics_returns_empty_when_nothing_matches():
    """匹配不到就返回空, 由前端显示占位符, 不要编一个看起来像答案的线索"""
    assert match_topics(["今天心情不太好"]) == []


# ---------------- 落库与统计口径 ----------------

@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_history, "DB_PATH", str(tmp_path / "analytics.db"))
    chat_history._init_db()
    return chat_history


def test_log_query_is_idempotent(temp_db):
    """同一条用户消息重复写只算一次, 否则重试会把热门问题刷上去"""
    temp_db.log_query(1, 1, 1, "文庙门票多少钱", intent="tour_qa", gap_level=2)
    temp_db.log_query(1, 1, 1, "文庙门票多少钱", intent="tour_qa", gap_level=2)

    data = temp_db.get_query_analytics(days=7)
    assert data["total"] == 1


def test_log_query_ignores_blank(temp_db):
    temp_db.log_query(2, 1, 1, "   ")
    assert temp_db.get_query_analytics(days=7)["total"] == 0


def test_analytics_separates_gaps_from_total(temp_db):
    """缺口 = 确定 + 疑似; 正常回答的提问不能进缺口清单"""
    temp_db.log_query(11, 1, 1, "螺蛳粉哪家好吃", intent="food_qa", gap_level=0, latency_ms=8000)
    temp_db.log_query(12, 1, 1, "程阳八寨门票多少钱", intent="tour_qa", gap_level=2, latency_ms=12000)
    temp_db.log_query(13, 1, 1, "程阳八寨门票", intent="tour_qa", gap_level=2, latency_ms=10000)
    # 检索有返回但回答自认"资料未包含", 只算疑似
    temp_db.log_query(14, 1, 1, "会展中心停车收费", intent="tour_qa", gap_level=1, latency_ms=9000)

    data = temp_db.get_query_analytics(days=7)

    assert data["total"] == 4
    assert data["gap_total"] == 3
    assert data["gap_strict"] == 2
    assert data["gap_suspect"] == 1
    assert data["gap_rate"] == pytest.approx(0.75, abs=1e-3)
    assert data["avg_latency_ms"] == 9750

    gap_questions = [g["question"] for g in data["gaps"]]
    assert all("螺蛳粉" not in q for q in gap_questions)
    assert len(data["gaps"]) == 2
    assert data["gaps"][0]["count"] == 2

    intents = {i["intent"]: i for i in data["intents"]}
    assert intents["tour_qa"]["count"] == 3
    assert intents["tour_qa"]["gap_count"] == 3
    assert intents["food_qa"]["gap_count"] == 0


def test_backfill_adds_historical_questions_once(temp_db):
    """埋点上线前的提问要能补进看板, 且重复初始化不会翻倍"""
    session_id = temp_db.create_session(1)
    temp_db.add_message(session_id, "user", "柳州有哪些必去的景点")

    temp_db._init_db()
    temp_db._init_db()

    data = temp_db.get_query_analytics(days=7)
    assert data["total"] == 1
    assert data["gap_total"] == 0        # 回填数据没有检索结果, 不能被当成缺口
    assert data["gaps"] == []
    assert data["intents"][0]["intent"] == "未采集"


def test_daily_series_has_one_row_per_day(temp_db):
    temp_db.log_query(21, 1, 1, "文庙在哪", intent="tour_qa", gap_level=2)
    daily = temp_db.get_query_analytics(days=7)["daily"]
    assert len(daily) == 7
    assert daily[-1]["total"] == 1
    assert daily[-1]["gap"] == 1
