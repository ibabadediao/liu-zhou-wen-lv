import os
from collections import OrderedDict

from langchain_core.output_parsers import StrOutputParser

from rag.hybrid_retriever import HybridRetriever
from rag.vector_store import get_vector_store_service
from utils.prompt_loader import load_rag_prompt
from langchain_core.prompts import PromptTemplate
from model.factory import chat_model
from utils.logger_handler import logger
"""
RAG总结服务类：用户提问，搜索参考资料，将提问和参考资料交给模型，模型返回总结结果
"""

CONTEXT_CHAR_BUDGET = 4000      # 拼进提示词的参考资料字符上限, 超过则按序截断, 防止挤爆上下文
QUERY_CACHE_SIZE = 64           # 最近 64 个 query 的检索结果缓存, 省 embedding 请求

# 检索为空时的兜底话术: 明确告知模型"没有资料", 避免它在无依据时硬编答案。
# 这句话既作为工具返回值, 也提示模型可以改用其他工具(地点搜索等)。
# NO_HIT_MARK 是这个话术的稳定前缀: 上层据此判断"本轮是否真的没有资料", 用于资料缺口统计,
# 改动话术时必须保留这个前缀, 否则埋点会失准。
NO_HIT_MARK = "未在知识库中检索到"
NO_HIT_ANSWER = (
    NO_HIT_MARK + "与「{query}」相关的资料。"
    "请勿凭空编造答案: 可以改用地点搜索等其他工具获取信息, 或如实告知用户暂无该方面的可查证资料。"
)

# 追问特征词: query 很短且含这些词时, 说明它脱离了上下文就不可读(如"那门票呢")
_FOLLOWUP_HINTS = ("那", "这个", "那个", "它", "还有", "换一个", "再推荐", "第二个", "上面", "呢")

# query 改写提示词: 追问时结合历史补全成独立可检索的语句
REWRITE_PROMPT = """把用户的最新提问改写成一句独立、完整、可脱离上下文理解的检索语句。
要求:
1. 结合对话历史补全指代词(如"那门票呢"要补成"XX景点的门票价格")
2. 保留关键实体(地名/景点名/店名/品类)
3. 只输出改写后的检索语句本身, 不要解释、不要引号、不要前缀
4. 若最新提问本身已经完整, 原样输出

对话历史:
{history}

最新提问: {query}
改写结果:"""


class RagSummarizeService(object):
    def __init__(self):
        self.vector_store = get_vector_store_service()
        # 不固化 retriever: 检索条数 k 可在后台热改, 每次检索时动态读取最新配置
        self.retriever = HybridRetriever(self.vector_store)
        self.prompt_text = load_rag_prompt()
        self.prompt_template = PromptTemplate.from_template(self.prompt_text)
        self.model = chat_model
        self.chain = self.__init_chain()
        # LRU 缓存: query -> 已拼接好的 context 字符串
        self._context_cache: OrderedDict[str, str] = OrderedDict()

    def __init_chain(self):
        # 注意: 这里绝不能再串 print_prompt 之类的调试中间件,
        # 否则每次检索都会把完整提示词打进 stdout(污染日志 + 泄露用户问题 + 拖慢首字)
        chain = self.prompt_template | self.model | StrOutputParser()
        return chain

    def invalidate_cache(self):
        """知识库增删改后调用, 清空检索结果缓存, 避免返回已删除文档的旧内容"""
        self._context_cache.clear()
        logger.info("[rag]检索结果缓存已清空(知识库发生变更)")

    def _cache_key(self, query: str) -> str:
        """缓存 key = 向量库版本号 + query, 知识库变更后旧 key 自然失效"""
        return f"{self.vector_store.version}:{query}"

    # ============ 多轮 query 改写 ============

    def _needs_rewrite(self, query: str, history: list[dict] | None) -> bool:
        """只在"短 + 含指代/追问词 + 有历史"时才改写, 避免每次检索都多花一次模型调用"""
        if not history:
            return False
        stripped = query.strip()
        if len(stripped) > 16:
            return False
        return any(hint in stripped for hint in _FOLLOWUP_HINTS)

    def rewrite_query(self, query: str, history: list[dict] | None = None) -> str:
        """
        把追问改写成可独立检索的语句。
        Agent 调用路径不传 history(模型生成的 query 通常已自包含), 因此不产生额外开销;
        直接调用场景(如 Streamlit / 脚本)可传 history 获得完整改写能力。
        """
        if not self._needs_rewrite(query, history):
            return query
        try:
            # 只取最近 4 条历史, 够判断指代对象即可, 避免提示词过长
            recent = (history or [])[-4:]
            history_text = "\n".join(
                f"{item.get('role', 'user')}: {item.get('content', '')}" for item in recent
            )
            rewritten = chat_model.invoke(
                REWRITE_PROMPT.format(history=history_text, query=query)
            ).content
            rewritten = str(rewritten or "").strip().strip('"').strip("「").strip("」")
            if rewritten:
                logger.info(f"[rag]query 改写: 「{query}」 -> 「{rewritten}」")
                return rewritten
        except Exception as e:
            logger.warning(f"[rag]query 改写失败, 使用原始 query: {e}")
        return query

    # ============ 检索与上下文拼接 ============

    def _get_context(self, query: str) -> str:
        """
        检索 + 拼接参考资料, 带三层优化:
        1. LRU 缓存: 同一个 query 在 64 次内复用, 省一次 embedding 网络请求(~1s + token 费)
        2. 混合检索: 向量语义 + BM25 关键词, RRF 融合, 改善专有名词召回
        3. 字符预算: 超过 CONTEXT_CHAR_BUDGET 时按序截断, 防止后续 LLM 上下文溢出
        """
        cache_key = self._cache_key(query)
        if cache_key in self._context_cache:
            self._context_cache.move_to_end(cache_key)
            return self._context_cache[cache_key]

        context_docs = self.retriever.retrieve(query)

        parts = []
        total = 0
        for i, doc in enumerate(context_docs, 1):
            # 只保留文件名做来源标注, 不再拼接整个 metadata 字典(纯浪费 token)
            source = doc.metadata.get("source", "")
            name = os.path.basename(source) if source else "未知来源"
            piece = f"【参考资料{i}】({name}) {doc.page_content}"
            # 单块已经超预算: 整块丢弃, 避免截断一半的脏数据
            if total + len(piece) > CONTEXT_CHAR_BUDGET and total > 0:
                break
            parts.append(piece)
            total += len(piece)

        context = "\n".join(parts)

        self._context_cache[cache_key] = context
        self._context_cache.move_to_end(cache_key)
        if len(self._context_cache) > QUERY_CACHE_SIZE:
            self._context_cache.popitem(last=False)

        return context

    def rag_summarize(self, query: str, history: list[dict] | None = None) -> str:
        """
        RAG总结服务：用户提问，检索参考资料，将提问和参考资料交给模型，模型返回总结结果
        :param query: 用户提问
        :param history: 可选的历史对话, 传入后追问会被改写成独立检索语句
        :return: 模型总结结果
        """
        search_query = self.rewrite_query(query, history)
        context = self._get_context(search_query)

        # 检索为空: 直接返回兜底话术, 既不浪费一次模型调用, 也避免模型无依据硬编
        if not context.strip():
            logger.info(f"[rag]检索无命中, 返回兜底话术: {search_query}")
            return NO_HIT_ANSWER.format(query=query)

        return self.chain.invoke(
            {
                "input": search_query,
                "context": context
            }
        )


if __name__ == '__main__':
    rag_service = RagSummarizeService()
    result = rag_service.rag_summarize("螺蛳粉为什么闻着臭吃着香")

    print(result)
