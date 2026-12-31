<template>
  <div class="trips-shell">
    <header class="topbar">
      <button class="back" type="button" @click="router.push('/chat')">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M15 18l-6-6 6-6" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        返回对话
      </button>
      <div class="top-title">
        <h1>我的行程</h1>
        <span v-if="!loading && !error" class="count">{{ countText }}</span>
      </div>
      <div v-if="!loading && !error && trips.length" class="search-wrap">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="11" cy="11" r="7" />
          <path d="M20 20l-3.5-3.5" stroke-linecap="round" />
        </svg>
        <input
          v-model.trim="keyword"
          class="search"
          type="search"
          maxlength="40"
          placeholder="搜索标题、景点或日期"
          aria-label="搜索行程"
        />
      </div>
      <ThemeToggle class="top-theme" />
    </header>

    <main class="content">
      <div v-if="loading" class="state">正在加载行程…</div>

      <div v-else-if="error" class="state">
        <p class="state-title">{{ error }}</p>
        <button class="btn ghost" type="button" @click="load">重新加载</button>
      </div>

      <div v-else-if="trips.length === 0" class="empty-card">
        <div class="empty-icon" aria-hidden="true">
          <svg viewBox="0 0 48 48" width="30" height="30" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M9 12h30v26H9z" />
            <path d="M9 20h30M17 8v8M31 8v8" />
            <path d="M15 27h6M15 32h10" />
          </svg>
        </div>
        <h2>还没有保存的行程</h2>
        <p>在对话里说出天数和偏好，AI 生成的行程卡片会自动收进这里，随时回来编辑、导出或分享。</p>
        <button class="btn primary" type="button" @click="router.push('/chat')">去规划一份</button>
      </div>

      <div v-else-if="filtered.length === 0" class="state">
        <p class="state-title">没有找到包含「{{ keyword }}」的行程</p>
        <button class="btn ghost" type="button" @click="keyword = ''">清除搜索</button>
      </div>

      <div v-else class="grid">
        <article v-for="t in filtered" :key="t.id" class="trip-card">
          <header class="trip-head">
            <h2 class="trip-title" :title="t.title">{{ t.title }}</h2>
            <p class="trip-sub">
              {{ t.dayCount }} 天 · {{ t.itemCount }} 项安排
              <span v-if="isEdited(t)" class="edited">· 已编辑</span>
            </p>
          </header>

          <div class="trip-days">
            <div v-for="d in t.days.slice(0, 3)" :key="d.day" class="day-row">
              <span class="day-no">Day {{ d.day }}</span>
              <span class="day-text">{{ dayLine(d) }}</span>
            </div>
            <div v-if="t.days.length > 3" class="day-more">还有 {{ t.days.length - 3 }} 天</div>
            <div v-if="t.days.length === 0" class="day-more">暂无安排</div>
          </div>

          <footer class="trip-foot">
            <span class="trip-time">{{ timeLabel(t) }}</span>
            <div class="trip-actions">
              <button class="btn ghost danger-text" type="button" :disabled="busyId === t.id" @click="remove(t)">
                删除
              </button>
              <button class="btn ghost" type="button" @click="openShare(t)">分享页</button>
              <button class="btn primary" type="button" @click="openInChat(t)">继续编辑</button>
            </div>
          </footer>
        </article>
      </div>
    </main>

    <transition name="fade">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </transition>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { itineraryApi } from '../api'
import ThemeToggle from '../components/ThemeToggle.vue'

const router = useRouter()

const trips = ref([])
const loading = ref(true)
const error = ref('')
const keyword = ref('')
const busyId = ref(null)
const toast = ref('')
let toastTimer = null

const countText = computed(() =>
  keyword.value && filtered.value.length !== trips.value.length
    ? `${filtered.value.length} / ${trips.value.length} 份`
    : `共 ${trips.value.length} 份`
)

// 列表数据量很小(个人行程), 本地过滤即时响应; 字段与后端摘要一致
const filtered = computed(() => {
  const kw = keyword.value.toLowerCase()
  if (!kw) return trips.value
  return trips.value.filter((t) => searchText(t).includes(kw))
})

function searchText(t) {
  const parts = [t.title || '']
  for (const d of t.days || []) {
    parts.push(d.theme || '', d.date || '')
    for (const title of d.titles || []) parts.push(title)
  }
  return parts.join(' ').toLowerCase()
}

function dayLine(d) {
  const parts = []
  if (d.theme) parts.push(d.theme)
  const titles = d.titles || []
  if (titles.length) parts.push(titles.join('、'))
  return parts.join(' · ') || '暂无安排'
}

function isEdited(t) {
  return !!(t.updatedAt && t.createdAt && t.updatedAt !== t.createdAt)
}

function timeLabel(t) {
  const s = (isEdited(t) ? t.updatedAt : t.createdAt) || ''
  return s ? `更新于 ${s.slice(0, 16)}` : ''
}

function showToast(message) {
  toast.value = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toast.value = ''), 2600)
}

function handleError(e, fallback) {
  if (e?.status === 401) {
    router.replace({ name: 'login', query: { redirect: '/trips' } })
    return
  }
  showToast(e?.message || fallback)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    trips.value = await itineraryApi.list()
  } catch (e) {
    if (e?.status === 401) {
      handleError(e)
      return
    }
    error.value = e?.message || '加载行程失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

function openInChat(t) {
  if (t.sessionId) {
    router.push({ name: 'chat', query: { session: t.sessionId, itinerary: t.id } })
  } else {
    router.push({ name: 'chat' })
  }
}

function openShare(t) {
  if (!t.shareToken) {
    showToast('这份行程暂时没有分享链接')
    return
  }
  const href = router.resolve({ name: 'share', params: { token: t.shareToken } }).href
  window.open(href, '_blank', 'noopener')
}

async function remove(t) {
  if (busyId.value) return
  const ok = window.confirm(`删除行程「${t.title}」？删除后不可恢复，已发出的分享链接也会失效。`)
  if (!ok) return
  busyId.value = t.id
  try {
    await itineraryApi.remove(t.id)
    trips.value = trips.value.filter((x) => x.id !== t.id)
    showToast('行程已删除')
  } catch (e) {
    if (e?.status === 404) {
      // 已在别处删除: 直接从列表移除, 保持界面与数据一致
      trips.value = trips.value.filter((x) => x.id !== t.id)
      showToast('这份行程已不存在')
    } else {
      handleError(e, '删除失败，请稍后重试')
    }
  } finally {
    busyId.value = null
  }
}

onMounted(load)
</script>

<style scoped>
.trips-shell {
  min-height: 100vh;
  background: var(--bg);
  display: flex;
  flex-direction: column;
}

.topbar {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 24px;
  border-bottom: 1px solid var(--line);
  background: var(--bg);
  position: sticky;
  top: 0;
  z-index: 5;
}

.back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px 6px 6px;
  border-radius: var(--r-2);
  font-size: 13px;
  color: var(--ink-soft);
  transition: background var(--dur-1) ease, color var(--dur-1) ease;
}

.back:hover {
  background: var(--bg-hover);
  color: var(--ink);
}

.top-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex: 1;
  min-width: 0;
}

.top-title h1 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
}

.count {
  font-size: 12.5px;
  color: var(--muted);
}

.search-wrap {
  display: flex;
  align-items: center;
  gap: 7px;
  width: min(280px, 42vw);
  padding: 7px 11px;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--card);
  color: var(--muted);
  transition: border-color var(--dur-1) ease, box-shadow var(--dur-1) ease;
}

.search-wrap:focus-within {
  border-color: var(--water);
  box-shadow: 0 0 0 3px var(--water-soft);
}

.search {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: 13px;
  color: var(--ink);
}

.search::placeholder {
  color: var(--faint);
}

.content {
  width: min(1040px, 100% - 40px);
  margin: 0 auto;
  padding: 26px 0 56px;
}

.state {
  text-align: center;
  padding: 72px 20px;
  color: var(--muted);
  font-size: 14px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
}

.state-title {
  margin: 0;
  color: var(--ink-soft);
}

.empty-card {
  max-width: 460px;
  margin: 40px auto 0;
  padding: 40px 34px 36px;
  text-align: center;
  background: var(--card);
  border: 1px dashed var(--line-strong);
  border-radius: var(--r-3);
}

.empty-icon {
  width: 56px;
  height: 56px;
  margin: 0 auto 16px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--water-soft);
  color: var(--water-deep);
}

.empty-card h2 {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 600;
}

.empty-card p {
  margin: 0 0 22px;
  font-size: 13px;
  line-height: 1.75;
  color: var(--muted);
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(400px, 1fr));
  gap: 16px;
}

.trip-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 18px 14px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  box-shadow: var(--shadow-sm);
  transition: box-shadow var(--dur-2) ease, border-color var(--dur-2) ease;
}

.trip-card:hover {
  border-color: var(--line-strong);
  box-shadow: var(--shadow-md);
}

.trip-head {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.trip-title {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trip-sub {
  margin: 0;
  font-size: 12.5px;
  color: var(--muted);
}

.edited {
  color: var(--water-deep);
}

.trip-days {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 11px 12px;
  background: var(--bg-paper);
  border-radius: var(--r-2);
}

.day-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 12.5px;
  line-height: 1.55;
  min-width: 0;
}

.day-no {
  flex-shrink: 0;
  font-weight: 600;
  color: var(--water-deep);
  font-variant-numeric: tabular-nums;
}

.day-text {
  color: var(--ink-soft);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.day-more {
  font-size: 12px;
  color: var(--muted);
}

.trip-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: auto;
}

.trip-time {
  font-size: 11.5px;
  color: var(--muted);
}

.trip-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 6px 12px;
  border-radius: var(--r-2);
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1.4;
  transition: background var(--dur-1) ease, border-color var(--dur-1) ease, color var(--dur-1) ease;
}

.btn:disabled {
  opacity: 0.55;
  cursor: default;
}

.btn.primary {
  background: var(--solid);
  color: var(--solid-fg);
}

.btn.primary:hover:not(:disabled) {
  background: var(--solid-hover);
}

.btn.ghost {
  background: transparent;
  border: 1px solid var(--line);
  color: var(--ink-soft);
}

.btn.ghost:hover:not(:disabled) {
  background: var(--bg-hover);
  border-color: var(--line-strong);
  color: var(--ink);
}

.btn.danger-text:hover:not(:disabled) {
  background: var(--danger-soft);
  border-color: var(--line-strong);
  color: var(--danger);
}

.toast {
  position: fixed;
  left: 50%;
  bottom: 32px;
  transform: translateX(-50%);
  padding: 9px 16px;
  border-radius: var(--r-2);
  background: var(--toast-bg);
  color: var(--toast-fg);
  font-size: 13px;
  box-shadow: var(--shadow-lg);
  z-index: 20;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

@media (max-width: 760px) {
  .topbar {
    flex-wrap: wrap;
    padding: 12px 14px;
    gap: 8px 10px;
  }

  .top-title {
    order: 1;
  }

  .top-theme {
    order: 2;
  }

  .search-wrap {
    order: 3;
    width: 100%;
  }

  .content {
    width: calc(100% - 24px);
    padding-top: 18px;
  }

  .grid {
    grid-template-columns: 1fr;
    gap: 12px;
  }

  .trip-card {
    padding: 15px 14px 12px;
  }
}
</style>
