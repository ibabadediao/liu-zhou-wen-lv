"""
混合检索: 向量语义召回 + BM25 关键词召回, 用 RRF(倒数排名融合)合并两路结果。

为什么需要它:
纯向量检索对「程阳八寨」「窑埠古镇」这类专有名词召回不稳(语义向量容易把近义地名混在一起),
而 BM25 恰好擅长精确词匹配。两路互补, 融合后专有名词召回明显改善。

为什么零依赖:
项目当前仅百级文本块, 内存 BM25 检索是毫秒级; 中文用「字符 bigram + 单字」分词,
对中文专有名词的匹配效果足够好, 且不需要 jieba(20MB 词典)、rank_bm25 等新依赖,
不增加镜像体积、不改 requirements、无冷启动开销。
"""

import hashlib
import math
import re
import warnings
from collections import Counter

from langchain_core.documents import Document

from utils.config_handler import chroma_config
from utils.logger_handler import logger

# 分词正则: 连续英文/数字作为一个词, 中文逐字匹配(后续再拼 bigram)
_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]")

# RRF 平滑常数, 学界通用取值 60: 削弱头部排名绝对优势, 让两路结果更均衡地互补
RRF_K = 60

# 向量相关性门禁阈值: 实测无关查询最高分 -0.09~-0.18, 但短查询(如"文庙")只有 0.15 左右,
# 因此阈值不能定高(0.3 会误杀"文庙在哪里"这类正常问题)。取 0.12 只拦"明确无关"。
RELEVANCE_THRESHOLD = 0.12

# BM25 强命中阈值: 专有名词被精确命中时(BM25 得分显著偏高)即使向量分低也放行。
# 实测相关专有名词 6.7~8.6, 无关问题 0~4.4, 取 6.5 区分。
# 注意 BM25 分值跨 query 不可比(长 query 天然更高), 故只作"放行"的补充条件, 不作判空依据。
BM25_STRONG_HIT = 6.5


def _cjk_tokens(chars: list[str]) -> list[str]:
    """中文串 -> bigram(单字串则退化为单字)。

    只用 bigram 不用单字: 单字(token)会让「时」「间」「多」「少」这类虚词参与打分,
    实测会把无关问题(如"量子计算机的退相干时间")错配到「最佳旅游时间」并打出高分。
    bigram 保留了「程阳」「阳八」「八寨」这类专有名词的精确匹配能力, 噪音小得多。
    """
    if len(chars) == 1:
        return list(chars)
    return [chars[i] + chars[i + 1] for i in range(len(chars) - 1)]


def tokenize(text: str) -> list[str]:
    """英文/数字按词切并小写化, 中文按字符 bigram + 单字切分"""
    tokens: list[str] = []
    cjk_run: list[str] = []

    for token in _TOKEN_RE.findall(text or ""):
        if len(token) == 1 and "\u4e00" <= token <= "\u9fff":
            cjk_run.append(token)
            continue
        # 遇到非中文字符, 先把累积的中文串产出
        if cjk_run:
            tokens.extend(_cjk_tokens(cjk_run))
            cjk_run = []
        tokens.append(token.lower())

    if cjk_run:
        tokens.extend(_cjk_tokens(cjk_run))
    return tokens


def _doc_key(doc: Document) -> str:
    """用内容指纹作为文档唯一标识, 供 RRF 去重(向量路与关键词路可能返回同一块)"""
    return hashlib.md5(doc.page_content.encode("utf-8")).hexdigest()


class BM25Index:
    """轻量 BM25 索引(Okapi BM25), 支持增量重建整个索引"""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs: list[Document] = []
        self._doc_tokens: list[list[str]] = []
        self._doc_len: list[int] = []
        self._avg_len = 0.0
        self._idf: dict[str, float] = {}

    def build(self, docs: list[Document]) -> None:
        """全量重建索引(文本块数量小, 直接重建比增量维护简单且不会漂移)"""
        self.docs = docs
        self._doc_tokens = [tokenize(d.page_content) for d in docs]
        self._doc_len = [len(t) for t in self._doc_tokens]

        n = len(docs)
        self._avg_len = (sum(self._doc_len) / n) if n else 0.0

        df = Counter()
        for tokens in self._doc_tokens:
            df.update(set(tokens))   # 文档频率: 每个词在多少篇文档中出现过

        # 带平滑的 IDF, 避免高频词(如「柳州」)权重为负或爆炸
        self._idf = {
            term: math.log(1 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def search(self, query: str, top_n: int) -> list[tuple[Document, float]]:
        """返回按 BM25 得分降序的 (文档, 得分) 列表, 只保留得分 > 0 的命中"""
        if not self.docs:
            return []

        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        avg_len = self._avg_len or 1.0
        scored: list[tuple[float, int]] = []

        for idx, tokens in enumerate(self._doc_tokens):
            tf = Counter(tokens)
            doc_len = self._doc_len[idx]
            score = 0.0
            for term in query_tokens:
                freq = tf.get(term)
                if not freq:
                    continue
                idf = self._idf.get(term, 0.0)
                # BM25 主体: 词频饱和(k1) + 文档长度归一(b)
                denom = freq + self.k1 * (1 - self.b + self.b * doc_len / avg_len)
                score += idf * freq * (self.k1 + 1) / denom
            if score > 0:
                scored.append((score, idx))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [(self.docs[idx], score) for score, idx in scored[:top_n]]


def rrf_fuse(rankings: list[list[Document]], top_k: int) -> list[Document]:
    """倒数排名融合: 每个文档得分 = Σ 1/(RRF_K + 排名)。
    只看排名不看原始分值, 避免向量距离与 BM25 分数量纲不可比的问题。"""
    scores: dict[str, float] = {}
    doc_map: dict[str, Document] = {}

    for ranking in rankings:
        for rank, doc in enumerate(ranking, 1):
            key = _doc_key(doc)
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank)
            doc_map.setdefault(key, doc)

    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return [doc_map[key] for key, _ in ordered[:top_k]]


class HybridRetriever:
    """向量 + BM25 混合检索器, BM25 索引随向量库版本号自动重建"""

    def __init__(self, vector_store_service):
        self._vs = vector_store_service
        self._bm25 = BM25Index()
        self._built_version = -1      # 已建索引对应的向量库版本号

    def _ensure_index(self) -> None:
        """索引缺失或知识库已变更(版本号变化)时重建"""
        if self._bm25.docs and self._built_version == self._vs.version:
            return
        docs = self._fetch_all_docs()
        self._bm25.build(docs)
        self._built_version = self._vs.version
        logger.info(f"[hybrid]BM25 索引已重建, {len(docs)} 个文本块")

    def _fetch_all_docs(self) -> list[Document]:
        """从 Chroma 全量拉取文本块与元数据(百级规模, 一次性载入内存)"""
        try:
            raw = self._vs.vector_store.get(include=["documents", "metadatas"])
        except Exception as e:
            logger.error(f"[hybrid]拉取向量库文本失败: {e}")
            return []
        documents = raw.get("documents") or []
        metadatas = raw.get("metadatas") or []
        return [
            Document(page_content=text, metadata=meta or {})
            for text, meta in zip(documents, metadatas)
            if text
        ]

    def retrieve(self, query: str, k: int | None = None,
                 use_hybrid: bool = True) -> list[Document]:
        """
        混合检索主入口。返回空列表表示「知识库没有相关内容」, 上层据此走兜底话术。

        :param query: 检索词
        :param k: 返回条数, 缺省读 chroma_config["k"](支持后台热改)
        :param use_hybrid: False 时退化为纯向量检索(便于故障降级)
        :return: top-k 文档; 无有效命中时返回 []
        """
        k = k or chroma_config["k"]

        # 向量路: 语义相似(擅长同义改写、模糊描述), 同时承担"话题相关性"判定
        try:
            # Chroma 对超出 [0,1] 的相关分会告警, 这里属于正常现象, 抑制掉避免刷屏
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                scored = self._vs.vector_store.similarity_search_with_relevance_scores(query, k=k)
        except Exception as e:
            logger.error(f"[hybrid]向量检索失败, 退化为关键词检索: {e}")
            scored = []

        # 关键词路: BM25 精确匹配(擅长专有名词、地名、店名), 既用于提升排名, 也用于门禁放行
        self._ensure_index()
        keyword_hits = self._bm25.search(query, top_n=k * 3)

        best_vector = scored[0][1] if scored else -1.0
        best_keyword = keyword_hits[0][1] if keyword_hits else 0.0

        # 门禁: 两路都很弱才判空。
        # 只看向量分会误杀短查询(向量分对短 query 天然偏低); 只看 BM25 又会放进噪音
        # (实测"股票市盈率"的 BM25 分高于"文庙"), 所以用「或」关系: 任一路强命中即放行。
        if best_vector < RELEVANCE_THRESHOLD and best_keyword < BM25_STRONG_HIT:
            logger.info(
                f"[hybrid]两路均弱(向量 {best_vector:.3f} / BM25 {best_keyword:.2f}), 判定无命中: {query}"
            )
            return []

        vector_docs = [doc for doc, _ in scored]
        if not use_hybrid:
            return vector_docs[:k]

        keyword_docs = [doc for doc, _ in keyword_hits]
        if not keyword_docs:
            return vector_docs[:k]
        if not vector_docs:
            return keyword_docs[:k]

        # RRF 融合两路排名
        return rrf_fuse([vector_docs, keyword_docs], top_k=k)
