# 柳州文旅智能体 · 项目交接文档

> 更新日期：2026-10-26
> 项目路径：`E:\学习资料\AI柳州文旅Agent`
> 源项目（参考）：`e:\学习资料\AI大模型RAG智能体开发_Agent`（扫地机器人智能客服，gitee: wei-shengyou/agent-sweep-bot）
> 领域资料：`E:\学习资料\柳州agent项目资料`（24 个 txt 已复制到本项目 `data\`；另有 `参考资料_PDF\` 4 个政府规划 PDF 未入库；2026-12-18 补充 11 篇 25–35 号 txt + 1 篇 PDF，现 `data\` 共 36 篇已全部入库）

---

## 一、项目目标

把"扫地机器人智能客服"多智能体项目改造为【柳州文旅智能体】：
- 主入口：FastAPI 独立 Web 服务（`POST /chat`，SSE 流式）
- 调试界面：保留 Streamlit（`app.py`）
- 4 个子智能体：文旅咨询 / 美食推荐 / 行程规划 / 闲聊（用户已确认此划分）

## 二、当前状态：代码改造已全部完成，静态验证通过

**架构**：`START → router(意图4分类) → (tour_agent | food_agent | itinerary_agent | chitchat_agent) → END`

### 文件清单与改造要点

| 文件 | 状态 | 说明 |
|---|---|---|
| `prompts/router_prompt.txt` | 重写 | 4 类意图：tour_qa / food_qa / itinerary / chitchat，兜底 tour_qa |
| `prompts/tour_prompt.txt` | 新建 | 文旅咨询 ReAct 提示词（rag_summarize / get_weather / get_user_location） |
| `prompts/food_prompt.txt` | 新建 | 美食推荐（rag_summarize / get_user_location） |
| `prompts/itinerary_prompt.txt` | 新建 | 行程规划（rag_summarize / get_current_date / get_weather / get_user_location），输出 Markdown 行程表 |
| `prompts/chitchat_prompt.txt` | 重写 | "柳州文旅小助"闲聊（get_weather） |
| `prompts/rag_summarize_prompt.txt` | 未改 | 本就通用（基于参考资料总结） |
| `config/prompts.yml` | 重写 | 指向上述 6 个提示词 |
| `agent/multi_agent.py` | 重写 | 4 子智能体编排；SUMMARY_PROMPT 改为旅行对话记录员（保留出行日期/天数/同行人/偏好）；compress_history 逻辑不变 |
| `agent/tools/agent_tools.py` | 重写 | 删除扫地机器人 Mock（get_user_id/get_current_month/fetch_external_data/external_data）；新增 `get_current_date`；高德密钥读环境变量 `AMAP_API_KEY`/`AMAP_PRIVATE_KEY`，yaml 为空兜底 |
| `utils/prompt_loader.py` | 重写 | `load_tour_prompt/load_food_prompt/load_itinerary_prompt/load_router_prompt/load_chitchat_prompt/load_rag_prompt`（通用 `_load_prompt` 实现） |
| `main.py` | 新建 | FastAPI 入口：`POST /chat` SSE（事件：session→chunk*→end）、`GET /health`、会话列表/消息/删除；全局单例 MultiAgentService；summary_caches 按会话隔离 |
| `app.py` | 改造 | 标题/文案改柳州文旅主题，逻辑不变 |
| `config/chroma.yml` | 改 | collection_name=`liuzhou_tourism`，chunk 400/overlap 50，k=4 |
| `config/agent.yml` | 改 | 高德 key 已清空（走环境变量）；保留 chat_db_path |
| `config/rag.yml` | 未改 | qwen3-max + text-embedding-v4 |
| `tests/test_compress.py` | 改 | 改为 import MultiAgentService（原引用遗留 react_agent） |
| `requirements.txt` | 新建 | streamlit/fastapi/uvicorn/langchain 全家桶/langgraph/dashscope/pypdf/pytest 等 |
| `data\` | 36 篇文档（35 txt + 1 pdf） | 01_城市概况 ~ 24_文化（源资料逐字一致）+ 25~35 补充篇（2026-12-18）；`chat_history.db`、`uploads\` 为运行数据不是知识库源 |
| 已删除 | — | `agent/react_agent.py`（遗留坏代码）、`prompts/main_prompt.txt`、`prompts/report_prompt.txt` |

**验证结果**：9 个 py 文件 AST 语法通过；4 个 YAML 可解析；6 个提示词文件齐套；data 下 24 个 txt 在位；全项目无"扫地机器人/客服/旧 Mock 工具"残留引用。

## 三、待办：需在本机终端执行（代码无待办）

```powershell
cd E:\学习资料\AI柳州文旅Agent
pip install -r requirements.txt

# 1. 重建知识库（data\ 下知识文档向量化，必须先做，需 DASHSCOPE_API_KEY）
python rag/vector_store.py

# 2. 启动 FastAPI（主入口）
uvicorn main:app --port 8000

# 3. 冒烟测试（SSE 流）
curl -N -X POST localhost:8000/chat -H "Content-Type: application/json" -d "{\"query\":\"柳州两日游怎么安排\"}"

# 或：Streamlit 调试界面
streamlit run app.py

# 单元测试（不消耗 API 额度）
pytest tests/test_compress.py -v
```

环境变量：
- `DASHSCOPE_API_KEY`：必设（ChatTongyi + DashScopeEmbeddings），沿用原项目环境配置即可
- `AMAP_API_KEY` / `AMAP_PRIVATE_KEY`：可选，不设只影响 IP 定位工具，其余功能正常（高德控制台"Web服务"类型 key + 数字签名私钥）
- `AMAP_JS_KEY` / `AMAP_JS_SECURITY_CODE`：可选，行程地图的矢量交互地图使用（高德"Web端(JS API)"类型 key + 安全密钥）。不配时自动使用后端底图 + 前端叠加的**可拖动底图**（按钮/双击/滚轮缩放，复用 `AMAP_API_KEY`）。本地启动时 `main.py` 会自动读取项目根目录 `.env`（已有环境变量优先，不覆盖），把这两个值写进 `.env` 即可，勿提交仓库
- `BOCHA_API_KEY`：可选，联网搜索（`web_search` 工具）的博查密钥，不设则该工具返回"未配置"提示，其余功能不受影响

联网搜索能力（2026-12 新增，`agent/tools/agent_tools.py`）：
- `search_places(keyword, city="柳州")`：走高德 POI 检索真实地点（景点/餐厅/酒店），返回名称/类型/评分/人均/地址/营业时间/电话。**复用已有高德 key，零额外成本**，已挂到 tour / food / itinerary 三个 Agent。
- `web_search(query)`：走博查 Web Search API 检索时效性资讯（节庆/政策/新闻），需 `BOCHA_API_KEY`，已挂到 tour / food 两个 Agent。

RAG 检索（`rag/hybrid_retriever.py`，2026-12 新增）：
- 检索已从「纯向量 top-k」升级为**混合检索**：向量语义召回 + BM25 关键词召回，用 RRF(倒数排名融合) 合并。专有名词（程阳八寨/窑埠古镇）召回明显改善。
- **零新增依赖**：自实现 BM25 + 中文 bigram 分词，不装 jieba/rank_bm25，不改 requirements/Dockerfile。
- BM25 索引随 `vector_store.version` 自动重建，知识库增删后立即跟上。
- 「无命中」判定：向量分 ≥0.12 **或** BM25 强命中(≥6.5) 才放行，两路都弱判空 → 返回兜底话术且不调 LLM。阈值实测标定，见 `hybrid_retriever.py` 注释。
- 检索评测：`python tests/eval_rag.py --show-fail`（52 条 golden set，对比纯向量与混合检索的 hit@k / recall@k / MRR）。**改切分、改 embedding、改检索参数后务必跑一次**。

知识库补充（2026-12-18，`data/25~35` 共 11 篇，入库 51 个新块，总块数 141，文档 36/36）：
- 补的是原 24 篇覆盖为 0 的主题：洞穴遗址与溶洞（白莲洞/都乐岩）、城市公园与亲子场馆（园博园/雀儿山/科技馆/动物园/君武森林/303 观景）、奇石文化与工业文创（奇石馆/奇石节/柳空文创园/螺蛳粉产业园/卡乐星球/克里湾）、县域景点（三江鼓楼/风雨桥/丹洲/融安石门仙湖）、红色与乡村游（成团会议旧址/古砦/知青城/百朋荷苑/雨卜）、节庆日历（紫荆花季/三月三/多耶节/芦笙斗马节/金桔季等，**日期以当年官方公告为准**）、机场航班与旅游交通（白莲机场大巴时刻票价、高铁速查、旅游公交）、县域小吃（滤粉/铜瓢粑/油茶/酸鱼等）、商圈购物与旅游优惠（步行街/万达/万象城/一键游广西/桂票通）、四日五日与周边联游行程、温泉露营与民宿。
- 入库方式：`KnowledgeBaseManager().ingest_pending()`（增量，按 `md5.txt` 去重；全量重建用 `python rag/vector_store.py`）。
- 评测基线（52 条）：混合检索 Hit@4=100%、Recall=98.1%、MRR=0.933；纯向量 Hit=98.1%、Recall=96.2%、MRR=0.896。新增题 id 41–52 覆盖上述主题。
- 仍未覆盖/建议下一步：实时票价与临时闭馆、当年节庆具体日期（需 `web_search`）、酒店具体房型价格、小众乡镇公交班次。

可选扩展：4 个政府规划 PDF 想入库，直接拷进 `data\` 重跑 `python rag/vector_store.py`（md5.txt 自动去重）。

## 四、关键技术约定与坑（改代码前必读）

1. **execute_stream 绝不能再截断历史**：截断/压缩统一由 `compress_history` 负责；若在 execute_stream 里再取 `[-N:]` 会把开头的摘要 system 消息切掉（双重截断 bug，`tests/test_compress.py::test_execute_stream_keeps_summary_message` 是回归测试）。
2. **SSE chunk 语义**：`execute_stream` yield 的是"子智能体内部各超级步的最后一条消息"（AI思考 / 工具结果 / 最终回答各一条），**不是增量 delta**；最终完整回答 = 最后一个 chunk。main.py 的 end 事件、app.py 的 `response_messages[-1]` 都依赖这一点。
3. **摘要缓存按会话隔离**：FastAPI 用模块级 `summary_caches` 字典（进程重启丢失无碍，最多多做一次压缩）；Streamlit 用 session_state。换会话必须换 cache。
4. **向量库去重**：靠 `md5.txt` 记录已处理文件；若清空/更换 `collection_name` 或改了切分参数想重灌，需删掉 `chroma_db\` 和 `md5.txt` 再跑 ingest。
5. **意图兜底**：router 结构化输出解析失败时兜底 `tour_qa`（文旅咨询占大头，兜错损失最小）。
6. **子图流式**：`graph.stream(..., subgraphs=True)` 且 config 必须透传给子 Agent，否则前端看不到思考/工具过程。
7. **混合检索的两条路职责不同**：向量路负责「语义相关性判定 + 模糊表达」，BM25 路负责「专有名词精确匹配 + 提升排名」。**BM25 分值不可跨 query 比较**（长 query 天然更高，实测「股票市盈率」4.35 高于「文庙」3.13），所以 BM25 绝不能单独用来判空，只能作为向量门禁的补充放行条件。
8. **RAG 链里不要串调试中间件**：`rag_service.__init_chain` 曾串过 `print_prompt`，导致每次检索把完整提示词（含用户问题）打进 stdout——污染日志、泄露隐私、拖慢首字。已移除，勿再加回。
9. **改 RAG 相关代码后跑评测**：`python tests/eval_rag.py --show-fail`，确认 hit@k / MRR 不退化。当前基线（52 条）：混合检索 hit@4=100%、recall=98.1%、MRR=0.933。
10. **新增知识文档走 `data\*.txt` + 入库 + 评测集补题三步**：只放文件不会进库，必须跑 `KnowledgeBaseManager().ingest_pending()`（或重建）；同时在 `tests/golden_set.json` 补对应问题，否则覆盖提升在评测上看不出来。文档里时效性内容（票价/时刻/节庆日期）要写明「以官方公告为准」。

## 五、验收样例（4 条意图各一条）

| 意图 | 测试问题 |
|---|---|
| tour_qa | 柳州有哪些必去的景点 |
| food_qa | 推荐几家正宗的螺蛳粉店 |
| itinerary | 帮我规划一个柳州两日游 |
| chitchat | 今天天气怎么样 |

对照日志确认：router 打出 `[router]意图分类结果: xxx`，命中对应子智能体，RAG 类问题能检索到 `data\` 资料内容。

## 六、行程卡片：生成、编辑与分享

链路：`itinerary_agent` 调 `emit_itinerary` → 工具返回 `ITINERARY_MARK + JSON` → `execute_stream` 识别标记 → SSE 下发 `itinerary` 事件 → `main.py` 落库并回传 `id` / `shareToken` → 前端 `ItineraryCard` 渲染。

| 接口 | 权限 | 说明 |
|---|---|---|
| `GET /itineraries?q=` | 需登录，仅本人 | 「我的行程」列表：摘要（天数/条目数/每天前 3 条标题/更新时间/分享令牌），按最近修改倒序；`q` 命中标题/主题/日期/条目名/贴士 |
| `GET /itineraries/{id}` | 需登录且为本人 | 卡片详情；不存在与非本人统一 404 |
| `PATCH /itineraries/{id}` | 需登录且为本人 | 保存手工修改（标题 / 天 / 单条安排 / 贴士），分享令牌不变 |
| `DELETE /itineraries/{id}` | 需登录且为本人 | 删除行程，同时清空消息里的 `itinerary_id` 引用；不存在与非本人统一 404 |
| `GET /share/itinerary/{token}` | 免登录 | 分享页，只返回 `title/days/tips/createdAt` |

前端页面：`/trips`（`ItinerariesView.vue`，侧边栏「我的行程」入口）——卡片列表、前端即时搜索（标题/主题/日期/条目名）、删除、「分享页」新开分享链接、「继续编辑」跳 `/chat?session=<会话>&itinerary=<行程>` 打开原会话并高亮定位该卡片。
**路由路径必须用 `/trips` 不能用 `/itineraries`**：后者已被列表 API（`GET /itineraries`）占用，浏览器直接打开会命中接口返回 401 JSON 而不是页面（SPA 回退只在未匹配路由时生效）。

约定：

1. **结构校验在服务端重做一遍**（`utils/itinerary_schema.py`）：天数按顺序重编号、空标题占位行丢弃、字段按白名单截断、日期必须 `YYYY-MM-DD`、全部天没有安排时拒绝保存。前端 `maxlength` 只算体验，不能当校验。
2. **分享令牌不随编辑变化**：用户改完行程后，之前发出去的链接必须仍指向同一份（已更新的）数据。
3. **`updatedAt != createdAt` 即"用户改过"**，卡片标题下显示"已编辑"。
4. 分享页只读：`ItineraryCard` 的 `editable` 只在本人会话里传 `true`，编辑动作依赖登录态。
5. 改卡片或编辑链路后回归：`pytest tests/test_itinerary_update.py -v`（结构校验 + 归属校验 + 历史恢复），前端 `npm run build`。
6. **「我的行程」列表只返回摘要**（`utils/chat_history.list_itineraries`，不返回完整 `days`，只带每天前 3 条标题）；完整内容仍走详情接口。列表查询与删除都带 `user_id` 条件，非本人统一 404；删除行程会 `UPDATE messages SET itinerary_id = NULL`，避免历史消息挂悬空卡片 ID。回归：`pytest tests/test_itinerary_list.py -v`（10 条：摘要字段、按最近修改排序、关键词命中标题/主题/条目/贴士与大小写、归属隔离、删除清引用、损坏 `days_json` 容错）。

## 七、问询分析：热力图与资料缺口

链路：`/chat` 流式过程中累积埋点 → 流结束（含异常、客户端断开）写 `query_logs` 一行 → `GET /admin/analytics` 聚合 → 后台「数据看板 / 问询分析」。

| 接口 | 权限 | 说明 |
|---|---|---|
| `GET /admin/analytics?days=30` | 管理员 | 总量、缺口分级、意图分布、日趋势、高频问题、缺口清单 |

埋点怎么来的（`query_logs` 每行一轮提问）：

| 字段 | 来源 |
|---|---|
| `intent` | 子图命名空间的节点名反推（`tour_agent` → `tour_qa`）。路由走 `with_structured_output`，不产生可见 token，抓不到流式内容，所以不用解析路由输出 |
| `tools` | 流里的 `ToolMessage.name` |
| `gap_level` | **2** = RAG 工具返回 `NO_HIT_MARK` 前缀（检索完全落空）；**1** = 回答里出现 `GAP_HINTS` 里的措辞（自认"资料未包含/无法据此"）；**0** = 正常 |
| `latency_ms` | 生成器开始到结束的墙钟时间，含模型与工具耗时 |

约定与坑：

1. **`gap_level` 必须分两级**。只统计"检索完全落空"会漏掉最常见的一类缺口——检索返回了不相关资料、模型答不上来自认资料不足（实测「柳州国际会展中心停车收费标准」就是这种）。只靠检索状态识别不到，必须同时看回答措辞。
2. **`message_id` 加 UNIQUE 做幂等**。实时写入与历史回填共用这张表，重复写不会把热门问题刷上去；`_init_db()` 里的 `INSERT OR IGNORE ... SELECT` 每次启动都跑，成本可忽略，同时兜住"进程崩溃没写埋点"的漏样本。
3. **回填的行 `intent` 为空、`gap_level=0`**，只参与总数与聚类，不会被误判成缺口；前端的"已识别意图"就是用来区分这部分的。
4. **聚类用 bigram Jaccard，阈值 0.5 偏保守**：`文庙门票多少钱` 与 `文庙门票` 会合并，但 `文庙门票多少钱` 与 `文庙要门票吗` 不会。宁可多一行让人看懂，也不要把两个不同景点错并成一条。"高频问题"里同一件事出现两行属于已知取舍，不是 bug。
5. **话题标签用领域词表匹配（`utils/analytics.py` 的 `LEXICON`），不要换回 n-gram**：字符 n-gram 会切出"际会""么定"这类跨词边界碎片，放在看板上会误导人。词表没命中就留空。
6. 改埋点或分析口径后回归：`pytest tests/test_analytics.py -v`。

## 八、答案反馈：把"答得不好"变成可执行清单

链路：回答下方点「有用 / 没帮助」→ `POST /messages/{id}/feedback` → `message_feedback` 一行 → 后台「数据看板 / 答案反馈」聚合，或导出成 `tests/golden_set.json` 候选。

| 接口 | 权限 | 说明 |
|---|---|---|
| `POST /messages/{message_id}/feedback` | 登录 | `{rating: 1|-1, reasons: [code], comment}`；重复提交为覆盖 |
| `GET /admin/feedback?days=30` | 管理员 | 好评率、原因分布、最近点踩、被踩问题聚类、评测集候选 |
| `GET /admin/feedback/candidates?days=30` | 管理员 | 点踩问题导出成评测集条目（`expected` 为检索建议值，`needs_review=true`） |

约定与坑：

1. **`message_id` 必须由 `end` 帧下发**。库里消息是流结束后才写入的，前端在流式期间没有 ID，无法绑定反馈。`main.py` 两处 `_sse("end", ...)` 都带 `message_id`，`get_messages` 也返回每条消息的 `id`。
2. **只允许评价自己的、role=assistant 的消息**。非本人、用户消息、不存在的 ID 统一 404——用 403/404 区分等于给人一个探测他人对话的接口。
3. **`UNIQUE(message_id, user_id)` 让重复提交变成覆盖**。用户先踩后赞是改主意，不是两条记录，否则好评率会被同一条回答重复计算。
4. **反馈要冗余存 `query`**（该回答之前最近一条用户消息）。只存 `message_id` 的话，看板上只有一条孤零零的踩，补资料的人不知道去补什么。
5. **原因用固定码，不用自由文本**：`utils/analytics.FEEDBACK_REASONS`（信息有误 / 资料里没有答案 / 信息过时 / 没回答我的问题 / 表达混乱）。自由文本只在 `comment` 里做补充，无法统计成分布。
6. **导出的 `expected` 只是建议值**。用户的踩恰恰说明当前检索结果有问题，直接把它写成标准答案会把错误固化进评测集，所以每条都带 `needs_review`，必须人工核对后再用。
7. 改反馈链路后回归：`pytest tests/test_feedback.py -v`；开发态新增了 `/messages` 代理，换端口调试时 `VITE_BACKEND` 覆盖即可。


## 九、行程地图：地点定位与路线展示

链路：行程卡片点「地图」→ `ItineraryMap.vue` 拉 `/itineraries/{id}/map`（分享页走 `/share/itinerary/{token}/map`）→ `utils/itinerary_geo.py` 按条目名解析经纬度（`place_geo_cache` 缓存）→ 前端按天显示编号标注、路线与地点清单。未配 JS key 时走 `ItineraryPanMap.vue`：后端按视野出纯底图，前端叠加标注/路线，**可拖动、可缩放**（按钮 / 双击 / 滚轮，移动端触屏拖动 + 按钮）。

| 接口 | 权限 | 说明 |
|---|---|---|
| `GET /config/map` | 公开 | 运行时下发高德 JS key / 安全密钥与底图可用性 |
| `GET /itineraries/{id}/map` | 需登录且为本人 | 每天点位（坐标 / 未定位原因）与当天路线 |
| `GET /itineraries/{id}/map/base.png?lng=&lat=&zoom=&w=&h=` | 需登录且为本人 | 按视野取纯底图（无标注，2 倍图，`zoom 3-18`、`w/h 64-1024`，超范围 422，上游失败 502） |
| `GET /itineraries/{id}/map.png?day=` | 需登录且为本人 | 后端生成的整张静态路线图（旧降级产物，保留兼容；`day` 空为全部天） |
| `GET /share/itinerary/{token}/map`、`/map/base.png`、`/map.png` | 免登录 | 分享页同款地图（凭令牌） |

约定与坑：

1. **零新增密钥**：地点解析、底图/路线图都复用已有高德「Web 服务」key（`AMAP_API_KEY` / `AMAP_PRIVATE_KEY`），坐标 GCJ-02。未配 JS key 时默认就是可拖动底图（`ItineraryPanMap.vue`），不再是一张不能动的图；另申请「Web 端(JS API)」key（`AMAP_JS_KEY` + `AMAP_JS_SECURITY_CODE`）后自动升级为高德 JS SDK 矢量地图（由 `/config/map` 下发，**不写进构建产物/仓库**，建议配域名白名单）；SDK 加载失败也会回落到可拖动底图。
2. **名称匹配必须严格并做候选重排**（`_name_score` / `_pick_best_candidate`）：检索词与候选名按 完全相等 100 > 前缀+通用后缀 92 > ≥3字反包含 82 > ≥5字品牌包含/带行政区前缀 70–88 > 有序子序列 66+覆盖率 > 去通缀相等 60 打分，**文本检索取前 10 条与输入提示结果一起选最高分**，不再用首条命中。仅去通缀相等会接受近似但不同地点（「五星步行街」→「五星美食街」），必须让「五星商业步行街」以更高分胜出；前缀后接长商家名的「五星步行街美宿」只给 62 分。品类词被嵌在其他地名中（「水上公交」→「窑埠古镇水上公交码头」）直接拒绝，只有 ≥5 字品牌名或带省/市/区/县行政前缀的才允许包含匹配。
2.1 **输入提示兜底**（`_search_inputtips`，`/v3/assistant/inputtips`）：POI 文本检索无匹配时调用，对俗称/长名称召回更准（「柳江音乐喷泉」文本检索 0 条，输入提示召回「柳江大型音乐喷泉」）；顺序为 POI 文本 → 输入提示 → 地理编码，各自独立捕异常。
2.2 **地点清洗补动作后缀**：`南车渡码头坐水上公交` → `南车渡码头`（`坐/乘/搭 + 水上公交/游船/公交…` 被当动作后缀剥离）；清洗后仍是纯品类的「水上公交」不定位。
2.3 **解析规则变更必须递增 `_CACHE_VERSION`**（当前 `v4`）：缓存键带版本前缀，改打分/清洗规则后旧缓存自动失效重算，否则旧错误结果（五星步行街→五星美食街）会永久生效。
2.4 **行程提示词约束地点写法**（`prompts/itinerary_prompt.txt` emit_itinerary 条目）：景点/美食/住宿/体验的 title 必须是 search_places 能检索到的具体地点全名，禁止「螺蛳粉午餐」「本地牛杂火锅午餐」「酒店周边嗦粉早餐」「聚宝/凤张/西环肥仔就近选」这类品类/泛称/带选择的写法，备选写入 note；括号只放门票/时段说明，不放店名。
2.5 **升级方向（尚未实现）**：酒店锚点（用住宿条目做中心，`/v3/place/around` 附近检索解决「酒店周边嗦粉」类）、关键词别名表/大模型查询改写、用户手动纠错回写高优先级别名、标注置信度与候选选择 UI、离线标注集评估精准率。
3. **事务性条目不定位**：`normalize_place_name` 会去括号、餐次标签、动词前后缀；「返回酒店休息」「午餐」等泛称清洗后为空，标 `not_place` 不检索；多地点用 `—`/`→` 串联时只取第一个（「五星步行街—风情港宵夜」→ 五星步行街）。
4. **缓存策略**：`place_geo_cache` 与聊天同库（`chat_history.DB_PATH`）。命中坐标永久有效；明确查无写 `miss`（7 天过期）；接口异常/限流不写缓存，下次重试；`ENGINE_RESPONSE_DATA_ERROR` 当作该接口无结果，不挡另一个接口兜底。
5. **高德静态图参数坑**：`paths` 样式必须写满 5 段 `线宽,颜色,透明度,填充色(空),填充透明度`，少一段直接 `20003 UNKNOWN_ERROR`；markers 的 label 只支持英文/数字；`amap_request` 对限流码（10004/10019/10020/10021）退避重试，地点解析仍串行 0.35s 间隔防 QPS 超限。
6. **分享页需补 token**：`/share/itinerary/{token}` 不返回 `shareToken`，`ShareView` 必须把路由里的 token 补进行程对象，否则地图组件拿不到令牌（实现时踩过）。
7. **天颜色按完整行程天序号取**：后端 `DAY_COLORS` 与前端 `colorOf()` 同序；筛选单天时不能按过滤后的数组重新编号，否则 Day2 会显示成 Day1 的颜色。静态图与交互图每天编号都从 1 重新开始，清单/标注一致。
8. **交互地图标注必须 `mapInstance.add(overlays)`**：`renderOverlays` 创建 `AMap.Marker` / `AMap.Polyline` 后只放进数组不会显示，需在循环结束先 `mapInstance.add(overlays)` 再 `setFitView`；换天重绘时先 `remove` 旧数组再 `add` 新数组。标注 DOM 由高德注入，样式放在非 scoped 的 `<style>` 块。
9. **可拖动底图的投影（改 `ItineraryPanMap.vue` 必看）**：高德静态图 `zoom` 每级像素翻倍且比通用瓦片偏大一级，实测**世界像素 = `512 * 2^zoom`**（标准 Web Mercator，GCJ-02 直接投影）。`project/unproject` 常量 `TILE=512` 不能改；底图按容器宽高各外扩 110px（单边上限 1024）请求，所以拖动一小段不露底；拖动结束用「画布中心在底图上的像素 → 反算经纬度」重取底图，加载期间保留旧图+位移，新图 `onload` 后与标注/路线一起原子切换（避免闪跳）。同视野在 `static_base_png` 的 `lru_cache(96)` 命中，不重复耗额度；`requestView` 里同一 URL 在途时**不能**递增 `seq`（否则把在途请求作废会卡在加载中）。标注/路线由前端画在底图上，筛选某天时 `fitTarget()` 重新适配该天点位。
10. 回归：`pytest tests/test_itinerary_map.py -v`（地点清洗、名称匹配、缓存、地图结构、静态图参数、底图参数与缓存）+ `tests/test_itinerary_update.py` / `test_feedback.py` / `test_analytics.py`；前端 `npm run build`。配好 JS key 后需实测交互地图（标注显示、拖动、缩放、弹卡、按天切换、分享页、移动端）。





## 十、决策前追问：ask_user 澄清卡片

链路：`itinerary_agent` / `tour_agent` / `food_agent` 在需求缺关键信息或需要用户拍板时调 `ask_user` → 工具抛 `ClarifyRequested`(继承 `GraphBubbleUp`) 中止本轮 ReAct 循环 → `_make_agent_node` 捕获后回填带 `ASK_USER_MARK` 的 `AIMessage` → `execute_stream` 识别并 yield `("clarify", json)` 后立即结束 → `main.py` 发 `clarify` SSE、把追问文本落库为助手消息 `content` 并把卡片 JSON（含 `intent`）存 `messages.clarify_json`、`end` 帧带 `clarify` 与 `message_id` → 前端 `ClarifyCard.vue` 渲染选项/可多选/自填框 → 提交时把回答拼成一条用户消息发送并带 `reply_to` = 追问消息ID → 后端 `resolve_clarify_intent` 校验"本会话最新一条助手追问"后以 `forced_intent` 锁定原智能体，跳过路由分类。

约定与坑：

1. **`ask_user` 必须抛 `ClarifyRequested`（`GraphBubbleUp` 子类），不能只返回标记字符串**：ToolNode 对普通异常会转成"工具报错"ToolMessage 让模型继续；即使消费端见到标记就 `return`，LangGraph 节点线程仍会在后台继续调模型（实测会多调一次模型甚至继续排行程、白白消耗 token）。抛 `GraphBubbleUp` 由 ToolNode 原样冒泡，`_make_agent_node` 捕获后本轮彻底停止，不再调用模型。
2. **追问标记消息由父图节点回填，`ns` 为空**：`execute_stream` 原来 `if not ns: continue` 会把它丢掉；必须在跳过前先识别父图 `AIMessage` 的 `ASK_USER_MARK` 标记，并补一条 `{"tool":"ask_user"}` trace。
3. **`reply_to` 只认"本会话最新一条助手消息且带追问"**（`utils/chat_history.resolve_clarify_intent`），且必须在本次用户消息 `add_message` **之前**校验；过期卡片、非本人会话、用户消息一律返回 None，回退普通路由。前端也只在追问卡片位于会话最后一条时可作答，历史卡片置灰只读。
4. **不用卡片、手打回答也要接得上**：`router_node` 会把紧邻的上一条助手文本（截断 600 字）连同用户最新输入交给分类器；`router_prompt.txt` 的「追问回答判定」要求沿用上一轮追问对应的意图（itinerary/tour_qa/food_qa），即使回答很短（"两日游""带父母"）。
5. **落库内容与卡片 JSON 分工**：助手消息 `content` 是 `utils/clarify.py::clarify_as_text` 渲染的问题+选项文本（下一轮模型靠它理解用户在回答什么）；`clarify_json` 仅给前端恢复卡片（`{intro, questions:[{id,question,options,multiple,allowCustom}], intent}`）。前端在有 `m.clarify` 时隐藏普通气泡与反馈按钮。
6. **模型输出不可信**：`normalize_clarify` 负责去空/去重/压平空白并限量（≤3 题、每题 ≤4 选项、问题 80 字、选项 16 字）；没有有效问题时不抛异常、返回提示让模型继续正常回答，绝不弹空卡片。
7. **提示词约束**：`itinerary_prompt.txt`「行前问询与决策征询」规定必须追问的场景（只报"柳州几游"、天数有了但同行人/偏好全未知、多个合理方案需拍板）、不要追问的场景（信息已足够、纯细节咨询、"随便/直接安排"）、每轮 1-3 题且每题给 2-4 个短选项、调用 `ask_user` 后本轮立即结束不得同时 `emit_itinerary`、整段最多追问 2 轮；`tour_prompt.txt` / `food_prompt.txt` 只在推荐/挑选且缺关键偏好时按需问 1-2 题，门票/时间/历史/位置等事实问题直接答。
8. 回归：`pytest tests/test_clarify.py -v`（清洗上限、文本渲染、旧库迁移、最新追问校验、流中止与 `forced_intent`、路由上下文、工具抛异常）+ `test_compress.py` / `test_itinerary_update.py` / `test_feedback.py` / `test_analytics.py`；前端 `npm run build`。


## 十一、追问/回答卡死与刷新后重试修复

问题：回答追问后偶发卡死（SSE 长时间无响应）；刷新后该条用户回答已落库但没有助手回复，追问卡片置灰为"已回答"，再次发送时被路由到闲聊或答非所问。

根因：
1. `ChatOpenAI` 与 DashScope 嵌入都没有超时配置（SDK 默认 300s 且带重试），检索接口挂起时整轮对话被无限阻塞。
2. 用户消息没有持久化它回答的是哪张追问卡片（只有前端请求带 `reply_to`），刷新后重试缺上下文、无法锁定原智能体。
3. `resolve_clarify_intent` 要求追问是"最后一条消息"，回答落库后（即使助手还没回复）就被判为过期。
4. 前端没有失败态与重试入口；失败时助手占位被保留或消失，用户只能重新打字。

修复与约定：
1. **超时**：`model/factory.py` 给 `ChatOpenAI` 设 `timeout=LLM_TIMEOUT_SECONDS(默认60)`、`max_retries=LLM_MAX_RETRIES(默认1)`；嵌入改用 `TimeoutDashScopeEmbeddings`，直接向 DashScope SDK 传 `request_timeout=EMBEDDING_TIMEOUT_SECONDS(默认20)`、重试默认 1 次。RAG 工具抛错由 Agent 降级处理，不再拖死整轮。
2. **流看门狗**（`utils/stream_guard.py`）：把 `service.execute_stream` 放到后台 daemon 线程消费；主线程每 `heartbeat=10s` 无事件就发 `: ping\n\n` SSE 注释心跳保活，超过总时限 `timeout`(默认 180s，环境变量 `CHAT_TURN_TIMEOUT` 可调) 抛 `TimeoutError`，`/chat` 统一走中断收尾：已生成片段仍落库并发 `end`，再发 `error`（超时文案提示点「重新发送」）。前端 `streamChat` 另设 45s 空闲超时（任何字节到达都会重置），断开/超时抛可读错误。
3. **持久化追问关联**：`messages` 新增 `reply_to` 列（自动迁移；旧库中内容以 `（回答上面的问题）` 开头的用户消息按之前最近的 assistant 追问回填）。发追问回答时存 `reply_to`；`get_messages` 返回 `replyTo`。`resolve_clarify_intent` 改为"该追问之后没有更新的助手消息"即可有效——允许其后存在一条尚未获回复的用户回答，重试仍能锁定原意图；助手已产生新回答后旧卡片仍失效。
4. **重试接口**：`ChatRequest` 新增 `retry_of`；`get_retryable_message` 仅接受"本会话最后一条且角色为用户"的消息。`/chat` 重试时复用该用户消息（不重复落库、埋点/消息ID一致），从库里 `reply_to` 恢复 `forced_intent`，并把该消息从 `history` 中剔除后由本轮重新追加，避免重复上下文；`session` 首帧新增 `user_message_id` 供前端定位。
5. **前端**：`ChatView.vue` 在结尾无回复的用户消息或失败回答下渲染「重新发送」（`.retry-bar`），重试复用原用户消息对象和 `replyTo`；空的助手占位在失败时移除，保证"重新发送"出现在最后；`api.js` 的 `streamChat` 支持 `retryOf`。`submitClarify` 仍带 `replyTo` 提交。
6. **路由兜底**：`_previous_assistant_text` 改为向前跳过连续用户消息取最近一条助手消息，用户中断后补发/重发回答仍能把追问上下文交给分类器；`chitchat_prompt.txt` 去掉"找专员/请重新发送"这类推诿话术，改为自然承接。
7. 回归：`pytest tests/test_clarify.py tests/test_stream_guard.py -v`（`reply_to` 落库/回填、可重试消息判定、仅最新助手追问有效、看门狗心跳/超时/异常透传、路由上下文）+ `test_compress.py` / `test_itinerary_update.py` / `test_feedback.py` / `test_analytics.py`；假服务走通 `/chat`：追问 → 回答失败 → `retry_of` 重试恢复 `itinerary` 且用户消息不重复，挂起时收到 `: ping` 并按超时收尾留下可重试消息；真实模型两轮（追问 → 回答后生成行程）通过；`npm run build`。


## 十二、追问维度扩充（预算等关键决策项）

问题：追问只覆盖天数/同行人/兴趣，预算、住宿档次、出发交通、日期、忌口等会明显改变方案的维度经常漏问。

调整：
1. **上限 3→4 题**：`utils/clarify.py` 的 `MAX_QUESTIONS=4`；`AskUserArgs.questions` 与 `ask_user` 工具描述同步改为 1-4 个，并写明优先覆盖维度；前端 `ClarifyCard.vue` 按 `v-for` 动态渲染，无需改动。
2. **`itinerary_prompt.txt`「行前问询与决策征询」重写**：
   - 盘点清单 A→G：A 时间/日期、B 同行人（人数/老人小孩）、C 预算与住宿档次、D 兴趣偏好与必去/不去、E 节奏与体力、F 出发地与往返交通、G 场景补充（住宿区域、忌口辣度、特殊需求、夜游演出）；
   - 必须追问场景新增「预算或住宿档次未提且会明显改变方案时，预算必须问」；
   - 给出参考选项示例（人均预算：经济 500元内 / 舒适 500-1000元 / 品质 1000-2000元 / 预算充足 2000元+；住宿档次、同行人、兴趣、节奏、出发日期）；
   - 第一轮优先覆盖天数/日期、同行人、预算、兴趣或节奏；第二轮补齐剩余关键项（仍限全程最多 2 轮），之后按合理默认并在贴士写明假设；用户说"随便/不限/你定"的维度不再重复问。
3. **`tour_prompt.txt`**：重点维度扩为同行人体力、预算、兴趣、时间、出发交通 5 项，强调预算未知且涉及门票/体验/包车/住宿餐标时必须问，不得被其他维度挤掉；题数 1-4。
4. **`food_prompt.txt`**：重点维度明确为口味忌口（辣度/酸笋/过敏）、人均预算（30元内 / 30-60元 / 60-100元 / 100元以上）、场合与人数（是否介意排队环境）；题数 1-3。
5. 回归：`tests/test_clarify.py` 上限断言更新为 4 题并加入预算题用例；`pytest tests/test_clarify.py tests/test_stream_guard.py tests/test_compress.py tests/test_itinerary_update.py tests/test_feedback.py tests/test_analytics.py -q` → 68 passed, 1 skipped。真实模型验证：`帮我规划一下柳州两日游` 返回 4 题（日期/同行人/人均预算/兴趣）；`推荐几家柳州螺蛳粉店` 返回 3 题（辣度/酸笋/人均预算+场合）；`周末带爸妈去柳州玩，推荐去哪些景点` 与 `五一两个人去柳州玩，有什么好玩的推荐` 均含人均预算题。


## 十三、模型额度耗尽 403 与错误提示分类

现象：17:51–17:52 用户发送「哈哈哈」连续三次，界面提示「回答尚未完成」+「重新发送」，没有回答。

原因（日志 `logs/agent_20261218_115301.log` 第 409/621/691/761 行及之后）：
- 模型接口返回 `Error code: 403 - Free quota exhausted. To continue accessing the model on a paid basis, please add funds or disable the "use free tier only" mode in the management console.`
- 当前 `config/rag.yml` 的 `chat_model_name: deepseek-v4.1-flash-1017`；`DASHSCOPE_API_KEY` 来自系统环境变量（`.env` 中未配置该键，`_load_dotenv` 不覆盖已存在环境变量）。
- 旧代码把所有中断统一提示为「回答尚未完成，请点『重新发送』再试一次」，用户无法判断是额度/鉴权还是网络问题，反复重试（数据库消息 305–307 为三条无回复的「哈哈哈」）。
- 处理方式：到阿里云百炼控制台充值、或关闭「仅使用免费额度」模式，或更换有额度的 `DASHSCOPE_API_KEY` 后重启后端（运行中的进程仍是 11:53 启动的旧代码，需重启才加载新改动）。

代码改动：
1. 新增 `utils/error_messages.py::classify_stream_error(exc)`：纯函数，按错误文本 + HTTP 状态码分类为 `quota / auth / rate_limit / timeout / network / server / unknown`，返回 `{code, retryable, message}`；额度耗尽与鉴权失败 `retryable=False`，文案给出明确下一步（充值/关闭免费额度模式/换 Key）。
2. `main.py` 中断收尾改为 `err = classify_stream_error(e)`，`error` 帧下发 `{message, code, retryable}`，保留原有 `end` 帧与落库逻辑、`return` 位置不变。
3. `frontend/src/views/ChatView.vue`：记录 `errorInfo`，`markTurnFailed(userMsg, target, errorInfo)` 把失败原因挂到消息上；重试条文字改为显示具体原因（无原因时回退「回答没有完成」），并保证长文案换行、按钮不挤压；重试开始时清空旧的 `error`。
4. 测试：新增 `tests/test_error_messages.py`（7 个用例，覆盖 403 免费额度、纯文本额度、401/403 鉴权、429、TimeoutError、网络/503、未知兜底）；`pytest tests/test_error_messages.py tests/test_clarify.py tests/test_stream_guard.py -q` → 32 passed；`npm run build` 通过。


## 十四、登录与注册防护

问题：登录接口可无限试错；注册完全开放，可批量建号消耗模型额度；未配置 ADMIN_PASSWORD 时管理员口令硬编码为 `admin123`。

调整：
1. 新增 `utils/auth_guard.py`（进程内、线程安全、纯逻辑可单测）：
   - `AttemptLock`：失败计数 + 临时锁定。同一用户名 15 分钟内失败 5 次锁 5 分钟；同一 IP 15 分钟内失败 20 次锁 15 分钟；锁定期间失败只回报剩余时间，不延长锁定；锁定到期自动清零。
   - `RateLimiter`：同一 IP 每小时最多 10 次注册尝试（滑动窗口）。
   - `registration_policy` / `invite_ok`：`ALLOW_REGISTRATION=0` 关闭注册；配置 `REGISTER_INVITE_CODE` 后必须填对邀请码（`hmac.compare_digest` 常量时间比较）。
   - 内存键数上限 20000，超限优先清理过期项；阈值可通过 `LOGIN_MAX_FAILURES` / `LOGIN_LOCK_SECONDS` / `IP_MAX_FAILURES` / `REGISTER_MAX_PER_HOUR` 调整。
2. `/auth/login`：先查锁定，锁定中返回 429 + `Retry-After`；密码错误记录失败，最后一次失败直接 429；成功后只清用户名计数，不清 IP 计数（防止拿正常账号洗白撞库 IP）；日志记录失败用户名与 IP，不记录密码。
3. `/auth/register`：顺序为「注册开关 → 注册配额 → 邀请码 → 建号」，猜邀请码同样消耗配额；新增公开接口 `GET /auth/config` 返回 `{allow_register, invite_required}`。
4. 默认管理员：去掉硬编码口令。未配置 `ADMIN_PASSWORD`（环境变量或 `config/agent.yml` 的 `admin_password`）时随机生成口令并只在启动日志打印一次；已存在账号仍不覆盖既有密码。
5. 登录页：启动时读取 `/auth/config`；关闭注册时隐藏注册入口并提示「当前未开放注册，请联系管理员开通账号」；需要邀请码时注册表单显示邀请码输入框。
6. 测试：新增 `tests/test_auth_guard.py`（21 条：阈值锁定、倒计时与解锁、窗口过期、锁定不延长、成功清零、并发计数、内存上限、滑动窗口限流、邀请码匹配、注册策略、默认管理员随机口令且不覆盖既有密码）；全量 `pytest tests/ -q` → 142 passed, 1 skipped；`npm run build` 通过。
7. 真实服务端到端（临时参数 `LOGIN_MAX_FAILURES=3`、`LOGIN_LOCK_SECONDS=2`、`REGISTER_MAX_PER_HOUR=3`、`REGISTER_INVITE_CODE=invite-777`）：`/auth/config` 正确；缺/错邀请码 403；正确邀请码 200；第 4 次注册 429 且带 `Retry-After=3600`；错误密码 3 次进入 429；锁定到期后正确密码 200；成功后再次错误回到 401；`ALLOW_REGISTRATION=0` 时 `/auth/config` 返回 false 且注册 403。
8. 注意：已有数据库中若管理员仍是旧默认口令，代码不会自动修改，需登录后在后台改密，或由管理员重置。


## 十五、对话接口入参限制

问题：`POST /chat` 的 `query` 与 `uploaded_files` 均无长度/数量上限，超长提问或超大上传文本会直接进入模型上下文与数据库，超大 JSON 也会在解析阶段占用大量内存。

调整：
1. 新增 `utils/chat_limits.py`（上限集中配置，可用环境变量覆盖）：单条提问 4000 字（`CHAT_MAX_QUERY_CHARS`）、单次最多 5 个文件（`CHAT_MAX_FILES`）、单个文件解析文本 50000 字（`CHAT_MAX_FILE_CHARS`）、所有文件合计 160000 字（`CHAT_MAX_TOTAL_FILE_CHARS`，单个解析器最多产出约 30000 字 × 5 并留出截断提示余量）、请求体硬上限 2MB（`CHAT_MAX_BODY_BYTES`）。
2. `validate_chat_payload()`：校验提问长度（先 strip 再计长度）；`uploaded_files` 逐项校验必须是对象、文件名/类型/路径/内容必须是字符串且不超长，只保留白名单字段（`name/file_type/content/full_content/relative_path/is_image`），丢弃客户端附带的任意其它字段；超限抛 `ChatRequestError`，`/chat` 转成 400 并返回中文原因。
3. 新增 `utils/body_limit.py::BodySizeLimitMiddleware`（纯 ASGI）：非上传接口在进入 Pydantic 前限制请求体大小。有 `Content-Length` 且超限直接 413 不读包；分块传输边收边计数，超限在中间件内直接 413（不能靠抛异常打断内层读包，否则 FastAPI 会吞成 400 "There was an error parsing the body"），未超限则缓冲后原样重放给内层。`/upload` 与 `/admin/kb/documents` 豁免，由各自上传逻辑限制。CORS 注册在其后，保证 413 也带跨域头。
4. `main.py`：`/chat` 入口先做入参校验与清洗，后续逻辑统一使用清洗后的 `uploaded_files`；`/upload` 对解析文本兜底截断到 `MAX_FILE_CHARS`（提示文字计入上限），避免上传成功却在发消息时被拒；新增 `RequestValidationError` 处理器，把 Pydantic 原始 422 的数组 detail 收敛成一句中文字符串，前端所有接口都能直接 `data.detail` 展示。
5. 前端：`ChatView.vue` 输入框加 `maxlength=4000` 与字数计数（达到上限变红），上传超过 5 个文件时提前 toast 提示，发送前再做一次长度/数量校验；`api.js` 增加 `errorMessage()` 统一兼容 detail 为字符串或数组两种形态。
6. 测试：新增 `tests/test_chat_limits.py`（20 条，覆盖提问边界/空白裁剪、文件数量、字段类型与白名单清洗、单文件与合计长度、中间件声明长度/分块超限/重放/非法 Content-Length/豁免前缀/非 HTTP scope）；全量 `pytest tests/ -q` → 161 passed, 1 skipped；`npm run build` 通过。
7. 真实服务端到端（临时注册用户，测后已删除，无残留会话）：4001 字提问 400、4000 字通过校验（带不存在 session_id 停在 404 证明不进模型）、6 个文件 400、单文件 50001 字 400（提示含文件名）、5 个文件合计 160000 字通过 / 165000 字 400、`query` 类型错误 422 且 detail 为可读中文、声明长度 2.1MB 与分块传输 2.1MB 均 413、带 1.5MB 未知字段的请求清洗后通过。
8. 说明：本次只限制对话入参与请求体大小；模型调用配额/并发上限仍未做（见评审清单 P0 剩余项）。

## 十一、行程提醒 / 路径规划 / 周边搜索（2026-12-31，第一批体验增强）

**行程可行性检查**（`utils/itinerary_check.py`，纯规则不调外部接口）：
- 接口：`GET /itineraries/{id}/check`（需登录且本人）、`GET /share/itinerary/{token}/check`（免登录）。返回 `{ok, summary, warnings:[{code, level, day, title, message}]}`，`level=warn` 为确定冲突/风险，`info` 为提醒，`day=0` 表示整体。
- 规则：闭馆日冲突（按 `day.date` 推星期，命中周一闭馆的柳州博物馆/柳侯祠/工业博物馆/白莲洞/奇石馆/成团会议旧址/武工队旧址，科技馆周一、周二闭馆）；未写日期但含闭馆场馆给 `info` 提醒；一天总安排 ≥7 或游览点（景点/体验）≥4 提醒「行程偏满」；上午到下午都有带时间安排但 11:00–14:30 无美食/午餐项提醒「午餐空缺」；三江/融水/融安/鹿寨远郊景点与 ≥2 项其他安排同天提醒「远郊混排」。
- **闭馆表 `CLOSURE_RULES`、远郊表 `FAR_RULES` 是规则源，知识库闭馆/距离变化要同步改这里并更新 `tests/test_itinerary_check.py`**（21 条）。卡片在列表视图顶部渲染提醒条（编辑态隐藏），保存后随 `updatedAt` 变化重拉。

**路径规划与用时**（`utils/itinerary_route.py`）：
- 接口：`GET /itineraries/{id}/routes`、`GET /share/itinerary/{token}/routes`。按天对**相邻已定位地点**调用高德方向接口：直线 ≤1.2km 先步行，否则驾车；步行规划失败退回驾车再试。返回 `segments[{fromIdx, toIdx, from, to, mode, modeLabel, distance(米), duration(秒), polyline, straightDistance}]` 与每天 `totalDistance/totalDuration/failed`。
- 缓存：聊天库 `route_cache` 表，键 `v1:mode:起点坐标->终点坐标`；成功 30 天过期、失败写 fail 缓存 1 天；接口异常不写成功缓存。折线合并 `steps[].polyline` 后去重、等距抽稀到 ≤80 点。高德调用复用 `itinerary_geo._paced_call` 的全局 QPS 节流（与地点解析串行，同一把锁）。
- 前端：`ItineraryCard.vue` 在相邻条目间显示「步行约 6 分钟 · 450 米」类路段行、每天底部显示「当天路程约 X 公里 · 驾车约 Y」，`ItineraryMap.vue` / `ItineraryPanMap.vue` 接收 `routes`（按天索引）优先画真实道路折线，缺路段退回两点直线；routes 晚于地图到达时 `ItineraryMap` 监听 `props.routes` 重绘。单测 `tests/test_itinerary_route.py`（15 条）。

**周边/酒店锚点**（`agent/tools/agent_tools.py::search_nearby`）：
- 入参 `keyword`（品类）、`anchor`（具体地点全名，经 `utils.itinerary_geo.resolve_place` 解析坐标）、`radius`（200–5000，默认 1000）；调用高德 `/v3/place/around`，`_fmt_poi` 增加「距离约 X」字段。`anchor` 必须具体，禁止「酒店/附近」泛指；定位不到/未配置/无结果/异常均有明确话术。
- 已挂到 tour / food / itinerary 三个子智能体；三份提示词补充工具说明，itinerary 提示词新增「酒店锚点」写法：先 `search_nearby(品类, 酒店全名)` 取真实店名再写入 title。单测 `tests/test_search_nearby.py`（7 条）。

回归：`pytest tests/test_itinerary_check.py tests/test_itinerary_route.py tests/test_search_nearby.py -v`；改卡片/地图后 `npm run build` 并实测打卡/地图折线。当前全量 215 passed, 1 skipped。

## 十六、第二批体验增强：客观信息表 / 季节推荐 / 反馈转任务 / 偏好记忆 / 预算单（2026-12-31）

**1. 结构化客观信息表**
- 数据：`data/attractions.json`（44 条，顶层 `updated_at/source_note/items`）；每条 `id,name,aliases,category,district,ticket{type,text,min,max},open_hours,closed_days,booking,phone,address,source,note`。`closed_days` 用 0=周一…6=周日，空数组=全年无固定闭馆。
- 逻辑：`utils/attractions.py`（mtime 缓存后整表重载，无需重启）。`find_attraction` 依次精确名/别名 → 去场所后缀 → 最长包含匹配；`ticket_price(name)` 返回 `(min,max)`，`type=unknown` 返回 None；`close_text` 生成「每周末…闭馆」或「全年开放（无固定闭馆日）」；所有输出带「数据截至 YYYY-MM-DD · 来源：xxx；以官方当日公告为准」。
- 接口：`GET /attractions?q=`（需登录，返回 `{meta:{updatedAt,sourceNote,count}, total, items}`）。
- 工具：`lookup_attraction(name)`（未收录时给相近条目并提示改用 `rag_summarize`/`search_places`）。已挂到 tour、itinerary；口头口径：门票/开放/闭馆/预约以它为准，实时营业/评分/人均以 `search_places` 为准。
- 更新方式：改 `data/attractions.json` 后重启或等 mtime 变化自动生效；`python -m utils.attractions` 可自检并打印覆盖率（缺电话/缺开放时间/票价待确认/按周闭馆）。

**2. 季节推荐**
- 数据：`config/season_calendar.yml`（13 条：洋紫荆花季、春节民俗、三月三、春茶、柳江水上狂欢节、多耶节、奇石节、融水芦笙斗马节、融安金桔、凤凰河温泉、克里湾水乐园、百朋荷花、丹洲沙田柚）；`MM-DD` 每年重复（可跨年，如 11-01~02-20 在 1 月仍判定进行中），`YYYY-MM-DD` 仅当年有效；`approximate: true` 输出「大致时段，以当年公告为准」。
- 逻辑：`utils/season.py`（mtime 缓存）。`get_season(on, days=30)` 返回 `{date,weekday,season,seasonTip,days,active[{...,daysLeft}],upcoming[{...,startsIn}],updatedAt}`；`render_text` 给工具输出。节日具体日期需按当年官方公告，不硬编。
- 接口：`GET /season?date=YYYY-MM-DD&days=30`（需登录；date 缺省今天，格式错 400）。
- 工具：`get_season_guide()`，已挂 tour / food / itinerary。
- 前端：`ChatView.vue` 欢迎区下方「当季看点」条（`seasonApi.get()` 取 active+upcoming 前 4 条，无数据时整条隐藏），点击发送「XX是什么？最近去柳州合适吗？」。

**3. 反馈转内容补充任务**
- 存储：`kb_tasks` 表（`task_key` 唯一 = 归一化代表提问前 32 字）。字段含 source(gap/feedback/mixed)、status(open/claimed/done/dropped)、priority(high/normal)、count、examples、reasons、suggested_source、assignee、note、last_seen。
- 逻辑：`utils/kb_tasks.py`。`generate_tasks(days)` 合并 `chat_history.get_query_analytics().gaps` 与 `get_feedback_analytics().candidates/negative_clusters`，幂等更新（计数取大、示例/原因合并、优先级只升不降、已完成/已忽略不改状态）；高优先级 = count≥3 或 strict≥2 或原因含「信息有误/信息过时/资料里没有答案」。状态流转：`claim`（done/dropped 不可领取，400）→ `complete(note)` / `reopen` / `drop` / `delete`。
- 接口（全部仅管理员）：`GET /admin/kb-tasks?status=&q=`、`POST /admin/kb-tasks/generate?days=30`、`POST /admin/kb-tasks/{id}/claim`、`.../complete`、`.../reopen`、`.../drop`、`DELETE /admin/kb-tasks/{id}`。
- 前端：`AdminView.vue` 新增「资料任务」页签：状态统计卡（全部/待处理/进行中/已完成/已忽略，点击即筛选）、关键词搜索、天数选择与「生成任务」、任务卡（来源/状态/优先级标签、次数、原提问、同类问法、点踩原因、建议、负责人/备注、时间）与操作按钮（领取/完成(备注)/改备注/重开/忽略/删除）。

**4. 偏好记忆**
- 存储：`user_preferences(user_id,pref_key,pref_value,updated_at)`；白名单 7 项 `companions/budget/diet/interests/pace/departure/notes`（`utils/preferences.py`），值清洗换行、截断 120 字，空串删除，未知键 400。
- 接口：`GET /preferences`、`PUT /preferences {values:{...}}`（合并保存）、`DELETE /preferences`（清空）；`DELETE /admin/users/{id}` 同步清理该用户偏好。
- 对话注入：`/chat` 开头 `preferences.format_for_prompt(user_id)` 生成「【用户长期偏好】…括号说明非本轮所说，冲突以本轮为准」文本，经 `execute_stream(..., user_context=...)` 作为首条 system 消息置前（不落库、不进历史）。
- 用户上下文：`utils/user_context.py` 的 `current_user_id` ContextVar，在 `/chat` 生成器内 set、`finally` reset，供工具读取。
- 工具：`remember_preference(key,value)`（无上下文返回无法识别身份；非法 key 返回可用列表），已挂 tour / food / itinerary。
- 前端：「我的偏好」弹窗 `PreferencesPanel.vue`（ChatView 侧边栏按钮打开；只提交变更字段，可一键清空并二次确认）。

**5. 预算单**
- 逻辑：`utils/itinerary_budget.py::build_budget(itinerary, people=1, level='comfort')`，纯计算。构成：门票/体验（条目 `cost` 优先 → `attractions.ticket_price` 区间中值 → 无票价列 `pending`）；餐饮（每天 max(当日餐饮条目人均合计, 90 元/人/天)）；住宿（`days-1` 晚、`ceil(people/2)` 间；住宿条目自带价优先，否则档位价：经济 150 / 舒适 300 / 品质 550 元/间/晚）；市内交通（每天 max(25 元/人/天, 当日交通条目合计)）。返回 `{people,days,nights,rooms,level,categories[{key,label,items,subtotal}],total,perPerson,assumptions[],generatedAt}`，`total == sum(subtotal)`。人数 1–20、档位不在枚举时 400。
- 接口：`GET /itineraries/{id}/budget?people=&level=`（仅本人）、`GET /share/itinerary/{token}/budget?...`（免登录）。
- 前端：`ItineraryCard.vue` 贴士下方「预算估算」区块（人数 1–8、住宿三档切换、四类小计、`<details>` 明细与口径），分享页走 shareBudget；打印/导出 HTML 含预算段。

**数据/代理注意**
- 新增接口前缀 `/season`、`/attractions`、`/preferences` 必须保留在 `frontend/vite.config.js` 的 proxy 里，否则开发态 5173 会被 SPA fallback 成 index.html。
- `tests/test_context_injection.py` 覆盖：偏好以 system 置前、无偏好不注入、`remember_preference` 无上下文/正常写入/非法 key、`lookup_attraction` 与 `get_season_guide` 口径。

回归：`pytest tests/test_attractions.py tests/test_season.py tests/test_preferences.py tests/test_itinerary_budget.py tests/test_kb_tasks.py tests/test_context_injection.py -v`；`cd frontend && npm run build`。当前全量 **279 passed, 1 skipped**。

**已修缺陷（remember_preference 读不到用户身份）**
- 现象：对话里说「记住我不吃香菜」，工具返回「当前无法识别用户身份，偏好未保存」。
- 根因：`/chat` 的流式生成器由 `utils/stream_guard.iter_with_watchdog` 放到新线程消费，`threading.Thread` 默认不继承调用方的 `ContextVar`；`main.py` 在 HTTP 线程里 `current_user_id.set(...)` 后，工具在 worker 线程 `get()` 得到 None。
- 修复：① `execute_stream(..., user_id=None)` 在生成器内部自己 set/reset `current_user_id`（与工具执行同线程），`main.py` 改为传 `user_id=user["id"]` 并删掉外层 set/reset；② `iter_with_watchdog` 启动线程前 `contextvars.copy_context()` 并用 `ctx.run(worker)`，保证其他 ContextVar 也能跨线程继承。
- 回归：`tests/test_context_injection.py` 新增 4 条（看门狗线程继承上下文、execute_stream 内工具写入偏好、看门狗+execute_stream 完整链路写入偏好、无 user_id 时不泄漏）；全量 279 passed, 1 skipped；8000 已重启。

**消息复制/选中增强（ChatView.vue）**
- 现象反馈：用户发出的消息不能选中复制。无头 Chromium（桌面/移动视口、5173 与 8000、刷新后）实测均可拖选且 computed `user-select: auto`，判断为个别浏览器/内嵌 webview 环境或缺少复制入口。
- 改动：① 聊天气泡显式声明 `user-select: text`（含 `.plain` / `.md` / `.process-body`）；② 每条用户消息下方新增「复制」按钮（点击后 1.6s 显示「已复制」），助手消息操作行也加「复制」；③ `copyText` 优先 Clipboard API，非安全上下文退回 textarea + execCommand，仍失败弹窗给全文。
- 验证：`npm run build` 重出 dist；Playwright 实测点击后按钮变「已复制」且剪贴板内容为原消息，拖选仍正常；临时账号已清理，全量测试不受影响（前端改动无单测）。
