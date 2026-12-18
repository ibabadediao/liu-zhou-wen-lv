# 柳州文旅智能体 · 项目交接文档

> 更新日期：2026-10-26
> 项目路径：`E:\学习资料\AI柳州文旅Agent`
> 源项目（参考）：`e:\学习资料\AI大模型RAG智能体开发_Agent`（扫地机器人智能客服，gitee: wei-shengyou/agent-sweep-bot）
> 领域资料：`E:\学习资料\柳州agent项目资料`（24 个 txt 已复制到本项目 `data\`；另有 `参考资料_PDF\` 4 个政府规划 PDF 未入库）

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
| `data\` | 24 个 txt | 01_城市概况 ~ 24_文化，与源资料逐字一致 |
| 已删除 | — | `agent/react_agent.py`（遗留坏代码）、`prompts/main_prompt.txt`、`prompts/report_prompt.txt` |

**验证结果**：9 个 py 文件 AST 语法通过；4 个 YAML 可解析；6 个提示词文件齐套；data 下 24 个 txt 在位；全项目无"扫地机器人/客服/旧 Mock 工具"残留引用。

## 三、待办：需在本机终端执行（代码无待办）

```powershell
cd E:\学习资料\AI柳州文旅Agent
pip install -r requirements.txt

# 1. 重建知识库（24 txt 向量化，必须先做，需 DASHSCOPE_API_KEY）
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
- 检索评测：`python tests/eval_rag.py --show-fail`（40 条 golden set，对比纯向量与混合检索的 hit@k / recall@k / MRR）。**改切分、改 embedding、改检索参数后务必跑一次**。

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
9. **改 RAG 相关代码后跑评测**：`python tests/eval_rag.py --show-fail`，确认 hit@k / MRR 不退化。当前基线（40 条）：混合检索 hit@4=100%、MRR=0.969。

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
| `GET /itineraries/{id}` | 需登录且为本人 | 卡片详情；不存在与非本人统一 404 |
| `PATCH /itineraries/{id}` | 需登录且为本人 | 保存手工修改（标题 / 天 / 单条安排 / 贴士），分享令牌不变 |
| `GET /share/itinerary/{token}` | 免登录 | 分享页，只返回 `title/days/tips/createdAt` |

约定：

1. **结构校验在服务端重做一遍**（`utils/itinerary_schema.py`）：天数按顺序重编号、空标题占位行丢弃、字段按白名单截断、日期必须 `YYYY-MM-DD`、全部天没有安排时拒绝保存。前端 `maxlength` 只算体验，不能当校验。
2. **分享令牌不随编辑变化**：用户改完行程后，之前发出去的链接必须仍指向同一份（已更新的）数据。
3. **`updatedAt != createdAt` 即"用户改过"**，卡片标题下显示"已编辑"。
4. 分享页只读：`ItineraryCard` 的 `editable` 只在本人会话里传 `true`，编辑动作依赖登录态。
5. 改卡片或编辑链路后回归：`pytest tests/test_itinerary_update.py -v`（结构校验 + 归属校验 + 历史恢复），前端 `npm run build`。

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



