<template>
  <div class="shell">
    <aside class="sidebar" :class="{ open: sidebarOpen }">
      <div class="side-head">
        <div class="logo" aria-hidden="true">
          <svg viewBox="0 0 64 64" width="24" height="24" fill="none">
            <circle cx="32" cy="29" r="5" fill="var(--accent)"/>
            <path d="M10 50c7-14 12-20 18-20s11 6 18 20" stroke="currentColor" stroke-width="3" stroke-linecap="round" opacity="0.5"/>
            <path d="M15 50c6-14 11-20 17-20s11 6 17 20" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/>
            <path d="M21 50c4-8 8-12 12-12s8 4 12 12" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" opacity="0.85"/>
          </svg>
        </div>
        <div class="brand-text">
          <strong>柳州文旅智能体</strong>
          <span>AI 旅行搭子</span>
        </div>
      </div>

      <button class="new-chat" @click="newChat">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M12 5v14M5 12h14" stroke-linecap="round" />
        </svg>
        新对话
      </button>

      <button class="nav-entry" @click="router.push('/trips')">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" stroke-linecap="round" />
        </svg>
        我的行程
      </button>

      <button class="nav-entry" @click="showPrefs = true">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="12" cy="8" r="3.4" />
          <path d="M5 20c1.4-3.6 4-5.4 7-5.4s5.6 1.8 7 5.4" stroke-linecap="round" />
        </svg>
        我的偏好
      </button>

      <button v-if="auth.user?.is_admin" class="admin-entry" @click="router.push('/admin')">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1-1.55 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.01a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55h.01a1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.01a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.55 1z" />
        </svg>
        知识库管理
      </button>

      <p class="side-label">历史对话</p>

      <nav class="sessions">
        <p v-if="sessions.length === 0" class="empty-tip">还没有对话，先问一句试试</p>
        <button
          v-for="s in sessions"
          :key="s.id"
          class="session-item"
          :class="{ active: s.id === currentId }"
          @click="openSession(s.id)"
        >
          <span class="dot"></span>
          <span class="title">{{ s.title }}</span>
          <span class="del" title="删除会话" @click.stop="removeSession(s)">
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M4 7h16M9 7V5h6v2M7 7l1 13h8l1-13" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
        </button>
      </nav>

      <div class="side-user">
        <div class="user-avatar">{{ initial }}</div>
        <div class="user-meta">
          <strong>{{ auth.user?.username }}</strong>
          <span>已登录</span>
        </div>
        <button class="logout" title="退出登录" @click="doLogout">
          <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l5-5-5-5M15 12H3" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </button>
      </div>
    </aside>

    <div v-if="sidebarOpen" class="mask" @click="sidebarOpen = false"></div>

    <main class="main">
      <header class="topbar">
        <button class="menu" @click="sidebarOpen = !sidebarOpen" aria-label="菜单">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M4 7h16M4 12h16M4 17h16" stroke-linecap="round" />
          </svg>
        </button>
        <div class="top-title">
          <h1>{{ currentTitle }}</h1>
          <span class="status"><i></i> 智能体在线</span>
        </div>
        <ThemeToggle class="top-theme" />
      </header>

      <section ref="scroller" class="messages">
        <div v-if="messages.length === 0" class="hero">
          <h2>今天想在柳州怎么玩？</h2>
          <p class="hero-sub">景点、螺蛳粉、两日游路线，或者只是聊聊天气，都可以。</p>
          <div class="chips">
            <button v-for="c in suggestions" :key="c" @click="send(c)">{{ c }}</button>
          </div>
          <!-- 当季看点: 来自季节日历接口(今天在办/未来 30 天将开始的花季、节庆与时令) -->
          <div v-if="seasonPicks.length" class="season-strip">
            <span class="season-label">{{ seasonLabel }}</span>
            <button
              v-for="s in seasonPicks"
              :key="s.id"
              type="button"
              class="season-chip"
              :title="s.summary"
              @click="send(`${s.name}是什么？最近去柳州合适吗？`)"
            >
              {{ s.name }}<em>{{ s.category }}</em>
            </button>
          </div>
        </div>

        <div v-for="(m, i) in messages" :key="i" class="msg" :class="m.role">
          <div class="msg-avatar">{{ m.role === 'user' ? initial : '柳' }}</div>
          <div class="bubble-wrap">
            <details v-if="m.process" class="process">
              <summary>思考过程<span v-if="m.streaming && !m.content" class="thinking-live"> · 思考中…</span></summary>
              <div class="process-body">{{ m.process }}</div>
            </details>
            <!-- 只有行程卡片/追问卡片、没有正文时不渲染空气泡; 追问的问题由卡片本身展示 -->
            <div
              v-if="(m.role === 'user' || m.content || (m.uploadedFiles && m.uploadedFiles.length) || m.streaming) && !m.clarify"
              class="bubble"
            >
              <!-- 用户上传的文件列表 -->
              <div v-if="m.uploadedFiles && m.uploadedFiles.length" class="msg-files">
                <div
                  v-for="(f, fi) in m.uploadedFiles"
                  :key="fi"
                  class="msg-file"
                  :class="{ image: f.isImage }"
                >
                  <img
                    v-if="f.isImage && f.persistUrl"
                    :src="f.persistUrl"
                    :alt="f.name"
                  />
                  <div v-else class="doc-thumb">
                    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2">
                      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" stroke-linecap="round" stroke-linejoin="round" />
                      <polyline points="14 2 14 8 20 8" stroke-linecap="round" stroke-linejoin="round" />
                    </svg>
                  </div>
                  <div class="msg-file-meta">
                    <strong>{{ f.name }}</strong>
                    <span>{{ f.fileType }}</span>
                  </div>
                </div>
              </div>
              <div v-if="m.role === 'assistant'" class="md" v-html="renderMarkdown(m.content)"></div>
              <p v-else class="plain">{{ m.content }}</p>
              <span v-if="m.streaming" class="caret"></span>
            </div>
            <!-- 用户消息悬停/常驻复制入口: 部分内嵌浏览器会拦截文本拖选, 按钮兜底保证能复制 -->
            <div v-if="m.role === 'user' && m.content && !m.streaming" class="msg-copy-row">
              <button
                type="button"
                class="copy-btn"
                :class="{ done: copiedKey === 'u' + i }"
                @click="copyText(m.content, 'u' + i)"
              >{{ copiedKey === 'u' + i ? '已复制' : '复制' }}</button>
            </div>
            <ClarifyCard
              v-if="m.clarify"
              :clarify="m.clarify"
              :disabled="sending || i !== messages.length - 1"
              @submit="(e) => submitClarify(m, e.text)"
            />
            <ItineraryCard
              v-if="m.itinerary"
              :itinerary="m.itinerary"
              :data-itinerary-id="m.itinerary.id"
              editable
              @updated="(data) => (m.itinerary = data)"
            />

            <!-- 回答中断/没有收到回复: 在最后一条用户消息(或失败的回答)下给出重试入口, 刷新后依然可用 -->
            <div v-if="showRetry(m, i)" class="retry-bar">
              <span class="retry-msg">{{ m.failed ? (m.error || '回答没有完成') : '还没有收到回答' }}</span>
              <button type="button" class="retry-btn" :disabled="sending" @click="retryUser(m, i)">
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
                重新发送
              </button>
            </div>

            <!-- 回答反馈: 只在回答完成后出现, 点击踩展开原因多选; 追问卡片不评价 -->
            <div
              v-if="m.role === 'assistant' && !m.streaming && !m.clarify && m.id && (m.content || m.itinerary)"
              class="fb"
            >
              <div class="fb-row">
                <button
                  type="button"
                  class="fb-btn"
                  :class="{ on: copiedKey === 'a' + m.id }"
                  @click="copyText(m.content, 'a' + m.id)"
                >{{ copiedKey === 'a' + m.id ? '已复制' : '复制' }}</button>
                <button
                  class="fb-btn"
                  :class="{ on: m.feedback?.rating === 1 }"
                  :disabled="savingFeedback"
                  @click="rate(m, 1)"
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M7 22V11l4.5-9a2.5 2.5 0 0 1 2.4 3.2L13 9h6a2 2 0 0 1 2 2.4l-1.5 8A3 3 0 0 1 16.5 22H7z" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                  有用
                </button>
                <button
                  class="fb-btn down"
                  :class="{ on: m.feedback?.rating === -1 }"
                  :disabled="savingFeedback"
                  @click="openDislike(m)"
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M17 2v11l-4.5 9a2.5 2.5 0 0 1-2.4-3.2L11 15H5a2 2 0 0 1-2-2.4l1.5-8A3 3 0 0 1 7.5 2H17z" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                  没帮助
                </button>
                <span v-if="m.feedback" class="fb-note">{{ feedbackNote(m) }}</span>
              </div>

              <div v-if="activeFeedback === m" class="fb-panel">
                <p class="fb-title">哪里不好？<span>可多选，帮我们知道该补什么</span></p>
                <div class="fb-reasons">
                  <button
                    v-for="r in FEEDBACK_REASONS"
                    :key="r.code"
                    class="fb-chip"
                    :class="{ on: draftReasons.includes(r.code) }"
                    @click="toggleReason(r.code)"
                  >{{ r.label }}</button>
                </div>
                <textarea
                  v-model="draftComment"
                  class="fb-input"
                  rows="2"
                  maxlength="500"
                  placeholder="补充说明（可不填），例如“问的是停车费，答的是门票”"
                ></textarea>
                <div class="fb-actions">
                  <button class="fb-cancel" @click="activeFeedback = null">取消</button>
                  <button class="fb-submit" :disabled="savingFeedback" @click="submitDislike(m)">
                    {{ savingFeedback ? '提交中…' : '提交' }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <footer class="composer">
        <div v-if="pendingFiles.length" class="file-strip">
          <div
            v-for="(f, idx) in pendingFiles"
            :key="idx"
            class="file-chip"
            :class="{ image: f.isImage, uploading: f.uploading }"
          >
            <div class="chip-thumb">
              <img v-if="f.isImage && f.localUrl" :src="f.localUrl" alt="" />
              <svg v-else viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" stroke-linecap="round" stroke-linejoin="round" />
                <polyline points="14 2 14 8 20 8" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
              <span v-if="f.uploading" class="chip-spinner"></span>
            </div>
            <div class="chip-meta">
              <span class="chip-name">{{ f.name }}</span>
              <span class="chip-type">{{ f.uploading ? '上传中…' : (f.file_type || '已解析') }}</span>
            </div>
            <button v-if="!f.uploading" class="chip-del" @click="removePendingFile(idx)" title="移除">×</button>
          </div>
        </div>

        <div class="composer-box">
          <input
            ref="fileInput"
            type="file"
            multiple
            hidden
            accept=".txt,.md,.pdf,.docx,.jpg,.jpeg,.png,.webp,.gif,.bmp"
            @change="onPickFiles"
          />
          <button class="attach" type="button" @click="$refs.fileInput.click()" title="上传文件或图片" aria-label="上传文件">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <textarea
            ref="textarea"
            v-model="input"
            rows="1"
            :maxlength="MAX_QUERY_CHARS"
            :placeholder="pendingFiles.length ? `已选 ${pendingFiles.length} 个文件，可选输入问题…` : '问问柳州怎么玩、螺蛳粉哪家强…'"
            @keydown.enter.exact.prevent="send()"
            @input="autoGrow"
            @dragover.prevent
            @drop.prevent="onDropFiles"
          ></textarea>
          <button class="send" :disabled="sending || (!input.trim() && !pendingFiles.length)" @click="send()" aria-label="发送">
            <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M4 12h15M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
        </div>
        <p class="footnote">
          Enter 发送 · Shift + Enter 换行 · 支持 PDF / Word / TXT / 图片（最多 {{ MAX_FILES }} 个）
          <span class="char-count" :class="{ limit: input.length >= MAX_QUERY_CHARS }">{{ input.length }}/{{ MAX_QUERY_CHARS }}</span>
        </p>
      </footer>

      <transition name="fade">
        <div v-if="toast" class="toast">{{ toast }}</div>
      </transition>
    </main>

    <PreferencesPanel v-if="showPrefs" @close="showPrefs = false" />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { feedbackApi, seasonApi, sessionApi, streamChat, uploadFile } from '../api'
import { auth, logout } from '../store/auth'
import { renderMarkdown } from '../utils/markdown'
import ItineraryCard from '../components/ItineraryCard.vue'
import ClarifyCard from '../components/ClarifyCard.vue'
import PreferencesPanel from '../components/PreferencesPanel.vue'
import ThemeToggle from '../components/ThemeToggle.vue'

const IMAGE_EXTS = ['.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp']

function isImageName(name) {
  const lower = (name || '').toLowerCase()
  return IMAGE_EXTS.some((e) => lower.endsWith(e))
}

/**
 * 把任何来源的 uploadedFiles 统一成前端驼形命名:
 * - 后端 DB 返回: 蛇形 is_image / file_type / relative_path
 * - 前端 pendingFiles: 驼形 isImage / persistUrl
 * 统一后: { name, fileType, isImage, persistUrl }
 */
function normalizeFiles(list) {
  if (!list || !list.length) return list
  return list.map((f) => {
    const isImage = f.isImage ?? f.is_image ?? isImageName(f.name)
    const persistUrl = f.persistUrl || (f.relative_path ? `/files/${f.relative_path}` : null)
    return {
      name: f.name,
      fileType: f.file_type ?? f.fileType,
      isImage,
      persistUrl,
    }
  })
}

const router = useRouter()
const route = useRoute()

const sessions = ref([])
const currentId = ref(null)
const messages = ref([])
const input = ref('')
const sending = ref(false)
const toast = ref('')
const sidebarOpen = ref(false)
const scroller = ref(null)
const textarea = ref(null)
const fileInput = ref(null)

// 待发送的文件列表: 已上传到后端解析, 等用户点发送时一并提交
const pendingFiles = ref([])

// 入参上限: 与后端 utils/chat_limits.py 保持一致。前端只做提前提示与输入限制,
// 真正的校验与拒绝以服务端为准(直接调接口也会被拦)
const MAX_QUERY_CHARS = 4000
const MAX_FILES = 5

// 点踩原因: 与后端 utils/analytics.FEEDBACK_REASONS 一一对应。
// 固定选项才能统计成分布, 自由文本只作补充说明。
const FEEDBACK_REASONS = [
  { code: 'wrong', label: '信息有误' },
  { code: 'missing', label: '资料里没有答案' },
  { code: 'outdated', label: '信息过时' },
  { code: 'off_topic', label: '没回答我的问题' },
  { code: 'unclear', label: '表达混乱/太啰嗦' },
]

// 正在填写点踩原因的那条消息(同一时刻只开一个面板)
const activeFeedback = ref(null)
const draftReasons = ref([])
const draftComment = ref('')
const savingFeedback = ref(false)

// 复制反馈: copiedKey 标记刚复制过的消息, 1.6s 后恢复; 兼容剪贴板不可用的非安全上下文
const copiedKey = ref('')
let copiedTimer = null

let toastTimer = null

const suggestions = [
  '柳州有哪些必去景点？',
  '推荐几家本地人常去的螺蛳粉店',
  '帮我规划柳州两日游',
  '柳州今天天气怎么样？',
]

// ===== 我的偏好弹窗 & 当季看点 =====
const showPrefs = ref(false)
const season = ref(null)
const seasonPicks = computed(() => {
  const s = season.value
  if (!s) return []
  return [...(s.active || []), ...(s.upcoming || [])].slice(0, 4)
})
const seasonLabel = computed(() =>
  season.value ? `当季看点 · ${season.value.season}季` : ''
)

async function loadSeason() {
  try {
    season.value = await seasonApi.get(30)
  } catch {
    // 当季推荐只是欢迎区的附加信息, 失败时静默不显示
    season.value = null
  }
}

const initial = computed(() => (auth.user?.username || '?').slice(0, 1).toUpperCase())
const currentTitle = computed(
  () => sessions.value.find((s) => s.id === currentId.value)?.title || '新对话'
)

function showToast(message) {
  toast.value = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toast.value = ''), 2600)
}

async function copyText(text, key) {
  if (!text) return
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
    } else {
      // http 内网地址或内嵌 webview 下 Clipboard API 不可用, 退回 textarea + execCommand
      const ta = document.createElement('textarea')
      ta.value = text
      ta.setAttribute('readonly', '')
      ta.style.position = 'fixed'
      ta.style.top = '-9999px'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(ta)
      if (!ok) throw new Error('copy failed')
    }
    copiedKey.value = key
    clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => (copiedKey.value = ''), 1600)
  } catch {
    // 仍失败时用弹窗给出可手动复制的全文, 不让复制入口失效
    window.prompt('复制下面的内容：', text)
  }
}

function handleUnauthorized() {
  showToast('登录已过期，请重新登录')
  router.replace({ name: 'login' })
}

async function refreshSessions() {
  try {
    sessions.value = await sessionApi.list()
  } catch (e) {
    if (e.status === 401) handleUnauthorized()
  }
}

async function openSession(id) {
  if (sending.value) return
  currentId.value = id
  sidebarOpen.value = false
  try {
    const data = await sessionApi.messages(id)
    messages.value = data.map((m) => ({
      ...m,
      process: m.process || '',
      uploadedFiles: normalizeFiles(m.uploadedFiles),
    }))
    scrollToBottom()
  } catch (e) {
    if (e.status === 401) handleUnauthorized()
    else showToast(e.message)
  }
}

function newChat() {
  currentId.value = null
  messages.value = []
  input.value = ''
  pendingFiles.value = []
  sidebarOpen.value = false
  nextTick(() => {
    if (textarea.value) {
      textarea.value.style.height = 'auto'
      textarea.value.focus()
    }
  })
}

// ============ 文件处理 ============

function removePendingFile(idx) {
  pendingFiles.value.splice(idx, 1)
}

async function _uploadOne(file) {
  if (pendingFiles.value.length >= MAX_FILES) {
    showToast(`一次最多上传 ${MAX_FILES} 个文件`)
    return
  }
  // 上传成功前用 blob URL 做即时预览 (上传完成后替换为后端持久化 URL)
  const localUrl = isImageName(file.name) ? URL.createObjectURL(file) : null
  const placeholder = {
    name: file.name,
    isImage: isImageName(file.name),
    localUrl,                // blob 临时 URL (仅上传瞬间用)
    persistUrl: null,        // 后端持久化 URL (上传成功后赋值, 刷新后仍可用)
    uploading: true,
  }
  pendingFiles.value.push(placeholder)
  const placeIdx = pendingFiles.value.length - 1

  try {
    const res = await uploadFile(file)
    pendingFiles.value[placeIdx] = {
      name: res.name,
      file_type: res.file_type,
      size: res.size,
      isImage: res.is_image ?? placeholder.isImage,
      localUrl,
      persistUrl: res.relative_path ? `/files/${res.relative_path}` : null,
      relative_path: res.relative_path,
      preview: res.preview,
      full_content: res.full_content,
      uploading: false,
    }
  } catch (e) {
    showToast(e.message || `上传失败: ${file.name}`)
    pendingFiles.value.splice(placeIdx, 1)
    if (localUrl) URL.revokeObjectURL(localUrl)
  }
}

function onPickFiles(e) {
  const files = Array.from(e.target.files || [])
  files.forEach(_uploadOne)
  // 清空 input, 让用户能连续选择同一个文件
  e.target.value = ''
}

function onDropFiles(e) {
  const files = Array.from(e.dataTransfer?.files || [])
  files.forEach(_uploadOne)
}

async function removeSession(session) {
  if (!window.confirm(`删除会话「${session.title}」？删除后不可恢复。`)) return
  try {
    await sessionApi.remove(session.id)
    sessions.value = sessions.value.filter((s) => s.id !== session.id)
    if (currentId.value === session.id) newChat()
  } catch (e) {
    if (e.status === 401) handleUnauthorized()
    else showToast(e.message)
  }
}

async function send(text, opts = {}) {
  // 重试模式: 复用气泡里已有的用户消息(刷新后或刚失败时), 不再重复插入一条用户消息
  const retryMsg = opts.retryMsg || null
  const isRetry = !!retryMsg
  const query = isRetry
    ? (retryMsg.content || '').trim()
    : (typeof text === 'string' ? text : input.value).trim()
  const filesReady = isRetry ? [] : pendingFiles.value.filter((f) => !f.uploading)
  const uploading = isRetry ? false : pendingFiles.value.some((f) => f.uploading)
  if (!query && filesReady.length === 0) return
  if (query.length > MAX_QUERY_CHARS) {
    showToast(`问题过长，最多 ${MAX_QUERY_CHARS} 字，请精简后再发送`)
    return
  }
  if (filesReady.length > MAX_FILES) {
    showToast(`一次最多上传 ${MAX_FILES} 个文件`)
    return
  }
  if (uploading) {
    showToast('文件还在上传中，请稍等')
    return
  }

  // 构建给后端的 uploaded_files 参数 (带 relative_path, 供后端落库持久化)
  const uploadedPayload = filesReady.map((f) => ({
    name: f.name,
    file_type: f.file_type,
    is_image: f.isImage,
    relative_path: f.relative_path,
    full_content: f.full_content,
  }))

  // 用户消息里展示的文件 (normalizeFiles 统一命名, 刷新后后端返回的数据也能无缝展示)
  const displayFiles = normalizeFiles(filesReady.map((f) => ({
    name: f.name,
    file_type: f.file_type,
    is_image: f.isImage,
    isImage: f.isImage,
    relative_path: f.relative_path,
    persistUrl: f.persistUrl,
  })))

  let userMsg
  if (isRetry) {
    userMsg = retryMsg
    userMsg.failed = false
    userMsg.error = ''
  } else {
    input.value = ''
    nextTick(resetTextarea)
    userMsg = {
      role: 'user',
      content: query || '（查看上传的文件）',
      uploadedFiles: displayFiles,
      // 回答追问卡片时记住所回答的追问消息ID: 回答中断后重试仍能沿用原智能体
      replyTo: opts.replyTo || null,
    }
    messages.value.push(userMsg)
    // 清空 pendingFiles, 但保留 localUrl 让用户消息能继续展示图片
    pendingFiles.value = []
  }

  messages.value.push({ role: 'assistant', content: '', process: '', streaming: true })
  const target = messages.value[messages.value.length - 1]

  sending.value = true
  scrollToBottom()

  let raw = ''
  // 本轮失败原因(额度用尽/超时/网络等): 展示在重试条上, 刷新或 toast 消失后仍可读
  let errorInfo = null

  try {
    await streamChat({
      query,
      sessionId: currentId.value,
      uploadedFiles: uploadedPayload,
      replyTo: opts.replyTo || userMsg.replyTo || null,
      retryOf: isRetry ? userMsg.id || null : null,
      onEvent(event, data) {
        if (event === 'session') {
          currentId.value = data.session_id
          // 落库后的用户消息ID: 回答中断后重试要对准同一条消息, 不能重复落库
          if (!userMsg.id && data.user_message_id) userMsg.id = data.user_message_id
        } else if (event === 'chunk') {
          // kind: answer=最终回答正文 / thinking=思考过程 / demote=误发进回答的思考收回
          const kind = data.kind || 'answer'
          if (kind === 'thinking') {
            target.process = (target.process || '') + data.text
          } else if (kind === 'demote') {
            target.process = (target.process || '') + data.text
            target.content = ''
            raw = ''
          } else {
            target.content = (target.content || '') + data.text
            raw += data.text
          }
          scrollToBottom()
        } else if (event === 'itinerary') {
          // 结构化行程卡片: 后端已落库并生成分享令牌, 直接挂到当前消息上渲染
          target.itinerary = data
          scrollToBottom()
        } else if (event === 'clarify') {
          // 向用户追问: 挂上追问卡片等用户点选/填写, 本轮回答到此结束
          target.clarify = data
          scrollToBottom()
        } else if (event === 'error') {
          errorInfo = data
          showToast(data.message || '智能体执行出错')
        } else if (event === 'end') {
          const answer = data.answer || ''
          target.content = answer || raw
          // 后端下发的权威思考过程, 覆盖前端累积值, 避免流式期间的偏差
          if (data.process !== undefined) target.process = data.process
          // 追问卡片以 end 帧为准(含所属意图), 重复下发时保持一致
          if (data.clarify) target.clarify = data.clarify
          // 落库后的消息ID: 反馈按钮与追问卡片靠它定位
          if (data.message_id) target.id = data.message_id
          target.streaming = false
          scrollToBottom()
        }
      },
    })

    target.streaming = false
    // 没有任何正文/卡片: 说明本轮没有真正产出(超时/中断/服务异常), 标记失败以便重试
    if (!target.content && !target.itinerary && !target.clarify) {
      markTurnFailed(userMsg, target, errorInfo)
    }
    await refreshSessions()
  } catch (e) {
    target.streaming = false
    if (e.status === 401) {
      handleUnauthorized()
      return
    }
    showToast(e.message || '发送失败，请稍后重试')
    markTurnFailed(userMsg, target, errorInfo || { message: e.message || '' })
  } finally {
    sending.value = false
  }
}

/**
 * 一轮对话没有产出时收尾:
 * - 空的助手占位直接移除, 让最后一条回到用户消息, 便于点"重新发送"
 * - 已有部分内容(未落库)则保留气泡并标记 failed, 在该气泡下也能重试
 * - reason 为后端下发的失败原因, 挂在消息上供重试条持续展示
 */
function markTurnFailed(userMsg, target, errorInfo) {
  const reason = (errorInfo && errorInfo.message) || ''
  if (!target.id && !target.content && !target.itinerary && !target.clarify) {
    const idx = messages.value.indexOf(target)
    if (idx >= 0) messages.value.splice(idx, 1)
  } else {
    target.failed = true
    target.error = reason
  }
  if (userMsg) {
    userMsg.failed = true
    userMsg.error = reason
  }
}

// 哪些消息下方应展示"重新发送": 末尾未获回复的用户消息, 或标记失败的回答
function retryContext(m, i) {
  if (!m) return null
  if (m.role === 'user' && i === messages.value.length - 1) {
    return { userMsg: m }
  }
  if (m.role === 'assistant' && m.failed) {
    const prev = messages.value[i - 1]
    if (prev && prev.role === 'user') return { userMsg: prev }
  }
  return null
}

function showRetry(m, i) {
  return !sending.value && !!retryContext(m, i)
}

async function retryUser(m, i) {
  if (sending.value) return
  const ctx = retryContext(m, i)
  if (!ctx) return
  // 失败的回答气泡先移除再重发, 避免出现两个回答气泡
  if (m.role === 'assistant' && m.failed) {
    const idx = messages.value.indexOf(m)
    if (idx >= 0) messages.value.splice(idx, 1)
  }
  await send(ctx.userMsg.content, {
    replyTo: ctx.userMsg.replyTo || null,
    retryMsg: ctx.userMsg,
  })
}

// 追问卡片提交: 把用户的选择作为一条新的用户消息发回, 并带上追问消息ID
// (后端据此沿用提问的那个智能体, 不会把"两日游/带父母"误判成闲聊)
async function submitClarify(m, text) {
  if (!text || sending.value || !m.id) return
  await send(text, { replyTo: m.id })
}

// ============ 回答反馈 ============

function feedbackNote(m) {
  const fb = m.feedback
  if (!fb) return ''
  if (fb.rating === 1) return '已标记有用'
  const labels = (fb.reasons || [])
    .map((c) => FEEDBACK_REASONS.find((r) => r.code === c)?.label)
    .filter(Boolean)
  return labels.length ? `已记录：${labels.join('、')}` : '已记录，会据此补资料'
}

function openDislike(m) {
  if (activeFeedback.value === m) {
    activeFeedback.value = null
    return
  }
  activeFeedback.value = m
  // 之前踩过就回填已选原因, 让用户是在原答案上修改而不是重新填一遍
  draftReasons.value = m.feedback?.rating === -1 ? [...(m.feedback.reasons || [])] : []
  draftComment.value = m.feedback?.rating === -1 ? (m.feedback.comment || '') : ''
}

function toggleReason(code) {
  const i = draftReasons.value.indexOf(code)
  if (i >= 0) draftReasons.value.splice(i, 1)
  else if (draftReasons.value.length < 4) draftReasons.value.push(code)
}

async function submitFeedback(m, rating, reasons, comment) {
  if (!m.id) return
  savingFeedback.value = true
  try {
    const data = await feedbackApi.submit(m.id, { rating, reasons, comment })
    m.feedback = {
      rating: data.rating,
      reasons: data.reasons || [],
      comment: data.comment || '',
    }
    activeFeedback.value = null
    showToast(rating === 1 ? '已记录，谢谢反馈' : '已记录，我们会据此补充资料')
  } catch (e) {
    if (e.status === 401) handleUnauthorized()
    else showToast(e.message || '反馈提交失败')
  } finally {
    savingFeedback.value = false
  }
}

function rate(m, rating) {
  if (savingFeedback.value) return
  submitFeedback(m, rating, [], '')
}

function submitDislike(m) {
  if (savingFeedback.value) return
  submitFeedback(m, -1, [...draftReasons.value], draftComment.value.trim())
}

function resetTextarea() {
  if (textarea.value) textarea.value.style.height = 'auto'
}

function autoGrow(event) {
  const el = event.target
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 168)}px`
}

function scrollToBottom() {
  nextTick(() => {
    if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
  })
}

async function doLogout() {
  await logout()
  router.replace({ name: 'login' })
}

// 从「我的行程」跳来时定位到对应行程卡片并闪一下, 让用户一眼看到要编辑的内容
function focusItinerary(id) {
  const safeId = String(id).replace(/[^0-9]/g, '')
  if (!safeId) return
  nextTick(() => {
    const el = document.querySelector(`[data-itinerary-id="${safeId}"]`)
    if (!el) return
    el.scrollIntoView({ block: 'center', behavior: 'smooth' })
    el.classList.add('it-focus')
    setTimeout(() => el.classList.remove('it-focus'), 2400)
  })
}

onMounted(async () => {
  loadSeason()
  await refreshSessions()
  // 支持 /chat?session=xx&itinerary=yy: 从行程列表「继续编辑」进入时打开原会话并定位卡片
  const wantSession = Number(route.query.session) || null
  const exists = wantSession && sessions.value.some((s) => s.id === wantSession)
  if (exists) {
    await openSession(wantSession)
  } else if (sessions.value.length > 0) {
    await openSession(sessions.value[0].id)
  }
  if (route.query.itinerary) {
    focusItinerary(route.query.itinerary)
  }
  if (route.query.session || route.query.itinerary) {
    // 处理完清掉查询参数: 之后点「新对话」刷新不会又跳回旧会话
    router.replace({ name: 'chat' })
  }
})
</script>

<style scoped>
.shell {
  display: flex;
  height: 100vh;
  overflow: hidden;
  background: var(--bg);
}

/* ============ 侧边栏：浅灰面板 + 发丝分割，不再用深色色块 ============ */
.sidebar {
  width: 262px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  padding: 14px 10px 12px;
  color: var(--ink);
  background: var(--bg-sunken);
  border-right: 1px solid var(--line);
}

.side-head {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 4px 8px 0;
  margin-bottom: 14px;
}

.logo {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  color: var(--solid-fg);
  background: var(--solid);
}

.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.3;
}

.brand-text strong {
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0;
}

.brand-text span {
  font-size: 11px;
  color: var(--muted);
  letter-spacing: 0;
}

/* 新对话：近黑实心。产品界面里主动作就该是最稳的那颗按钮 */
.new-chat {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  width: 100%;
  padding: 9px 0;
  border-radius: var(--r-2);
  font-size: 13px;
  font-weight: 500;
  color: var(--solid-fg);
  background: var(--solid);
  transition: background var(--dur-1) ease;
}

.new-chat:hover {
  background: var(--solid-hover);
}

.nav-entry,
.admin-entry {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  width: 100%;
  margin-top: 6px;
  padding: 8px 0;
  border-radius: var(--r-2);
  font-size: 12.5px;
  font-weight: 500;
  color: var(--ink-soft);
  background: var(--bg);
  border: 1px solid var(--line);
  transition: background var(--dur-1) ease, border-color var(--dur-1) ease;
}

.nav-entry:hover,
.admin-entry:hover {
  background: var(--bg-hover);
  border-color: var(--line-strong);
}

.side-label {
  margin: 18px 8px 6px;
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0;
  color: var(--muted);
}

.sessions {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0 -2px;
  padding: 0 2px;
}

.empty-tip {
  margin: 8px;
  font-size: 12px;
  color: var(--muted);
  line-height: 1.65;
}

.session-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 9px;
  border-radius: var(--r-1);
  text-align: left;
  font-size: 13px;
  color: var(--ink-soft);
  transition: background var(--dur-1) ease, color var(--dur-1) ease;
}

.session-item:hover {
  background: var(--bg-hover);
  color: var(--ink);
}

/* 选中态：白卡片浮在浅灰面板上，靠明度差而不是色彩 */
.session-item.active {
  background: var(--bg);
  color: var(--ink);
  font-weight: 500;
  box-shadow: var(--shadow-sm);
}

.dot {
  width: 5px;
  height: 5px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--line-strong);
}

/* 橙色在这里第二次出现：只标记当前会话 */
.session-item.active .dot {
  background: var(--accent);
}

.title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.del {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  flex-shrink: 0;
  border-radius: var(--r-1);
  color: var(--faint);
  opacity: 0;
  transition: all var(--dur-1) ease;
}

.session-item:hover .del {
  opacity: 1;
}

.del:hover {
  background: var(--danger-soft);
  color: var(--danger);
}

.side-user {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-top: 10px;
  padding: 10px 6px 2px;
  border-top: 1px solid var(--line);
}

.user-avatar {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  font-size: 12px;
  font-weight: 600;
  color: var(--solid-fg);
  background: var(--solid);
}

.user-meta {
  flex: 1;
  display: flex;
  flex-direction: column;
  line-height: 1.35;
  overflow: hidden;
}

.user-meta strong {
  font-size: 12.5px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-meta span {
  font-size: 11px;
  color: var(--muted);
}

.logout {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: var(--r-1);
  color: var(--muted);
  transition: all var(--dur-1) ease;
}

.logout:hover {
  background: var(--bg-hover);
  color: var(--ink);
}

/* ============ 主区域 ============ */
.main {
  position: relative;
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: var(--bg);
}

.topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--line);
  background: var(--bg);
}

.menu {
  display: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: var(--r-1);
  color: var(--ink);
}

.menu:hover {
  background: var(--bg-hover);
}

.top-title {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.top-theme {
  margin-left: auto;
}

.top-title h1 {
  margin: 0;
  font-size: 14px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  color: var(--muted);
  flex-shrink: 0;
}

/* 唯一的绿色：在线状态。语义色就该只表达语义 */
.status i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ok);
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 24px 20px 16px;
  scroll-behavior: smooth;
}

/* 空态不做入场动画：它是每进一个会话都会看到的东西，动一次就够了 */
.hero {
  max-width: 720px;
  margin: 21vh auto 0;
  text-align: center;
}

@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
}

.eyebrow {
  margin: 0 0 12px;
  font-size: 11.5px;
  font-weight: 500;
  letter-spacing: 0;
  color: var(--muted);
}

.hero h2 {
  margin: 0 0 10px;
  font-size: clamp(22px, 2.6vw, 28px);
  font-weight: 600;
  letter-spacing: -0.02em;
}

.hero-sub {
  margin: 0 0 24px;
  font-size: 14px;
  color: var(--muted);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.chips button {
  padding: 8px 14px;
  font-size: 13px;
  color: var(--ink-soft);
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  transition: all var(--dur-1) ease;
}

.chips button:hover {
  color: var(--ink);
  background: var(--bg-hover);
  border-color: var(--line-strong);
}

/* 当季看点: 欢迎区的节庆/花季/时令快捷入口 */
.season-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 14px;
}

.season-label {
  font-size: 12px;
  color: var(--muted);
  margin-right: 2px;
}

.season-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  font-size: 12px;
  color: var(--teal-700, #0e7c6b);
  background: var(--teal-100, #e6f6f2);
  border: 1px solid transparent;
  border-radius: 999px;
  cursor: pointer;
  transition: all var(--dur-1) ease;
}

.season-chip em {
  font-style: normal;
  font-size: 10.5px;
  color: var(--muted);
}

.season-chip:hover {
  background: var(--card);
  border-color: var(--teal-700, #0e7c6b);
}

.msg {
  display: flex;
  gap: 10px;
  max-width: 820px;
  margin: 0 auto 20px;
  animation: rise 0.25s var(--ease-out) both;
}

.msg.user {
  flex-direction: row-reverse;
}

.msg-avatar {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  flex-shrink: 0;
  margin-top: 3px;
  border-radius: 7px;
  font-size: 11.5px;
  font-weight: 600;
}

.msg.assistant .msg-avatar {
  color: var(--solid-fg);
  background: var(--solid);
}

.msg.user .msg-avatar {
  color: var(--ink);
  background: var(--bg-hover);
}

.bubble-wrap {
  max-width: min(80%, 660px);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.msg.user .bubble-wrap {
  align-items: flex-end;
}

.bubble {
  padding: 10px 14px;
  border-radius: var(--r-3);
  font-size: 14px;
  line-height: 1.75;
}

/* 助手回答不再包一层白卡：像 ChatGPT 那样直接是正文，靠排版而不是容器区分 */
.msg.assistant .bubble {
  padding: 2px 0;
  background: transparent;
  border: 0;
  border-radius: 0;
}

.msg.user .bubble {
  color: var(--ink);
  background: var(--bg-hover);
  border-top-right-radius: var(--r-1);
}

/* 消息文本始终可选: 个别内嵌 webview/浏览器扩展会带入 user-select:none, 这里显式声明回来 */
.bubble,
.bubble .plain,
.bubble .md,
.process-body {
  user-select: text;
  -webkit-user-select: text;
  -webkit-touch-callout: default;
  cursor: text;
}

.msg-copy-row {
  display: flex;
  justify-content: flex-end;
}

.copy-btn {
  padding: 1px 8px;
  font-size: 11.5px;
  color: var(--muted);
  background: transparent;
  border: 1px solid transparent;
  border-radius: 999px;
  transition: color 0.15s, background 0.15s, border-color 0.15s;
}

.copy-btn:hover {
  color: var(--ink);
  background: var(--bg-hover);
  border-color: var(--line);
}

.copy-btn.done {
  color: var(--ok);
  background: var(--ok-soft);
}

.plain {
  margin: 0;
  white-space: pre-wrap;
}

.msg-files {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.msg-file {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  min-width: 0;
  max-width: 220px;
}

.msg-file.image {
  padding: 4px;
  flex-direction: column;
  align-items: stretch;
  max-width: 160px;
}

.msg-file img {
  max-width: 100%;
  max-height: 120px;
  border-radius: var(--r-1);
  object-fit: cover;
  display: block;
}

.doc-thumb {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: var(--r-1);
  color: var(--ink-soft);
  background: var(--bg-hover);
}

/* 用户气泡改成浅灰底之后，文件信息必须跟着转深色，否则白字看不见 */
.msg-file-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.3;
  color: var(--ink);
}

.msg-file-meta strong {
  font-size: 12px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.msg-file-meta span {
  font-size: 10.5px;
  color: var(--muted);
}

/* ============ 回答中断 / 重试 ============ */

.retry-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
  padding: 7px 12px;
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--muted);
  background: var(--bg);
  border: 1px dashed var(--line-strong);
  border-radius: var(--r-2);
}

.retry-msg {
  flex: 1;
  min-width: 0;
}

.retry-btn {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--accent-deep);
  background: var(--accent-soft);
  border-radius: var(--r-pill);
  transition: opacity var(--dur-1) ease;
  cursor: pointer;
}

.retry-btn:hover:not(:disabled) {
  opacity: 0.82;
}

.retry-btn:disabled {
  opacity: 0.45;
  cursor: default;
}

/* ============ 回答反馈 ============ */

.fb {
  margin-top: 2px;
}

.fb-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 26px;
}

.fb-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  font-size: 12px;
  color: var(--muted);
  background: transparent;
  border: 1px solid transparent;
  border-radius: 999px;
  transition: color 0.15s, background 0.15s, border-color 0.15s;
}

.fb-btn:hover {
  color: var(--ink);
  background: var(--bg-hover);
}

.fb-btn.on {
  color: var(--ink);
  background: var(--bg-hover);
  border-color: var(--line-strong);
}

/* 点踩选中用暖色, 与"有用"的绿色区分开, 一眼能看出态度 */
.fb-btn.on.down {
  color: var(--danger);
  background: var(--danger-soft);
  border-color: var(--line-strong);
}

.fb-btn:disabled {
  opacity: 0.6;
  cursor: default;
}

.fb-note {
  font-size: 12px;
  color: var(--muted);
  margin-left: 2px;
}

.fb-panel {
  margin-top: 8px;
  padding: 12px 13px;
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  max-width: 460px;
  animation: rise 0.18s ease both;
}

.fb-title {
  margin: 0 0 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink);
}

.fb-title span {
  font-weight: 400;
  color: var(--muted);
  margin-left: 6px;
}

.fb-reasons {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 9px;
}

.fb-chip {
  padding: 4px 10px;
  font-size: 12px;
  color: var(--muted);
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  transition: all var(--dur-1) ease;
}

.fb-chip:hover {
  border-color: var(--line-strong);
  color: var(--ink);
}

.fb-chip.on {
  color: var(--ink);
  background: var(--bg-hover);
  border-color: var(--line-strong);
}

.fb-input {
  width: 100%;
  padding: 7px 9px;
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--ink);
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-1);
  resize: vertical;
}

.fb-input:focus {
  outline: none;
  border-color: var(--ink);
}

.fb-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 9px;
}

.fb-cancel {
  padding: 5px 12px;
  font-size: 12.5px;
  color: var(--muted);
  background: transparent;
  border-radius: var(--r-1);
}

.fb-cancel:hover {
  background: var(--bg-hover);
}

.fb-submit {
  padding: 5px 14px;
  font-size: 12.5px;
  color: var(--solid-fg);
  background: var(--solid);
  border-radius: var(--r-1);
}

.fb-submit:disabled {
  opacity: 0.6;
  cursor: default;
}

/* 思考过程：虚线框太"文档"，改成浅底块 */
.process {
  font-size: 12px;
  color: var(--muted);
  background: var(--bg-sunken);
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  padding: 8px 12px;
}

.process summary {
  cursor: pointer;
  user-select: none;
  font-weight: 500;
  color: var(--ink-soft);
}

.thinking-live {
  font-weight: 400;
  color: var(--muted);
  animation: pulse 1.4s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 0.45; }
  50% { opacity: 1; }
}

.process-body {
  margin-top: 8px;
  white-space: pre-wrap;
  line-height: 1.7;
  max-height: 220px;
  overflow-y: auto;
  color: var(--muted);
}

/* ============ 输入区 ============ */
.composer {
  padding: 10px 20px 14px;
}

.file-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  max-width: 820px;
  margin: 0 auto 8px;
}

.file-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px 6px 6px;
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  min-width: 0;
  max-width: 260px;
  animation: rise 0.2s var(--ease-out) both;
}

.file-chip.uploading {
  opacity: 0.7;
}

.chip-thumb {
  position: relative;
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: var(--r-1);
  color: var(--ink-soft);
  background: var(--bg-hover);
  overflow: hidden;
}

.chip-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.chip-spinner {
  position: absolute;
  inset: 0;
  border-radius: inherit;
  border: 2px solid transparent;
  border-top-color: var(--ink);
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.chip-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
  line-height: 1.3;
}

.chip-name {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chip-type {
  font-size: 11px;
  color: var(--muted);
}

.chip-del {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  color: var(--faint);
  font-size: 14px;
  line-height: 1;
  transition: all var(--dur-1) ease;
}

.chip-del:hover {
  color: var(--danger);
  background: var(--danger-soft);
}

/* 输入框：一整个白底圆角块，聚焦时只变边框和一圈极淡的光 */
.composer-box {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  max-width: 820px;
  margin: 0 auto;
  padding: 6px 6px 6px 12px;
  background: var(--bg);
  border: 1px solid var(--line-strong);
  border-radius: var(--r-3);
  box-shadow: var(--shadow-sm);
  transition: border-color var(--dur-1) ease, box-shadow var(--dur-1) ease;
}

.composer-box:focus-within {
  border-color: var(--ink);
  box-shadow: 0 0 0 3px rgba(26, 26, 24, 0.07);
}

.attach {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border-radius: var(--r-1);
  color: var(--muted);
  transition: all var(--dur-1) ease;
}

.attach:hover {
  color: var(--ink);
  background: var(--bg-hover);
}

.composer-box textarea {
  flex: 1;
  resize: none;
  border: none;
  outline: none;
  padding: 7px 0;
  max-height: 168px;
  font-size: 14px;
  line-height: 1.65;
  background: transparent;
}

.composer-box textarea::placeholder {
  color: var(--faint);
}

.send {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border-radius: var(--r-2);
  color: var(--solid-fg);
  background: var(--solid);
  transition: background var(--dur-1) ease, opacity var(--dur-1) ease;
}

.send:hover:not(:disabled) {
  background: var(--solid-hover);
}

.send:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.footnote {
  max-width: 820px;
  margin: 8px auto 0;
  text-align: center;
  font-size: 11px;
  color: var(--faint);
}

.footnote .char-count {
  margin-left: 6px;
  font-variant-numeric: tabular-nums;
}

.footnote .char-count.limit {
  color: var(--danger);
}

/* ============ 提示 ============ */
.toast {
  position: absolute;
  left: 50%;
  bottom: 108px;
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

.mask {
  display: none;
}

/* 从「我的行程」定位过来时, 行程卡片用一圈淡粉外扩提示, 2.4s 后消失 */
.it-focus {
  animation: itFocus 2.4s var(--ease-out);
}

@keyframes itFocus {
  0%,
  55% {
    box-shadow: 0 0 0 3px var(--accent-soft), 0 0 0 1.5px var(--accent);
  }
  100% {
    box-shadow: 0 0 0 3px transparent, 0 0 0 1.5px transparent;
  }
}

/* ============ 响应式 ============ */
@media (max-width: 860px) {
  .sidebar {
    position: fixed;
    z-index: 30;
    top: 0;
    bottom: 0;
    left: 0;
    transform: translateX(-100%);
    transition: transform 0.24s ease;
    box-shadow: 0 0 40px rgba(0, 0, 0, 0.28);
  }

  .sidebar.open {
    transform: translateX(0);
  }

  .mask {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 20;
    background: var(--scrim);
    backdrop-filter: blur(2px);
  }

  .menu {
    display: grid;
  }

  .messages {
    padding: 22px 14px 12px;
  }

  .composer {
    padding: 10px 12px 14px;
  }

  .bubble-wrap {
    max-width: 86%;
  }

  .hero {
    margin-top: 5vh;
  }
}
</style>
