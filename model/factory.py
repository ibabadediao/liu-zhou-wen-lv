import os
import time
from abc import ABC, abstractmethod
from typing import Optional

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI
from utils.config_handler import rag_config


"""
模型工厂类
"""

# DashScope 的 OpenAI 兼容模式端点
# 注意: qwen3.8 / deepseek-v4.1-flash 等模型仅在该接口提供, 旧的原生 Generation 接口会报"url error"
DASHSCOPE_COMPATIBLE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

# 网络超时: 之前未设置, DashScope SDK 默认会等 300s, 单次请求挂起就会把整轮对话卡死。
# 可通过环境变量调整, 默认 60s 足够单次规划生成(实测最长约 26s), 失败由上层兜底为重试/报错。
CHAT_MODEL_TIMEOUT = float(os.environ.get("LLM_TIMEOUT_SECONDS", "60"))
CHAT_MODEL_MAX_RETRIES = int(os.environ.get("LLM_MAX_RETRIES", "1"))
EMBEDDING_TIMEOUT = float(os.environ.get("EMBEDDING_TIMEOUT_SECONDS", "20"))
EMBEDDING_MAX_RETRIES = int(os.environ.get("EMBEDDING_MAX_RETRIES", "1"))


class TimeoutDashScopeEmbeddings(Embeddings):
    """
    带请求超时的 DashScope 嵌入实现。

    langchain_community 的 DashScopeEmbeddings 没有暴露超时参数, 底层 SDK 默认
    DEFAULT_REQUEST_TIMEOUT_SECONDS=300 且不会主动放弃, 检索一旦挂起整个问答流就无限卡住。
    这里直接调用 SDK 的 TextEmbedding.call 并传入 request_timeout, 超时后抛错由 Agent 降级处理。
    """

    # 各模型单次请求的文本条数上限不同, 统一按 10 保守分批
    BATCH_SIZE = 10

    def __init__(self, model: str, request_timeout: float = EMBEDDING_TIMEOUT,
                 max_retries: int = EMBEDDING_MAX_RETRIES):
        import dashscope

        api_key = os.environ.get("DASHSCOPE_API_KEY")
        if not api_key:
            raise RuntimeError("DASHSCOPE_API_KEY 未配置")
        dashscope.api_key = api_key
        self._text_embedding = dashscope.TextEmbedding
        self.model = model
        self.request_timeout = request_timeout
        self.max_retries = max(0, max_retries)

    def _call(self, inputs, text_type: str) -> list[list[float]]:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._text_embedding.call(
                    model=self.model,
                    input=inputs,
                    text_type=text_type,
                    request_timeout=self.request_timeout,
                )
                if resp.status_code == 200:
                    return [item["embedding"] for item in resp.output["embeddings"]]
                last_error = RuntimeError(
                    f"向量化接口返回 {resp.status_code}: {getattr(resp, 'message', '')}"
                )
            except Exception as e:
                last_error = e
            if attempt < self.max_retries:
                time.sleep(0.5)
        raise RuntimeError(f"向量化请求失败或超时({self.request_timeout}s): {last_error}")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH_SIZE):
            embeddings.extend(self._call(texts[i:i + self.BATCH_SIZE], "document"))
        return embeddings

    def embed_query(self, text: str) -> list[float]:
        return self._call(text, "query")[0]


# 基础模型工厂类
class BaseModelFactory(ABC):
    @abstractmethod   # 抽象方法，用于创建模型
    def generator(self) -> Optional[Embeddings | BaseChatModel]:
        pass

# 聊天模型工厂类
class ChatModelFactory(BaseModelFactory):
    def generator(self) -> Optional[Embeddings | BaseChatModel]:
        return ChatOpenAI(
            model = rag_config['chat_model_name'],
            api_key = os.environ['DASHSCOPE_API_KEY'],
            base_url = DASHSCOPE_COMPATIBLE_BASE_URL,
            timeout = CHAT_MODEL_TIMEOUT,
            max_retries = CHAT_MODEL_MAX_RETRIES,
        )

# 嵌入模型工厂类
class EmbeddingModelFactory(BaseModelFactory):
    def generator(self) -> Optional[Embeddings | BaseChatModel]:
        return TimeoutDashScopeEmbeddings(
            model = rag_config['embedding_model_name'],
        )

# 创建聊天模型实例 (deepseek-v4.1-flash 原生支持视觉, 不再需要独立 vision_model)
chat_model = ChatModelFactory().generator()
# 创建嵌入模型实例
embedding_model = EmbeddingModelFactory().generator()
