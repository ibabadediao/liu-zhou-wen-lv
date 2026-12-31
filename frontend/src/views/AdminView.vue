<template>
  <div class="admin-shell">
    <header class="topbar">
      <button class="back" @click="router.push('/chat')">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M15 18l-6-6 6-6" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        返回对话
      </button>
      <div class="top-title">
        <h1>管理后台</h1>
        <span class="count">{{ headerCount }}</span>
      </div>
      <div class="tabs">
        <button :class="{ active: tab === 'kb' }" @click="openTab('kb')">知识库</button>
        <button :class="{ active: tab === 'users' }" @click="openTab('users')">用户管理</button>
        <button :class="{ active: tab === 'stats' }" @click="openTab('stats')">数据看板</button>
        <button :class="{ active: tab === 'tasks' }" @click="openTab('tasks')">资料任务</button>
        <button :class="{ active: tab === 'settings' }" @click="openTab('settings')">系统配置</button>
      </div>
      <ThemeToggle class="top-theme" />
    </header>

    <main class="content">
      <template v-if="tab === 'kb'">
        <section class="upload-card">
        <div class="upload-head">
          <div>
            <h2>新增文档</h2>
            <p>上传 txt / pdf，保存后自动切分并向量化入库，AI 回答即可检索到。</p>
          </div>
          <input
            ref="fileInput"
            type="file"
            hidden
            accept=".txt,.pdf"
            @change="onPickFile"
          />
          <button class="upload-btn" :disabled="uploading" @click="$refs.fileInput.click()">
            <span v-if="!uploading">选择文件上传</span>
            <span v-else class="mini-spinner"></span>
          </button>
        </div>
        <p v-if="picked" class="picked">已选择：{{ picked.name }}（{{ formatSize(picked.size) }}）</p>
      </section>

      <section class="list-card">
        <div class="list-head">
          <div>
            <h2>知识库文档</h2>
            <span class="hint">删除会同时移除源文件与向量数据</span>
          </div>
          <button
            class="batch-btn"
            :disabled="pendingCount === 0 || batchBusy"
            @click="ingestAllPending"
          >
            <span v-if="!batchBusy">批量入库{{ pendingCount ? `（${pendingCount}）` : '' }}</span>
            <span v-else class="mini-spinner dark"></span>
          </button>
        </div>

        <div class="toolbar">
          <input v-model.trim="keyword" class="search" placeholder="搜索文档名" />
          <select v-model="typeFilter" class="type-select">
            <option value="all">全部类型</option>
            <option v-for="t in docTypes" :key="t" :value="t">{{ t.toUpperCase() }}</option>
          </select>
          <button
            class="batch-btn"
            :disabled="rebuildBusy || documents.length === 0"
            title="按当前源文件重新切分入库全部文档"
            @click="reingestAll"
          >
            <span v-if="!rebuildBusy">全部重建</span>
            <span v-else class="mini-spinner dark"></span>
          </button>
        </div>

        <div v-if="loading" class="empty">加载中…</div>
        <div v-else-if="documents.length === 0" class="empty">知识库为空，先上传一个文档吧</div>
        <div v-else-if="filteredDocuments.length === 0" class="empty">没有匹配的文档</div>

        <ul v-else class="doc-list">
          <li v-for="d in filteredDocuments" :key="d.name" class="doc-item">
            <div class="doc-icon" :class="d.type">{{ d.type.toUpperCase() }}</div>
            <div class="doc-meta">
              <strong class="doc-name" :title="d.name">{{ d.name }}</strong>
              <span class="doc-sub">
                {{ formatSize(d.size) }} · 修改于 {{ d.updated_at }}
                <template v-if="d.ingested"> · {{ d.chunks }} 个文本块</template>
                <template v-else> · 未入库</template>
              </span>
            </div>
            <span class="badge" :class="{ ok: d.ingested }">
              {{ d.ingested ? '已入库' : '未入库' }}
            </span>
            <button
              class="re"
              :disabled="busyName === d.name"
              :title="d.ingested ? '重新入库' : '入库'"
              @click="reingest(d)"
            >
              <span v-if="busyName === d.name" class="mini-spinner dark"></span>
              <svg v-else viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M20 11a8 8 0 1 0-2.3 6" stroke-linecap="round" />
                <path d="M20 5v6h-6" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
            <button class="del" @click="removeDoc(d)" title="删除文档">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 7h16M9 7V5h6v2M7 7l1 13h8l1-13" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </li>
        </ul>
      </section>
      </template>

      <template v-else-if="tab === 'users'">
        <section class="upload-card">
          <div class="upload-head">
            <div>
              <h2>新建用户</h2>
              <p>用户名 3-32 位，密码 6-64 位；勾选管理员后该账号可进入本后台。</p>
            </div>
          </div>
          <form class="create-form" @submit.prevent="createUser">
            <input v-model.trim="newUser.username" placeholder="用户名" autocomplete="off" />
            <input
              v-model="newUser.password"
              type="password"
              placeholder="初始密码"
              autocomplete="new-password"
            />
            <label class="checkbox">
              <input v-model="newUser.isAdmin" type="checkbox" />
              管理员
            </label>
            <button class="upload-btn" type="submit" :disabled="creating">
              <span v-if="!creating">创建</span>
              <span v-else class="mini-spinner"></span>
            </button>
          </form>
        </section>

        <section class="list-card">
          <div class="list-head">
            <div>
              <h2>用户列表</h2>
              <span class="hint">删除用户会同时清空其全部会话记录</span>
            </div>
          </div>

          <div v-if="usersLoading" class="empty">加载中…</div>
          <div v-else-if="users.length === 0" class="empty">暂无用户</div>

          <ul v-else class="doc-list">
            <li v-for="u in users" :key="u.id" class="doc-item user-item">
              <div class="avatar">{{ u.username.slice(0, 1).toUpperCase() }}</div>
              <div class="doc-meta">
                <strong class="doc-name">
                  {{ u.username }}
                  <span v-if="u.id === currentUserId" class="me">（我）</span>
                </strong>
                <span class="doc-sub">注册于 {{ u.created_at }}</span>
              </div>
              <span class="badge" :class="{ ok: u.is_admin }">
                {{ u.is_admin ? '管理员' : '普通用户' }}
              </span>
              <button class="text-btn" @click="openHistory(u)">问答记录</button>
              <button class="text-btn" @click="resetPassword(u)">重置密码</button>
              <button
                class="text-btn"
                :disabled="u.id === currentUserId"
                @click="toggleAdmin(u)"
              >
                {{ u.is_admin ? '取消管理员' : '设为管理员' }}
              </button>
              <button
                class="del"
                :disabled="u.id === currentUserId"
                @click="removeUser(u)"
                title="删除用户"
              >
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="M4 7h16M9 7V5h6v2M7 7l1 13h8l1-13" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </button>
            </li>
          </ul>
        </section>
      </template>

      <template v-else-if="tab === 'stats'">
        <section class="list-card">
          <div class="list-head">
            <div>
              <h2>运营概览</h2>
              <span class="hint">仅统计有归属用户的会话与消息，不含本地调试数据</span>
            </div>
            <button class="batch-btn" :disabled="statsLoading" @click="loadStats">
              <span v-if="!statsLoading">刷新</span>
              <span v-else class="mini-spinner dark"></span>
            </button>
          </div>

          <div v-if="statsLoading && !stats" class="empty">加载中…</div>

          <template v-else-if="stats">
            <div class="stat-grid">
              <div class="stat-card">
                <span class="stat-value">{{ stats.users.total }}</span>
                <span class="stat-label">用户总数</span>
                <span class="stat-sub">管理员 {{ stats.users.admins }} 人</span>
              </div>
              <div class="stat-card">
                <span class="stat-value">{{ stats.chat.active_users }}</span>
                <span class="stat-label">活跃用户</span>
                <span class="stat-sub">有过会话的用户</span>
              </div>
              <div class="stat-card">
                <span class="stat-value">{{ stats.chat.total_sessions }}</span>
                <span class="stat-label">会话总数</span>
                <span class="stat-sub">全部历史累计</span>
              </div>
              <div class="stat-card">
                <span class="stat-value">{{ stats.chat.total_messages }}</span>
                <span class="stat-label">消息总数</span>
                <span class="stat-sub">含用户与 AI 消息</span>
              </div>
              <div class="stat-card">
                <span class="stat-value">{{ stats.kb.documents }}</span>
                <span class="stat-label">知识库文档</span>
                <span class="stat-sub">已入库 {{ stats.kb.ingested }} 篇</span>
              </div>
              <div class="stat-card">
                <span class="stat-value">{{ stats.kb.chunks }}</span>
                <span class="stat-label">文本块总数</span>
                <span class="stat-sub" :class="{ warn: stats.kb.pending > 0 }">
                  {{ stats.kb.pending > 0 ? `${stats.kb.pending} 篇未入库` : '全部已入库' }}
                </span>
              </div>
            </div>

            <div class="chart-head">
              <h3>近 7 天</h3>
              <div class="legend">
                <span class="legend-item"><i class="dot msg"></i>消息</span>
                <span class="legend-item"><i class="dot ses"></i>会话</span>
              </div>
            </div>
            <div class="chart">
              <div v-for="d in stats.chat.daily" :key="d.date" class="bar-col">
                <div class="bar-pair">
                  <div
                    class="bar msg"
                    :style="{ height: barHeight(d.messages) }"
                    :title="`${d.date} 消息 ${d.messages}`"
                  ></div>
                  <div
                    class="bar ses"
                    :style="{ height: barHeight(d.sessions) }"
                    :title="`${d.date} 会话 ${d.sessions}`"
                  ></div>
                </div>
                <span class="bar-date">{{ d.date.slice(5) }}</span>
              </div>
            </div>
          </template>
        </section>

        <section class="list-card">
          <div class="list-head">
            <div>
              <h2>问询分析</h2>
              <span class="hint">
                高频问题看用户真正关心什么；资料缺口是「用户问了、知识库里查不到」的问题
              </span>
            </div>
            <div class="an-tools">
              <div class="range-tabs">
                <button
                  v-for="r in RANGES"
                  :key="r.days"
                  :class="{ active: anDays === r.days }"
                  @click="setRange(r.days)"
                >
                  {{ r.label }}
                </button>
              </div>
              <button class="batch-btn" :disabled="anLoading" @click="loadAnalytics">
                <span v-if="!anLoading">刷新</span>
                <span v-else class="mini-spinner dark"></span>
              </button>
            </div>
          </div>

          <div v-if="anLoading && !an" class="empty">加载中…</div>

          <template v-else-if="an">
            <div class="stat-grid an-kpi">
              <div class="stat-card">
                <span class="stat-value">{{ an.total }}</span>
                <span class="stat-label">提问总数</span>
                <span class="stat-sub">{{ an.since }} 起</span>
              </div>
              <div class="stat-card">
                <span class="stat-value" :class="{ warn: an.gap_total > 0 }">{{ an.gap_total }}</span>
                <span class="stat-label">资料缺口</span>
                <span class="stat-sub">
                  占 {{ pct(an.gap_rate) }} · 确定 {{ an.gap_strict }} / 疑似 {{ an.gap_suspect }}
                </span>
              </div>
              <div class="stat-card">
                <span class="stat-value">{{ fmtLatency(an.avg_latency_ms) }}</span>
                <span class="stat-label">平均响应</span>
                <span class="stat-sub">提问到回答完成</span>
              </div>
              <div class="stat-card">
                <span class="stat-value">{{ an.classified }}</span>
                <span class="stat-label">已识别意图</span>
                <span class="stat-sub">其余为升级前回填</span>
              </div>
            </div>

            <div class="chart-head">
              <h3>意图分布</h3>
            </div>
            <div v-if="!an.intents.length" class="empty">还没有提问数据</div>
            <div v-else class="intent-list">
              <div v-for="it in an.intents" :key="it.intent" class="intent-row">
                <span class="intent-name">{{ INTENT_LABEL[it.intent] || it.intent }}</span>
                <div class="intent-bar">
                  <i :style="{ width: intentWidth(it.count) }"></i>
                </div>
                <span class="intent-count">{{ it.count }}</span>
                <span v-if="it.gap_count" class="intent-gap">缺 {{ it.gap_count }}</span>
              </div>
            </div>

            <div class="an-grid">
              <div class="an-block">
                <h3>高频问题 <span class="hint-inline">相似问法已合并</span></h3>
                <div v-if="!an.top_questions.length" class="empty">暂无数据</div>
                <table v-else class="an-table">
                  <thead>
                    <tr>
                      <th>问题</th>
                      <th class="num">次数</th>
                      <th class="num">无资料</th>
                      <th>最近</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="q in an.top_questions" :key="q.question">
                      <td>
                        <div class="q-text">{{ q.question }}</div>
                        <div v-if="q.examples.length" class="q-sub">
                          同类：{{ q.examples.join(' / ') }}
                        </div>
                      </td>
                      <td class="num">{{ q.count }}</td>
                      <td class="num" :class="{ warn: q.gap_count > 0 }">
                        {{ q.gap_count || '—' }}
                      </td>
                      <td class="dim">{{ shortTime(q.last_seen) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="an-block">
                <h3>
                  资料缺口
                  <span class="hint-inline">按「涉及话题」补对应资料最见效</span>
                </h3>
                <div v-if="!an.gaps.length" class="empty">
                  最近 {{ an.days }} 天没有检索落空的提问，知识库覆盖不错
                </div>
                <template v-else>
                  <table class="an-table">
                    <thead>
                      <tr>
                        <th>用户问了什么</th>
                        <th class="num">次数</th>
                        <th>涉及话题</th>
                        <th>最近</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="g in an.gaps" :key="g.question">
                        <td>
                          <div class="q-text">{{ g.question }}</div>
                          <div v-if="g.examples.length" class="q-sub">
                            同类：{{ g.examples.join(' / ') }}
                          </div>
                          <div v-if="g.strict_count" class="q-sub">
                            其中 {{ g.strict_count }} 次检索完全落空
                          </div>
                        </td>
                        <td class="num">{{ g.count }}</td>
                        <td>
                          <span v-for="k in g.topics" :key="k" class="kw">{{ k }}</span>
                          <span v-if="!g.topics.length" class="dim">—</span>
                        </td>
                        <td class="dim">{{ shortTime(g.last_seen) }}</td>
                      </tr>
                    </tbody>
                  </table>
                  <button class="batch-btn an-copy" @click="copyGaps">复制缺口清单</button>
                </template>
              </div>
            </div>

            <!-- 答案反馈: 用户亲手指认的"答得不好", 比系统推断的缺口更可信 -->
            <section class="fb-section">
              <div class="chart-head">
                <h3>答案反馈 <span class="hint-inline">用户在回答下方点的赞/踩</span></h3>
                <button
                  v-if="fb && fb.candidates.length"
                  class="batch-btn"
                  @click="copyFeedbackCandidates"
                >导出评测集候选</button>
              </div>

              <div v-if="!fb || !fb.rated" class="empty">
                最近 {{ an.days }} 天还没有收到反馈。用户在每条回答下方点「有用 / 没帮助」后会汇总到这里。
              </div>
              <template v-else>
                <div class="stat-grid an-kpi">
                  <div class="stat-card">
                    <span class="stat-value">{{ fb.rated }}</span>
                    <span class="stat-label">收到反馈</span>
                    <span class="stat-sub">共 {{ fb.total }} 条记录</span>
                  </div>
                  <div class="stat-card">
                    <span class="stat-value">{{ pct(fb.helpful_rate) }}</span>
                    <span class="stat-label">好评率</span>
                    <span class="stat-sub">有用 {{ fb.up }} / 没帮助 {{ fb.down }}</span>
                  </div>
                  <div class="stat-card">
                    <span class="stat-value" :class="{ warn: fb.down > 0 }">{{ fb.down }}</span>
                    <span class="stat-label">点踩</span>
                    <span class="stat-sub">其中 {{ fb.silent_down }} 条未选原因</span>
                  </div>
                  <div class="stat-card">
                    <span class="stat-value">{{ fb.candidates.length }}</span>
                    <span class="stat-label">评测集候选</span>
                    <span class="stat-sub">去重后的待补样本</span>
                  </div>
                </div>

                <div class="an-grid">
                  <div class="an-block">
                    <h3>点踩原因</h3>
                    <div v-if="!fb.reason_counts.length" class="empty">
                      还没有人选原因，只有裸踩
                    </div>
                    <div v-else class="intent-list">
                      <div v-for="r in fb.reason_counts" :key="r.code" class="intent-row">
                        <span class="intent-name">{{ r.label }}</span>
                        <div class="intent-bar">
                          <i :style="{ width: reasonWidth(r.count) }"></i>
                        </div>
                        <span class="intent-count">{{ r.count }}</span>
                      </div>
                    </div>
                  </div>

                  <div class="an-block">
                    <h3>
                      被踩最多的问题
                      <span class="hint-inline">相似问法已合并</span>
                    </h3>
                    <div v-if="!fb.negative_clusters.length" class="empty">暂无</div>
                    <table v-else class="an-table">
                      <thead>
                        <tr>
                          <th>问题</th>
                          <th class="num">次数</th>
                          <th>涉及话题</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="g in fb.negative_clusters" :key="g.question">
                          <td>
                            <div class="q-text">{{ g.question }}</div>
                            <div v-if="g.examples.length" class="q-sub">
                              同类：{{ g.examples.join(' / ') }}
                            </div>
                          </td>
                          <td class="num warn">{{ g.count }}</td>
                          <td>
                            <span v-for="k in g.topics" :key="k" class="kw">{{ k }}</span>
                            <span v-if="!g.topics.length" class="dim">—</span>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </template>
            </section>
          </template>
        </section>
      </template>

      <template v-else-if="tab === 'settings'">
        <section class="list-card">
          <div class="list-head">
            <div>
              <h2>基本参数</h2>
              <span class="hint">{{ settings ? settings.restart_hint : '远程配置' }}</span>
            </div>
            <button class="batch-btn" :disabled="settingsSaving || !settingFields.length" @click="saveSettings">
              <span v-if="!settingsSaving">保存</span>
              <span v-else class="mini-spinner dark"></span>
            </button>
          </div>

          <div v-if="settingsLoading" class="empty">加载中…</div>
          <div v-else class="setting-list">
            <label v-for="f in settingFields" :key="f.key" class="setting-row">
              <span class="setting-label">
                {{ f.label }}
                <span class="setting-key">{{ f.key }}<template v-if="!f.hot"> · 需重启</template></span>
              </span>
              <input
                v-model="f.value"
                :type="f.type === 'int' ? 'number' : 'text'"
                :min="f.min"
                :max="f.max"
                class="setting-input"
              />
            </label>
          </div>
        </section>

        <section class="list-card">
          <div class="list-head">
            <div>
              <h2>提示词</h2>
              <span class="hint">修改后需重启后端生效</span>
            </div>
            <div class="prompt-actions">
              <select v-model="activePromptName" class="type-select" @change="syncPromptDraft">
                <option v-for="p in prompts" :key="p.name" :value="p.name">{{ p.label }}</option>
              </select>
              <button class="batch-btn" :disabled="promptSaving || !activePromptName" @click="savePrompt">
                <span v-if="!promptSaving">保存</span>
                <span v-else class="mini-spinner dark"></span>
              </button>
            </div>
          </div>

          <div v-if="settingsLoading" class="empty">加载中…</div>
          <textarea v-else v-model="promptDraft" class="prompt-area" rows="13"></textarea>
        </section>
      </template>

      <template v-else-if="tab === 'tasks'">
        <section class="list-card">
          <div class="list-head">
            <div>
              <h2>资料补充任务</h2>
              <span class="hint">
                把「资料缺口」和用户点踩问题转成可领取、可完成的任务；完成后到知识库页补文档并补评测题
              </span>
            </div>
            <div class="an-tools">
              <select v-model.number="kbTaskDays" class="type-select" aria-label="统计范围">
                <option :value="7">近 7 天</option>
                <option :value="30">近 30 天</option>
                <option :value="90">近 90 天</option>
              </select>
              <button class="batch-btn" :disabled="kbTaskBusy" @click="generateKbTasks">
                <span v-if="!kbTaskBusy">生成任务</span>
                <span v-else class="mini-spinner dark"></span>
              </button>
            </div>
          </div>

          <div class="task-summary">
            <button
              v-for="s in KB_TASK_STATUSES"
              :key="s.key"
              class="task-stat"
              :class="{ active: kbTaskFilter === s.key }"
              @click="setTaskFilter(s.key)"
            >
              <span class="task-stat-num">
                {{ s.key ? (kbTaskSummary[s.key] || 0) : (kbTaskSummary.total || 0) }}
              </span>
              <span class="task-stat-label">{{ s.label }}</span>
            </button>
          </div>

          <div class="toolbar">
            <input
              v-model="kbTaskKeyword"
              class="search"
              placeholder="搜索任务标题、原提问或主题…"
              @keyup.enter="loadKbTasks"
            />
            <button class="batch-btn" :disabled="kbTaskLoading" @click="loadKbTasks">
              <span v-if="!kbTaskLoading">筛选</span>
              <span v-else class="mini-spinner dark"></span>
            </button>
          </div>

          <div v-if="kbTaskLoading && !kbTasks.length" class="empty">加载中…</div>
          <div v-else-if="!kbTasks.length" class="empty">
            当前筛选下没有任务。点右上角「生成任务」，会把近 {{ kbTaskDays }} 天的资料缺口与点踩问题汇总成待补清单。
          </div>
          <ul v-else class="task-list">
            <li
              v-for="t in kbTasks"
              :key="t.id"
              class="task-item"
              :class="[t.status, t.priority]"
            >
              <div class="task-main">
                <div class="task-top">
                  <span class="task-title">{{ t.title }}</span>
                  <span class="task-badge prio" :class="t.priority">{{ t.priorityLabel }}优先</span>
                  <span class="task-badge src" :class="t.source">{{ t.sourceLabel }}</span>
                  <span class="task-badge status" :class="t.status">{{ t.statusLabel }}</span>
                  <span class="task-count">×{{ t.count }}</span>
                </div>
                <div v-if="t.question && t.question !== t.title" class="task-sub">
                  原提问：{{ t.question }}
                </div>
                <div v-if="t.examples.length" class="task-sub">
                  同类问法：{{ t.examples.join(' / ') }}
                </div>
                <div v-if="t.reasons.length" class="task-sub">
                  点踩原因：{{ t.reasons.join('、') }}
                </div>
                <div v-if="t.suggestedSource" class="task-suggest">建议：{{ t.suggestedSource }}</div>
                <div v-if="t.assignee || t.note" class="task-meta">
                  <span v-if="t.assignee">负责人：{{ t.assignee }}</span>
                  <span v-if="t.note">备注：{{ t.note }}</span>
                </div>
                <div class="task-meta dim">
                  最近出现 {{ shortTime(t.lastSeen) }} · 创建 {{ shortTime(t.createdAt) }}
                </div>
              </div>
              <div class="task-actions">
                <button
                  v-if="t.status === 'open'"
                  class="task-btn"
                  :disabled="kbTaskActing === t.id"
                  @click="claimKbTask(t)"
                >领取</button>
                <button
                  v-if="t.status !== 'done'"
                  class="task-btn primary"
                  :disabled="kbTaskActing === t.id"
                  @click="completeKbTask(t)"
                >完成</button>
                <button
                  v-if="t.status === 'done'"
                  class="task-btn"
                  :disabled="kbTaskActing === t.id"
                  @click="completeKbTask(t)"
                >改备注</button>
                <button
                  v-if="t.status !== 'open'"
                  class="task-btn"
                  :disabled="kbTaskActing === t.id"
                  @click="reopenKbTask(t)"
                >重开</button>
                <button
                  v-if="t.status === 'open' || t.status === 'claimed'"
                  class="task-btn"
                  :disabled="kbTaskActing === t.id"
                  @click="dropKbTask(t)"
                >忽略</button>
                <button
                  class="task-btn danger"
                  :disabled="kbTaskActing === t.id"
                  @click="removeKbTask(t)"
                >删除</button>
              </div>
            </li>
          </ul>
        </section>
      </template>
    </main>

    <transition name="fade">
      <div v-if="historyUser" class="modal-mask" @click.self="closeHistory">
        <div class="modal">
          <header class="modal-head">
            <div>
              <h3>{{ historyUser.username }} 的问答记录</h3>
              <span class="modal-sub">
                {{ activeSession ? activeSession.title : `${sessions.length} 个会话` }}
              </span>
            </div>
            <button class="modal-close" @click="closeHistory" title="关闭">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M6 6l12 12M18 6L6 18" stroke-linecap="round" />
              </svg>
            </button>
          </header>

          <div class="modal-body">
            <template v-if="!activeSession">
              <div v-if="sessionsLoading" class="empty">加载中…</div>
              <div v-else-if="sessions.length === 0" class="empty">该用户还没有问答记录</div>
              <ul v-else class="session-list">
                <li v-for="s in sessions" :key="s.id" @click="openSession(s)">
                  <span class="session-title">{{ s.title }}</span>
                  <span class="session-time">{{ s.updated_at }}</span>
                </li>
              </ul>
            </template>

            <template v-else>
              <button class="text-btn back-link" @click="activeSession = null">← 返回会话列表</button>
              <div v-if="messagesLoading" class="empty">加载中…</div>
              <div v-else-if="messages.length === 0" class="empty">该会话没有消息</div>
              <div v-else class="msg-list">
                <div v-for="(m, i) in messages" :key="i" class="msg" :class="m.role">
                  <div class="msg-role">{{ m.role === 'user' ? '用户' : 'AI' }}</div>
                  <div class="msg-text">{{ m.content }}</div>
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>
    </transition>

    <transition name="fade">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </transition>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { authApi, analyticsApi, feedbackApi, kbApi, kbTaskApi, settingsApi, statsApi, uploadKbDocument, userApi } from '../api'
import ThemeToggle from '../components/ThemeToggle.vue'

const router = useRouter()

const tab = ref('kb')

const documents = ref([])
const loading = ref(true)
const uploading = ref(false)
const picked = ref(null)
const toast = ref('')
const fileInput = ref(null)
const batchBusy = ref(false)
const busyName = ref('')

// 文档筛选与重建
const keyword = ref('')
const typeFilter = ref('all')
const rebuildBusy = ref(false)

const users = ref([])
const usersLoading = ref(true)
const creating = ref(false)
const currentUserId = ref(null)
const newUser = ref({ username: '', password: '', isAdmin: false })

// 问答记录弹窗
const historyUser = ref(null)
const sessions = ref([])
const sessionsLoading = ref(false)
const activeSession = ref(null)
const messages = ref([])
const messagesLoading = ref(false)

// 数据看板
const stats = ref(null)
const statsLoading = ref(false)

// 问询分析(热力图 + 资料缺口)
const RANGES = [
  { days: 7, label: '近 7 天' },
  { days: 30, label: '近 30 天' },
  { days: 90, label: '近 90 天' },
]
const INTENT_LABEL = {
  tour_qa: '景点咨询',
  food_qa: '美食推荐',
  itinerary: '行程规划',
  chitchat: '闲聊其他',
  未采集: '升级前回填',
}
const an = ref(null)
const anLoading = ref(false)
const anDays = ref(30)
// 答案反馈统计, 与问询分析同时加载(两个接口都由用户行为驱动, 放一起看才有意义)
const fb = ref(null)

// 资料任务(资料缺口 + 点踩聚类 -> 可领取的补充任务)
const KB_TASK_STATUSES = [
  { key: '', label: '全部' },
  { key: 'open', label: '待处理' },
  { key: 'claimed', label: '进行中' },
  { key: 'done', label: '已完成' },
  { key: 'dropped', label: '已忽略' },
]
const kbTasks = ref([])
const kbTaskSummary = ref({})
const kbTaskFilter = ref('')
const kbTaskKeyword = ref('')
const kbTaskDays = ref(30)
const kbTaskLoading = ref(false)
const kbTaskLoaded = ref(false)
const kbTaskBusy = ref(false)
const kbTaskActing = ref(0)

// 系统配置
const settings = ref(null)
const settingFields = ref([])
const settingsLoading = ref(false)
const settingsSaving = ref(false)
const prompts = ref([])
const activePromptName = ref('')
const promptDraft = ref('')
const promptSaving = ref(false)

const headerCount = computed(() => {
  if (tab.value === 'kb') return `${documents.value.length} 个文档`
  if (tab.value === 'users') return `${users.value.length} 个用户`
  if (tab.value === 'stats') return '运营概览'
  if (tab.value === 'tasks') return `${kbTaskSummary.value.total || 0} 个任务`
  return '系统配置'
})

// 图表按两种指标的最大值归一, 保证柱高可比
const chartMax = computed(() => {
  if (!stats.value) return 1
  return Math.max(1, ...stats.value.chat.daily.map((d) => Math.max(d.messages, d.sessions)))
})

function barHeight(value) {
  return `${Math.max(2, Math.round((value / chartMax.value) * 100))}%`
}

function openTab(name) {
  tab.value = name
  if (name === 'stats') {
    if (!stats.value) loadStats()
    if (!an.value) loadAnalytics()
  }
  if (name === 'settings' && !settings.value) loadSettings()
  if (name === 'tasks' && !kbTaskLoaded.value) loadKbTasks()
}

// 未入库文档数量: 决定「批量入库」按钮是否可用
const pendingCount = computed(() => documents.value.filter((d) => !d.ingested).length)

// 现有的文档类型(用于筛选下拉), 保持 txt/pdf 的固定顺序
const docTypes = computed(() => [...new Set(documents.value.map((d) => d.type))].sort())

// 关键词 + 类型筛选后的文档列表
const filteredDocuments = computed(() => {
  const kw = keyword.value.toLowerCase()
  return documents.value.filter((d) => {
    if (typeFilter.value !== 'all' && d.type !== typeFilter.value) return false
    return !kw || d.name.toLowerCase().includes(kw)
  })
})

let toastTimer = null

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function showToast(message) {
  toast.value = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toast.value = ''), 2600)
}

async function refresh() {
  try {
    documents.value = await kbApi.list()
  } catch (e) {
    if (e.status === 401) {
      router.replace({ name: 'login' })
      return
    }
    showToast(e.message || '加载失败')
  } finally {
    loading.value = false
  }
}

async function onPickFile(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file) return
  picked.value = file
  uploading.value = true
  try {
    const res = await uploadKbDocument(file)
    showToast(res.ingested ? `「${res.name}」已入库（${res.chunks} 个文本块）` : `「${res.name}」已保存`)
    picked.value = null
    await refresh()
  } catch (err) {
    if (err.status === 401) {
      router.replace({ name: 'login' })
      return
    }
    showToast(err.message || '上传失败')
  } finally {
    uploading.value = false
  }
}

async function removeDoc(doc) {
  if (!window.confirm(`删除文档「${doc.name}」？删除后不可恢复。`)) return
  try {
    await kbApi.remove(doc.name)
    showToast('已删除')
    await refresh()
  } catch (e) {
    if (e.status === 401) {
      router.replace({ name: 'login' })
      return
    }
    showToast(e.message || '删除失败')
  }
}

async function reingest(doc) {
  busyName.value = doc.name
  try {
    const res = await kbApi.reingest(doc.name)
    showToast(res.ingested ? `「${res.name}」已入库（${res.chunks} 个文本块）` : `「${res.name}」内容为空，未入库`)
    await refresh()
  } catch (e) {
    if (e.status === 401) {
      router.replace({ name: 'login' })
      return
    }
    showToast(e.message || '入库失败')
  } finally {
    busyName.value = ''
  }
}

async function ingestAllPending() {
  batchBusy.value = true
  try {
    const res = await kbApi.ingestPending()
    showToast(res.count ? `已批量入库 ${res.count} 个文档` : '没有待入库的文档')
    await refresh()
  } catch (e) {
    if (e.status === 401) {
      router.replace({ name: 'login' })
      return
    }
    showToast(e.message || '批量入库失败')
  } finally {
    batchBusy.value = false
  }
}

async function reingestAll() {
  if (!window.confirm('将按当前源文件重新切分入库全部文档，文档较多时耗时较长，确定继续？')) return
  rebuildBusy.value = true
  try {
    const res = await kbApi.reingestAll()
    showToast(`已重建 ${res.count} 个文档`)
    await refresh()
  } catch (e) {
    if (e.status === 401) {
      router.replace({ name: 'login' })
      return
    }
    showToast(e.message || '重建失败')
  } finally {
    rebuildBusy.value = false
  }
}

// ============ 用户管理 ============

function isUnauthorized(e) {
  if (e.status !== 401) return false
  router.replace({ name: 'login' })
  return true
}

async function loadUsers() {
  try {
    users.value = await userApi.list()
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '加载用户失败')
  } finally {
    usersLoading.value = false
  }
}

async function loadMe() {
  try {
    const res = await authApi.me()
    currentUserId.value = res.user.id
  } catch {
    // 401 由其他请求统一跳转登录页
  }
}

async function createUser() {
  const { username, password, isAdmin } = newUser.value
  if (!username || !password) {
    showToast('请填写用户名和密码')
    return
  }
  creating.value = true
  try {
    await userApi.create(username, password, isAdmin)
    showToast(`用户「${username}」已创建`)
    newUser.value = { username: '', password: '', isAdmin: false }
    await loadUsers()
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '创建失败')
  } finally {
    creating.value = false
  }
}

async function resetPassword(u) {
  const password = window.prompt(`为「${u.username}」设置新密码（6-64 位）`)
  if (!password) return
  try {
    await userApi.resetPassword(u.id, password)
    showToast('密码已重置')
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '重置失败')
  }
}

async function toggleAdmin(u) {
  const target = !u.is_admin
  try {
    await userApi.setAdmin(u.id, target)
    showToast(target ? '已设为管理员' : '已取消管理员')
    await loadUsers()
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '操作失败')
  }
}

async function removeUser(u) {
  if (!window.confirm(`删除用户「${u.username}」？其全部会话记录会一并删除，且不可恢复。`)) return
  try {
    await userApi.remove(u.id)
    showToast('用户已删除')
    await loadUsers()
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '删除失败')
  }
}

async function openHistory(u) {
  historyUser.value = u
  activeSession.value = null
  sessions.value = []
  sessionsLoading.value = true
  try {
    sessions.value = await userApi.sessions(u.id)
  } catch (e) {
    if (isUnauthorized(e)) {
      closeHistory()
      return
    }
    showToast(e.message || '加载会话失败')
  } finally {
    sessionsLoading.value = false
  }
}

function closeHistory() {
  historyUser.value = null
  activeSession.value = null
  sessions.value = []
  messages.value = []
}

async function openSession(s) {
  activeSession.value = s
  messages.value = []
  messagesLoading.value = true
  try {
    const res = await userApi.messages(s.id)
    messages.value = res.messages
  } catch (e) {
    if (isUnauthorized(e)) {
      closeHistory()
      return
    }
    showToast(e.message || '加载消息失败')
  } finally {
    messagesLoading.value = false
  }
}

async function loadStats() {
  statsLoading.value = true
  try {
    stats.value = await statsApi.get()
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '加载统计失败')
  } finally {
    statsLoading.value = false
  }
}

async function loadAnalytics() {
  anLoading.value = true
  try {
    // 一次性并发拉两块: 任一失败都会落到 catch, 不会出现"上面有数、下面空白"的半截状态
    const [analytics, feedback] = await Promise.all([
      analyticsApi.get(anDays.value),
      feedbackApi.admin(anDays.value),
    ])
    an.value = analytics
    fb.value = feedback
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '加载问询分析失败')
  } finally {
    anLoading.value = false
  }
}

function setRange(days) {
  if (anDays.value === days) return
  anDays.value = days
  loadAnalytics()
}

function pct(rate) {
  return `${(Number(rate || 0) * 100).toFixed(1)}%`
}

function fmtLatency(ms) {
  if (!ms) return '—'
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`
}

// 意图横条按最多的一类归一, 让占比一眼可比
const intentMax = computed(() =>
  an.value ? Math.max(1, ...an.value.intents.map((i) => i.count)) : 1
)

function intentWidth(count) {
  return `${Math.max(2, Math.round((count / intentMax.value) * 100))}%`
}

function shortTime(text) {
  // "2026-12-10 15:20:31" -> "12-10 15:20"
  if (!text) return '—'
  return text.length >= 16 ? text.slice(5, 16) : text
}

function reasonWidth(count) {
  // 与意图分布分开算最大值: 原因数量级比提问数小得多, 共用刻度会把横条压成一条线
  const max = Math.max(1, ...(fb.value?.reason_counts || []).map((r) => r.count))
  return `${Math.max(2, Math.round((count / max) * 100))}%`
}

async function copyFeedbackCandidates() {
  try {
    const data = await feedbackApi.candidates(anDays.value)
    if (!data.items.length) {
      showToast('暂无可导出的候选')
      return
    }
    const text = JSON.stringify(data.items, null, 2)
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      window.prompt('复制下面的 JSON，粘贴到 tests/golden_set.json 的 items 数组里：', text)
      return
    }
    showToast(`已复制 ${data.items.length} 条候选，expected 需人工核对后再用`)
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '导出失败')
  }
}

async function copyGaps() {
  if (!an.value?.gaps?.length) return
  const lines = [
    `柳州文旅 · 资料缺口清单（近 ${an.value.days} 天，共 ${an.value.gap_total} 条：` +
      `确定 ${an.value.gap_strict} / 疑似 ${an.value.gap_suspect}）`,
    '',
  ]
  an.value.gaps.forEach((g, i) => {
    const kw = g.topics.length ? `｜涉及：${g.topics.join('、')}` : ''
    lines.push(`${i + 1}. ${g.question}（${g.count} 次，最近 ${shortTime(g.last_seen)}）${kw}`)
  })
  const text = lines.join('\n')
  try {
    await navigator.clipboard.writeText(text)
    showToast('缺口清单已复制，可直接贴给补资料的人')
  } catch {
    window.prompt('复制下面的清单：', text)
  }
}

async function loadSettings() {
  settingsLoading.value = true
  try {
    const data = await settingsApi.get()
    settings.value = data.config
    settingFields.value = data.config.fields
    prompts.value = data.prompts
    if (!activePromptName.value && data.prompts.length > 0) {
      activePromptName.value = data.prompts[0].name
      promptDraft.value = data.prompts[0].content
    }
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '加载配置失败')
  } finally {
    settingsLoading.value = false
  }
}

function syncPromptDraft() {
  const p = prompts.value.find((x) => x.name === activePromptName.value)
  promptDraft.value = p ? p.content : ''
}

async function saveSettings() {
  const values = {}
  settingFields.value.forEach((f) => {
    values[f.key] = f.value
  })
  settingsSaving.value = true
  try {
    const res = await settingsApi.save(values)
    showToast(res.restart_required ? '已保存，重启后端后生效' : '已保存并立即生效')
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '保存失败')
  } finally {
    settingsSaving.value = false
  }
}

async function savePrompt() {
  promptSaving.value = true
  try {
    await settingsApi.savePrompt(activePromptName.value, promptDraft.value)
    const p = prompts.value.find((x) => x.name === activePromptName.value)
    if (p) p.content = promptDraft.value
    showToast('提示词已保存，重启后端后生效')
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '保存失败')
  } finally {
    promptSaving.value = false
  }
}

async function loadKbTasks() {
  kbTaskLoading.value = true
  try {
    const data = await kbTaskApi.list({
      status: kbTaskFilter.value,
      q: kbTaskKeyword.value.trim(),
    })
    kbTasks.value = data.tasks || []
    kbTaskSummary.value = data.summary || {}
    kbTaskLoaded.value = true
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '加载资料任务失败')
  } finally {
    kbTaskLoading.value = false
  }
}

function setTaskFilter(key) {
  if (kbTaskFilter.value === key) return
  kbTaskFilter.value = key
  loadKbTasks()
}

async function generateKbTasks() {
  kbTaskBusy.value = true
  try {
    const res = await kbTaskApi.generate(kbTaskDays.value)
    kbTasks.value = res.tasks || []
    kbTaskSummary.value = res.summary || {}
    kbTaskLoaded.value = true
    showToast(`已汇总近 ${kbTaskDays.value} 天反馈：新建 ${res.created} 条，更新 ${res.updated} 条`)
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '生成任务失败')
  } finally {
    kbTaskBusy.value = false
  }
}

async function runTaskAction(task, action, okMsg) {
  kbTaskActing.value = task.id
  try {
    const res = await action()
    if (res && res.summary) kbTaskSummary.value = res.summary
    showToast(okMsg)
    await loadKbTasks()
  } catch (e) {
    if (isUnauthorized(e)) return
    showToast(e.message || '操作失败')
  } finally {
    kbTaskActing.value = 0
  }
}

function claimKbTask(t) {
  runTaskAction(t, () => kbTaskApi.claim(t.id), `已领取「${t.title}」`)
}

function completeKbTask(t) {
  const isEdit = t.status === 'done'
  const note = window.prompt(
    isEdit ? '修改完成备注（补了哪个文档 / 改了哪条数据）：' : '完成备注（补了哪个文档 / 改了哪条数据），可留空：',
    t.note || ''
  )
  if (note === null) return
  runTaskAction(
    t,
    () => kbTaskApi.complete(t.id, note.trim()),
    isEdit ? '备注已更新' : `已完成「${t.title}」`
  )
}

function reopenKbTask(t) {
  runTaskAction(t, () => kbTaskApi.reopen(t.id), `已重新打开「${t.title}」`)
}

function dropKbTask(t) {
  if (!window.confirm(`忽略任务「${t.title}」？之后仍可重新打开。`)) return
  runTaskAction(t, () => kbTaskApi.drop(t.id), `已忽略「${t.title}」`)
}

function removeKbTask(t) {
  if (!window.confirm(`删除任务「${t.title}」？删除后不可恢复。`)) return
  runTaskAction(t, () => kbTaskApi.remove(t.id), '任务已删除')
}

onMounted(() => {
  refresh()
  loadUsers()
  loadMe()
})
</script>

<style scoped>
.admin-shell {
  position: relative;
  min-height: 100vh;
  background: var(--bg);
}

.topbar {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 16px 28px;
  border-bottom: 1px solid var(--line);
  background: var(--topbar-bg);
  backdrop-filter: blur(10px);
}

.back {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 8px 12px;
  border-radius: 9px;
  font-size: 13px;
  color: var(--teal-800);
  transition: background 0.15s ease;
}

.back:hover {
  background: var(--teal-100);
}

.top-title {
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.top-title h1 {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
}

.count {
  font-size: 12.5px;
  color: var(--muted);
}

.tabs {
  display: flex;
  gap: 4px;
  margin-left: auto;
  padding: 3px;
  border-radius: 11px;
  background: var(--bg-paper);
}

.top-theme {
  margin-left: 2px;
}

.tabs button {
  padding: 7px 16px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
  transition: all 0.15s ease;
}

.tabs button.active {
  color: var(--teal-800);
  background: var(--card);
  box-shadow: 0 1px 3px rgba(20, 60, 50, 0.12);
}

.create-form {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
  flex-wrap: wrap;
}

.create-form input:not([type='checkbox']) {
  flex: 1;
  min-width: 150px;
  padding: 10px 13px;
  border: 1px solid var(--line);
  border-radius: 10px;
  font-size: 14px;
  background: var(--field-bg);
  transition: border-color 0.15s ease;
}

.create-form input:not([type='checkbox']):focus {
  border-color: var(--teal-600);
  outline: none;
}

.checkbox {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  color: var(--ink-soft);
  white-space: nowrap;
  cursor: pointer;
}

.checkbox input {
  width: 15px;
  height: 15px;
  accent-color: var(--teal-700);
}

.user-item {
  flex-wrap: wrap;
}

.avatar {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border-radius: 50%;
  font-size: 15px;
  font-weight: 700;
  color: var(--teal-700);
  background: var(--teal-100);
}

.me {
  font-size: 12px;
  font-weight: 500;
  color: var(--muted);
}

.text-btn {
  flex-shrink: 0;
  padding: 6px 10px;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--teal-700);
  transition: background 0.15s ease;
}

.text-btn:hover:not(:disabled) {
  background: var(--teal-100);
}

.text-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.content {
  max-width: 860px;
  margin: 0 auto;
  padding: 28px 24px 40px;
  display: grid;
  gap: 20px;
}

.upload-card,
.list-card {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 22px;
  box-shadow: var(--shadow-sm);
}

.upload-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.upload-head h2,
.list-head h2 {
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 650;
}

.upload-head p {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
  line-height: 1.6;
}

.upload-btn {
  flex-shrink: 0;
  padding: 10px 18px;
  border-radius: 11px;
  font-size: 14px;
  font-weight: 600;
  color: var(--solid-fg);
  background: var(--solid);
  box-shadow: 0 8px 18px rgba(14, 124, 107, 0.16);
  transition: transform 0.16s ease, opacity 0.16s ease;
}

.upload-btn:hover:not(:disabled) {
  transform: translateY(-1px);
}

.upload-btn:disabled {
  opacity: 0.7;
  cursor: not-allowed;
}

.mini-spinner {
  display: inline-block;
  width: 15px;
  height: 15px;
  border: 2px solid var(--spinner-track);
  border-top-color: var(--solid-fg);
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

.mini-spinner.dark {
  border-color: var(--line-strong);
  border-top-color: var(--water);
}

.picked {
  margin: 14px 0 0;
  font-size: 13px;
  color: var(--teal-700);
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.list-head .hint {
  font-size: 12px;
  color: var(--faint);
}

.batch-btn {
  flex-shrink: 0;
  padding: 7px 14px;
  border-radius: 9px;
  font-size: 13px;
  font-weight: 600;
  color: var(--teal-700);
  background: var(--teal-100);
  transition: background 0.15s ease;
}

.batch-btn:hover:not(:disabled) {
  background: var(--bg-hover);
}

.batch-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.toolbar {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
}

.search {
  flex: 1;
  min-width: 0;
  padding: 9px 13px;
  border: 1px solid var(--line);
  border-radius: 10px;
  font-size: 13.5px;
  background: var(--field-bg);
  transition: border-color 0.15s ease;
}

.search:focus {
  border-color: var(--teal-600);
  outline: none;
}

.type-select {
  flex-shrink: 0;
  padding: 9px 10px;
  border: 1px solid var(--line);
  border-radius: 10px;
  font-size: 13.5px;
  color: var(--ink-soft);
  background: var(--field-bg);
  cursor: pointer;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

/* 问询分析是 4 个指标, 单独给四列, 避免第 4 张卡单独掉到下一行 */
.stat-grid.an-kpi {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

@media (max-width: 1080px) {
  .stat-grid.an-kpi {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.setting-list {
  display: grid;
  gap: 12px;
}

.setting-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.setting-label {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink-soft);
}

.setting-key {
  font-size: 11.5px;
  font-weight: 400;
  color: var(--muted);
}

.setting-input {
  width: 280px;
  max-width: 55%;
  padding: 8px 12px;
  border: 1px solid var(--line);
  border-radius: 9px;
  font-size: 13.5px;
  background: var(--field-bg);
  transition: border-color 0.15s ease;
}

.setting-input:focus {
  border-color: var(--teal-600);
  outline: none;
}

.prompt-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.prompt-area {
  width: 100%;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 10px;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.7;
  background: var(--field-bg);
  resize: vertical;
  transition: border-color 0.15s ease;
}

.prompt-area:focus {
  border-color: var(--teal-600);
  outline: none;
}

.stat-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 16px 18px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--field-bg);
}

.stat-value {
  font-size: 26px;
  font-weight: 700;
  line-height: 1.1;
  color: var(--teal-800);
}

.stat-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-soft);
}

.stat-sub {
  font-size: 12px;
  color: var(--muted);
}

.stat-sub.warn {
  color: var(--warn);
}

.chart-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 24px 0 10px;
}

.chart-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.legend {
  display: flex;
  gap: 14px;
  font-size: 12px;
  color: var(--muted);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.dot {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 3px;
}

.dot.msg {
  background: var(--teal-700);
}

.dot.ses {
  background: var(--chart-2);
}

.chart {
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  gap: 8px;
  height: 190px;
  padding: 0 4px;
  border-bottom: 1px solid var(--line);
}

.bar-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  height: 100%;
}

.bar-pair {
  display: flex;
  flex: 1;
  align-items: flex-end;
  justify-content: center;
  gap: 4px;
  width: 100%;
}

.bar {
  width: 12px;
  border-radius: 5px 5px 2px 2px;
  transition: height 0.25s ease;
}

.bar.msg {
  background: linear-gradient(180deg, var(--teal-600), var(--teal-700));
}

.bar.ses {
  background: var(--chart-2);
}

.bar-date {
  font-size: 11px;
  color: var(--muted);
}

/* ---------- 问询分析 ---------- */
.an-tools {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.range-tabs {
  display: flex;
  gap: 2px;
  padding: 2px;
  background: var(--bg-paper);
  border-radius: 9px;
}

.range-tabs button {
  font-size: 12px;
  color: var(--muted);
  background: none;
  border: none;
  border-radius: 7px;
  padding: 4px 10px;
  transition: background 0.15s, color 0.15s;
}

.range-tabs button.active {
  color: var(--teal-700);
  background: var(--card);
  box-shadow: 0 1px 2px rgba(20, 33, 30, 0.06);
}

.intent-list {
  display: grid;
  gap: 7px;
  padding: 2px 2px 6px;
}

.intent-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12.5px;
}

.intent-name {
  width: 76px;
  flex-shrink: 0;
  color: var(--ink);
}

.intent-bar {
  flex: 1;
  height: 8px;
  background: var(--bg-hover);
  border-radius: 999px;
  overflow: hidden;
}

.intent-bar i {
  display: block;
  height: 100%;
  background: var(--ink);
  border-radius: 999px;
}

.intent-count {
  width: 34px;
  text-align: right;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.intent-gap {
  width: 48px;
  font-size: 11px;
  color: var(--danger);
}

.an-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
  margin-top: 18px;
}

/* 答案反馈区: 与问询分析隔一条虚线, 避免两块数据看着像同一组 */
.fb-section {
  margin-top: 30px;
  padding-top: 4px;
  border-top: 1px dashed var(--line);
}

.fb-section .chart-head {
  margin-top: 16px;
}

/* 原因标签比意图名长("资料里没有答案"), 沿用 76px 会折成两行 */
.fb-section .intent-name {
  width: 112px;
}

@media (max-width: 900px) {
  .an-grid {
    grid-template-columns: 1fr;
  }
}

.an-block h3 {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  margin: 0 0 8px;
  font-size: 13px;
  color: var(--ink);
}

.hint-inline {
  font-size: 11px;
  font-weight: 400;
  color: var(--muted);
}

.an-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}

.an-table th {
  text-align: left;
  font-weight: 500;
  font-size: 11px;
  color: var(--muted);
  padding: 0 6px 6px;
  border-bottom: 1px solid var(--line);
  white-space: nowrap;
}

.an-table td {
  padding: 8px 6px;
  vertical-align: top;
  border-bottom: 1px dashed var(--line);
}

.an-table tr:last-child td {
  border-bottom: none;
}

.an-table .num {
  text-align: right;
  width: 52px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.an-table .num.warn {
  color: var(--danger);
  font-weight: 600;
}

.q-text {
  color: var(--ink);
  line-height: 1.5;
  word-break: break-word;
}

.q-sub {
  font-size: 11px;
  color: var(--muted);
  margin-top: 3px;
  line-height: 1.5;
}

.an-table .dim {
  color: var(--muted);
  font-size: 11px;
  white-space: nowrap;
}

.kw {
  display: inline-block;
  font-size: 11px;
  color: var(--teal-700);
  background: var(--teal-100);
  border-radius: 5px;
  padding: 1px 6px;
  margin: 0 4px 4px 0;
}

.an-copy {
  margin-top: 10px;
}

.stat-value.warn {
  color: var(--danger);
}

.empty {
  padding: 30px 0;
  text-align: center;
  font-size: 13.5px;
  color: var(--muted);
}

.doc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 4px;
}

.doc-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 12px;
  border-radius: 11px;
  transition: background 0.15s ease;
}

.doc-item:hover {
  background: var(--bg-hover);
}

.doc-icon {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border-radius: 9px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.5px;
  color: var(--solid-fg);
  background: var(--solid);
}

.doc-icon.pdf {
  color: var(--ink-soft);
  background: var(--bg-hover);
}

.doc-meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  line-height: 1.4;
}

.doc-name {
  font-size: 14px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-sub {
  font-size: 12px;
  color: var(--muted);
}

.badge {
  flex-shrink: 0;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  color: var(--warn);
  background: var(--warn-soft);
}

.badge.ok {
  color: var(--teal-700);
  background: var(--teal-100);
}

.re {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 8px;
  color: var(--faint);
  transition: all 0.15s ease;
}

.re:hover:not(:disabled) {
  color: var(--teal-700);
  background: var(--teal-100);
}

.re:disabled {
  cursor: not-allowed;
}

.del {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 8px;
  color: var(--faint);
  transition: all 0.15s ease;
}

.del:hover {
  color: var(--danger);
  background: var(--danger-soft);
}

.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 50;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--scrim);
  backdrop-filter: blur(2px);
}

.modal {
  display: flex;
  flex-direction: column;
  width: min(720px, 100%);
  max-height: min(78vh, 720px);
  overflow: hidden;
  background: var(--card);
  border-radius: 16px;
  box-shadow: var(--shadow-md);
}

.modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 14px;
  border-bottom: 1px solid var(--line);
}

.modal-head h3 {
  margin: 0 0 4px;
  font-size: 16px;
  font-weight: 650;
}

.modal-sub {
  font-size: 12.5px;
  color: var(--muted);
}

.modal-close {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 8px;
  color: var(--faint);
  transition: all 0.15s ease;
}

.modal-close:hover {
  color: var(--teal-700);
  background: var(--teal-100);
}

.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 14px 18px 20px;
}

.session-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 4px;
}

.session-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 12px;
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.session-list li:hover {
  background: var(--bg-hover);
}

.session-title {
  font-size: 14px;
  font-weight: 550;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-time {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--muted);
}

.back-link {
  margin-bottom: 10px;
}

.msg-list {
  display: grid;
  gap: 12px;
}

.msg {
  max-width: 86%;
  padding: 10px 14px;
  border-radius: 12px;
  font-size: 13.5px;
  line-height: 1.65;
}

.msg.user {
  margin-left: auto;
  color: var(--solid-fg);
  background: var(--solid);
  border-bottom-right-radius: 4px;
}

.msg.assistant {
  color: var(--ink);
  background: var(--bg-paper);
  border-bottom-left-radius: 4px;
}

.msg-role {
  margin-bottom: 3px;
  font-size: 11px;
  opacity: 0.7;
}

.msg-text {
  white-space: pre-wrap;
  word-break: break-word;
}

/* 资料任务 */
.task-summary {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.task-stat {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 11px;
  background: var(--field-bg);
  text-align: left;
  transition: all 0.15s ease;
}

.task-stat:hover {
  border-color: var(--teal-600);
}

.task-stat.active {
  border-color: var(--water);
  background: var(--teal-100);
}

.task-stat-num {
  font-size: 20px;
  font-weight: 700;
  line-height: 1.1;
  color: var(--ink);
}

.task-stat-label {
  font-size: 12px;
  color: var(--muted);
}

.task-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 10px;
}

.task-item {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 13px 14px;
  border: 1px solid var(--line);
  border-left: 3px solid var(--teal-600);
  border-radius: 12px;
  background: var(--card);
}

.task-item.high {
  border-left-color: var(--warn);
}

.task-item.done,
.task-item.dropped {
  border-left-color: var(--line-strong);
  background: var(--bg-paper);
}

.task-item.done .task-title,
.task-item.dropped .task-title {
  color: var(--muted);
}

.task-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.task-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

.task-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.45;
}

.task-count {
  font-size: 12px;
  font-weight: 700;
  color: var(--teal-700);
}

.task-badge {
  flex-shrink: 0;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.task-badge.prio.normal {
  color: var(--muted);
  background: var(--bg-paper);
}

.task-badge.prio.high {
  color: var(--warn);
  background: var(--warn-soft);
}

.task-badge.src.gap {
  color: var(--info);
  background: var(--info-soft);
}

.task-badge.src.feedback {
  color: var(--accent-deep);
  background: var(--accent-soft);
}

.task-badge.src.mixed {
  color: var(--violet);
  background: var(--violet-soft);
}

.task-badge.status.open {
  color: var(--teal-700);
  background: var(--teal-100);
}

.task-badge.status.claimed {
  color: var(--info);
  background: var(--info-soft);
}

.task-badge.status.done {
  color: var(--ok);
  background: var(--ok-soft);
}

.task-badge.status.dropped {
  color: var(--muted);
  background: var(--bg-paper);
}

.task-sub {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.55;
  word-break: break-word;
}

.task-suggest {
  margin-top: 2px;
  padding: 6px 9px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--ink-soft);
  background: var(--bg-paper);
  word-break: break-word;
}

.task-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: var(--muted);
}

.task-meta.dim {
  color: var(--faint);
}

.task-actions {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 74px;
}

.task-btn {
  padding: 6px 8px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-soft);
  background: var(--bg-paper);
  transition: all 0.15s ease;
}

.task-btn:hover:not(:disabled) {
  color: var(--teal-700);
  background: var(--teal-100);
}

.task-btn.primary {
  color: var(--solid-fg);
  background: var(--solid);
}

.task-btn.primary:hover:not(:disabled) {
  color: var(--solid-fg);
  background: var(--solid-hover);
}

.task-btn.danger:hover:not(:disabled) {
  color: var(--danger);
  background: var(--danger-soft);
}

.task-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.toast {
  position: fixed;
  left: 50%;
  bottom: 36px;
  z-index: 60;
  transform: translateX(-50%);
  padding: 10px 18px;
  font-size: 13px;
  color: var(--toast-fg);
  background: var(--toast-bg);
  border-radius: 10px;
  box-shadow: var(--shadow-md);
  backdrop-filter: blur(6px);
  white-space: nowrap;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.22s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 640px) {
  .content {
    padding: 20px 14px 32px;
  }

  .upload-head {
    flex-direction: column;
    align-items: stretch;
  }

  .upload-btn {
    width: 100%;
  }

  .stat-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .setting-row {
    flex-direction: column;
    align-items: stretch;
    gap: 6px;
  }

  .setting-input {
    width: 100%;
    max-width: none;
  }

  .task-summary {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .task-item {
    flex-direction: column;
  }

  .task-actions {
    flex-direction: row;
    flex-wrap: wrap;
    width: auto;
  }
}
</style>
