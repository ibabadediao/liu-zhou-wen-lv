<template>
  <div class="it-card">
    <div class="it-head">
      <div class="it-head-main">
        <input
          v-if="editing"
          v-model="draft.title"
          class="e-title-main"
          maxlength="120"
          placeholder="行程标题"
        />
        <h3 v-else class="it-title">{{ view.title }}</h3>
        <p class="it-sub">
          {{ dayCount }} 天 · {{ itemCount }} 项安排
          <span v-if="edited" class="it-edited">· 已编辑</span>
        </p>
      </div>
      <div class="it-head-side">
        <button
          v-if="!editing"
          class="it-mini it-map-toggle"
          type="button"
          :aria-pressed="viewMode === 'map'"
          @click="toggleMap"
        >
          <svg v-if="viewMode === 'map'" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" stroke-linecap="round" />
          </svg>
          <svg v-else viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M12 21s7-5.5 7-11a7 7 0 1 0-14 0c0 5.5 7 11 7 11z" stroke-linejoin="round" />
            <circle cx="12" cy="10" r="2.6" />
          </svg>
          {{ viewMode === 'map' ? '行程' : '地图' }}
        </button>
        <button v-if="editable && !editing" class="it-mini" type="button" @click="startEdit">
          编辑
        </button>
        <span class="it-tag">行程卡片</span>
      </div>
    </div>

    <ItineraryMap v-if="viewMode === 'map'" :itinerary="itinerary" :share="shareMode" />

    <template v-if="viewMode === 'list'">
    <div v-for="(d, di) in view.days" :key="di" class="it-day">
      <div class="it-day-head">
        <span class="it-day-no">Day {{ d.day }}</span>
        <template v-if="editing">
          <input
            v-model="d.theme"
            class="e-day-theme"
            maxlength="60"
            placeholder="这一天的主线，如：山水 + 夜市"
          />
          <input v-model="d.date" class="e-day-date" type="date" />
          <button
            class="e-day-del"
            type="button"
            :disabled="view.days.length <= 1"
            @click="removeDay(di)"
          >
            删除这天
          </button>
        </template>
        <template v-else>
          <span v-if="d.theme" class="it-day-theme">{{ d.theme }}</span>
          <span class="it-day-date">{{ dateLabel(dayDates[di]) }}</span>
        </template>
      </div>

      <ul class="it-list">
        <li
          v-for="(it, idx) in d.items"
          :key="idx"
          class="it-item"
          :class="{ 'is-edit': editing }"
        >
          <template v-if="!editing">
            <span class="it-time">{{ it.time || '—' }}</span>
            <span class="it-kind" :class="'k-' + kindClass(it.kind)">{{ it.kind || '安排' }}</span>
            <div class="it-main">
              <span class="it-name">{{ it.title }}</span>
              <span v-if="detailOf(it)" class="it-detail">{{ detailOf(it) }}</span>
            </div>
          </template>

          <template v-else>
            <div class="e-row">
              <input v-model="it.time" class="e-time" maxlength="20" placeholder="09:00" />
              <input
                v-model="it.kind"
                class="e-kind"
                list="it-kind-options"
                maxlength="12"
                placeholder="类型"
              />
              <input v-model="it.title" class="e-name" maxlength="200" placeholder="安排内容" />
              <div class="e-ops">
                <button
                  type="button"
                  title="上移"
                  :disabled="idx === 0"
                  @click="moveItem(di, idx, -1)"
                >↑</button>
                <button
                  type="button"
                  title="下移"
                  :disabled="idx === d.items.length - 1"
                  @click="moveItem(di, idx, 1)"
                >↓</button>
                <button type="button" class="danger" title="删除这一项" @click="removeItem(di, idx)">
                  ✕
                </button>
              </div>
            </div>
            <button type="button" class="e-toggle" @click="toggle(di, idx)">
              {{ isOpen(di, idx) ? '收起细节' : '时长 / 交通 / 备注' }}
            </button>
            <div v-if="isOpen(di, idx)" class="e-detail">
              <div class="e-row">
                <input v-model="it.duration" class="e-half" maxlength="40" placeholder="时长 如 1.5小时" />
                <input v-model="it.cost" class="e-half" maxlength="40" placeholder="费用 如 人均30元" />
              </div>
              <input v-model="it.transport" class="e-full" maxlength="200" placeholder="交通方式" />
              <textarea
                v-model="it.note"
                class="e-note"
                rows="2"
                maxlength="1000"
                placeholder="备注 / 提醒"
              ></textarea>
            </div>
          </template>
        </li>
      </ul>

      <button v-if="editing" type="button" class="it-add" @click="addItem(di)">
        + 添加一项安排
      </button>
    </div>

    <button v-if="editing" type="button" class="it-add it-add-day" @click="addDay">
      + 增加一天
    </button>

    <div v-if="view.tips || editing" class="it-tips">
      <div class="it-tips-title">实用贴士</div>
      <textarea
        v-if="editing"
        v-model="draft.tips"
        class="e-tips"
        rows="3"
        maxlength="4000"
        placeholder="天气、预约、预算、备选方案…"
      ></textarea>
      <ul v-else class="it-tips-body">
        <li v-for="(t, i) in tipLines" :key="i" class="it-tip">
          <strong v-if="t.label" class="it-tip-label">{{ t.label }}：</strong>
          <span class="it-tip-text">{{ t.text }}</span>
        </li>
      </ul>
    </div>
    </template>

    <div class="it-actions">
      <template v-if="editing">
        <button class="it-btn it-btn-primary" type="button" :disabled="saving" @click="save">
          {{ saving ? '保存中…' : '保存修改' }}
        </button>
        <button class="it-btn" type="button" :disabled="saving" @click="cancel">取消</button>
        <button class="it-btn" type="button" @click="sortByTime">按时间排序</button>
        <span v-if="error" class="it-hint it-hint-error">{{ error }}</span>
        <span v-else-if="dirty" class="it-hint">有未保存的修改</span>
      </template>
      <template v-else>
        <button class="it-btn" type="button" @click="exportPdf">导出 PDF</button>
        <button class="it-btn" type="button" @click="exportIcs">加入日历</button>
        <button v-if="view.shareToken" class="it-btn" type="button" @click="copyShare">
          复制分享链接
        </button>
        <span v-if="savedHint" class="it-hint it-hint-ok">已保存</span>
      </template>
    </div>

    <datalist id="it-kind-options">
      <option v-for="k in KIND_OPTIONS" :key="k" :value="k" />
    </datalist>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { itineraryApi } from '../api'
import ItineraryMap from './ItineraryMap.vue'

const props = defineProps({
  itinerary: { type: Object, required: true },
  // 只有本人会话里的卡片可改; 分享页传 false, 保持只读
  editable: { type: Boolean, default: false },
  // 分享页传 true: 地图走免登录分享令牌接口
  shareMode: { type: Boolean, default: false },
})
const emit = defineEmits(['updated'])

const KIND_OPTIONS = ['景点', '美食', '交通', '住宿', '体验']
const KIND_MAP = {
  景点: 'sight',
  美食: 'food',
  交通: 'move',
  住宿: 'stay',
  体验: 'exp',
}

const editing = ref(false)
// list: 行程列表; map: 路线地图(仅查看态可用)
const viewMode = ref('list')
const saving = ref(false)
const draft = ref(null)
const error = ref('')
const savedHint = ref(false)
// 展开细节的项, 键为 "天序-项序"; 用对象而非 Set, 便于整体重置
const openMap = ref({})

/** 编辑态显示草稿, 只读态直接显示入参, 导出/日历都跟随当前所见 */
const view = computed(() => (editing.value ? draft.value : props.itinerary))

const dayCount = computed(() => view.value.days?.length || 0)
const itemCount = computed(
  () => (view.value.days || []).reduce((n, d) => n + (d.items?.length || 0), 0)
)
// 卡片与日历共用同一套日期推导, 避免"卡片没日期、日历却排到某天"的错位
const dayDates = computed(() => resolveDayDates())

/** 贴士按行拆成独立条目: 冒号前的短标签(如"天气""闭馆提醒")单独加粗, 其余为正文 */
const tipLines = computed(() => {
  // 兼容旧数据里字面量 \n
  const raw = String(view.value.tips || '').replace(/\\n/g, '\n')
  return raw
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean)
    .map((line) => {
      const m = line.match(/^([^：:]{1,10})[：:]\s*(.+)$/)
      return m ? { label: m[1], text: m[2] } : { label: '', text: line }
    })
})

const edited = computed(
  () => !!props.itinerary.updatedAt && props.itinerary.updatedAt !== props.itinerary.createdAt
)

// 有未保存改动时提示; 只比对可编辑字段, 避免 updatedAt 变化被误判成脏数据
const dirty = computed(() => {
  if (!editing.value) return false
  return snapshot(draft.value) !== snapshot(props.itinerary)
})

function snapshot(it) {
  const data = {
    title: it?.title || '',
    tips: it?.tips || '',
    days: (it?.days || []).map((d) => ({
      date: d.date || '',
      theme: d.theme || '',
      items: (d.items || []).map((x) => [
        x.time || '', x.title || '', x.kind || '',
        x.duration || '', x.transport || '', x.note || '', x.cost || '',
      ]),
    })),
  }
  return JSON.stringify(data)
}

function buildDraft(it) {
  return {
    id: it.id,
    title: it.title || '',
    tips: it.tips || '',
    shareToken: it.shareToken,
    days: (it.days || []).map((d, i) => ({
      day: i + 1,
      date: d.date || '',
      theme: d.theme || '',
      items: (d.items || []).map((x) => ({
        time: x.time || '',
        title: x.title || '',
        kind: x.kind || '',
        duration: x.duration || '',
        transport: x.transport || '',
        note: x.note || '',
        cost: x.cost || '',
      })),
    })),
  }
}

function startEdit() {
  // 地图视图只读, 进入编辑先切回列表
  viewMode.value = 'list'
  draft.value = buildDraft(props.itinerary)
  openMap.value = {}
  error.value = ''
  savedHint.value = false
  editing.value = true
}

function toggleMap() {
  if (editing.value) return
  viewMode.value = viewMode.value === 'map' ? 'list' : 'map'
}

function cancel() {
  editing.value = false
  draft.value = null
  error.value = ''
}

// 切换到另一张行程(如翻历史会话)时才重置状态;
// 保存成功后父组件也会替换数据, 此处不能把"已保存"提示一并清掉
watch(
  () => props.itinerary?.id,
  () => {
    editing.value = false
    viewMode.value = 'list'
    draft.value = null
    savedHint.value = false
    error.value = ''
  }
)

function toggle(di, idx) {
  const key = `${di}-${idx}`
  openMap.value = { ...openMap.value, [key]: !openMap.value[key] }
}

function isOpen(di, idx) {
  return !!openMap.value[`${di}-${idx}`]
}

function addItem(di) {
  draft.value.days[di].items.push({
    time: '', title: '', kind: '景点',
    duration: '', transport: '', note: '', cost: '',
  })
  // 新增项默认展开细节, 省得用户再点一次
  openMap.value = { ...openMap.value, [`${di}-${draft.value.days[di].items.length - 1}`]: true }
}

function removeItem(di, idx) {
  draft.value.days[di].items.splice(idx, 1)
}

function moveItem(di, idx, delta) {
  const items = draft.value.days[di].items
  const target = idx + delta
  if (target < 0 || target >= items.length) return
  const [moved] = items.splice(idx, 1)
  items.splice(target, 0, moved)
}

function addDay() {
  const days = draft.value.days
  days.push({ day: days.length + 1, date: '', theme: '', items: [] })
}

function removeDay(di) {
  if (draft.value.days.length <= 1) return
  draft.value.days.splice(di, 1)
  draft.value.days.forEach((d, i) => { d.day = i + 1 })
}

function sortByTime() {
  const key = (it) => {
    const hm = parseHM(it.time)
    return hm ? hm[0] * 60 + hm[1] : 24 * 60 + 1
  }
  draft.value.days.forEach((d) => {
    // 无时间的项排到最后, 且保持相对顺序
    d.items = d.items
      .map((it, i) => ({ it, i }))
      .sort((a, b) => key(a.it) - key(b.it) || a.i - b.i)
      .map((x) => x.it)
  })
}

async function save() {
  if (saving.value) return
  if (!draft.value.id) {
    error.value = '这份行程还没保存到云端，无法修改'
    return
  }
  if (!draft.value.days.some((d) => d.items.length)) {
    error.value = '至少要保留一项安排'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const saved = await itineraryApi.update(draft.value.id, {
      title: draft.value.title,
      days: draft.value.days,
      tips: draft.value.tips,
    })
    editing.value = false
    draft.value = null
    savedHint.value = true
    emit('updated', saved)
  } catch (e) {
    if (e.status === 401) {
      error.value = '登录已过期，请重新登录后再保存'
    } else {
      error.value = e.message || '保存失败，请稍后重试'
    }
  } finally {
    saving.value = false
  }
}

function kindClass(kind) {
  return KIND_MAP[kind] || 'other'
}

function detailOf(item) {
  // cost 为 "0" 时多半是免费, 与 note 里的"免费"重复, 跳过
  const cost = item.cost && String(item.cost).trim() !== '0' ? String(item.cost).trim() : ''
  const note = String(item.note || '').trim()
  const parts = [item.duration, item.transport, note]
  // note 里已经写明费用时不再追加, 否则会出现"…免费 · 免费"这种重复
  if (cost && !note.includes(cost)) parts.push(cost)
  return parts.filter(Boolean).join(' · ')
}

function pad(n) {
  return String(n).padStart(2, '0')
}

function parseHM(time) {
  const m = /^(\d{1,2})[:：](\d{2})/.exec((time || '').trim())
  if (!m) return null
  const h = Number(m[1])
  const mi = Number(m[2])
  if (h > 23 || mi > 59) return null
  return [h, mi]
}

/** 把 "2小时"/"1 小时 15 分钟"/"30分钟" 解析成秒 */
function parseDurationSeconds(text) {
  const s = text || ''
  const h = /(\d+(?:\.\d+)?)\s*(?:小时|h)/i.exec(s)
  const m = /(\d+)\s*(?:分钟|min)/i.exec(s)
  const total = (h ? Number(h[1]) * 60 : 0) + (m ? Number(m[1]) : 0)
  return total > 0 ? Math.round(total * 60) : 3600
}

/**
 * 解析每一天对应的真实日期:
 * 以第一个带具体日期的天为锚点, 其余天按序号顺延;
 * 整天都没日期时从今天起算, 这样"加入日历"不会把所有事项堆到同一天
 */
function resolveDayDates() {
  const days = view.value.days || []
  const parsed = days.map((d) => {
    const p = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec((d.date || '').trim())
    return p ? new Date(Number(p[1]), Number(p[2]) - 1, Number(p[3])) : null
  })
  const anchorIdx = parsed.findIndex(Boolean)
  let base
  if (anchorIdx >= 0) {
    base = parsed[anchorIdx]
  } else {
    base = new Date()
    base.setHours(0, 0, 0, 0)
  }
  const offset = anchorIdx >= 0 ? anchorIdx : 0
  return parsed.map((d, i) => {
    if (d) return d
    const t = new Date(base.getTime())
    t.setDate(t.getDate() + (i - offset))
    return t
  })
}

function dateLabel(d) {
  return `${d.getMonth() + 1}月${d.getDate()}日`
}

function toIcsDate(d) {
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}`
}

function toIcsDateTime(d, h, m) {
  return `${toIcsDate(d)}T${pad(h)}${pad(m)}00`
}

function escapeIcs(text) {
  return String(text || '')
    .replace(/\\/g, '\\\\')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,')
    .replace(/\r?\n/g, '\\n')
}

function buildIcs() {
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Liuzhou Tourism Agent//Itinerary//CN',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
  ]
  const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '')
  const dates = resolveDayDates()
  let seq = 0

  ;(view.value.days || []).forEach((day, di) => {
    const date = dates[di]
    ;(day.items || []).forEach((item) => {
      seq += 1
      const hm = parseHM(item.time)
      const desc = detailOf(item)
      lines.push('BEGIN:VEVENT')
      lines.push(`UID:itinerary-${view.value.id || 'local'}-${seq}@liuzhou`)
      lines.push(`DTSTAMP:${stamp}`)
      if (hm) {
        const start = new Date(date.getFullYear(), date.getMonth(), date.getDate(), hm[0], hm[1])
        // parseDurationSeconds 返回秒, Date 需要毫秒
        const end = new Date(start.getTime() + parseDurationSeconds(item.duration) * 1000)
        lines.push(`DTSTART:${toIcsDateTime(start, start.getHours(), start.getMinutes())}`)
        lines.push(`DTEND:${toIcsDateTime(end, end.getHours(), end.getMinutes())}`)
      } else {
        // 没有具体时刻 => 记为全天事项, 只占日期
        const next = new Date(date.getTime() + 86400000)
        lines.push(`DTSTART;VALUE=DATE:${toIcsDate(date)}`)
        lines.push(`DTEND;VALUE=DATE:${toIcsDate(next)}`)
      }
      const title = [day.theme, item.title].filter(Boolean).join(' · ')
      lines.push(`SUMMARY:${escapeIcs(title)}`)
      if (desc) lines.push(`DESCRIPTION:${escapeIcs(desc)}`)
      if (item.title) lines.push(`LOCATION:${escapeIcs(item.title)}`)
      lines.push('END:VEVENT')
    })
  })

  lines.push('END:VCALENDAR')
  return lines.join('\r\n')
}

function download(filename, content, mime) {
  const blob = new Blob([content], { type: `${mime};charset=utf-8` })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function safeFileName() {
  return (view.value.title || '柳州行程').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 40)
}

function exportIcs() {
  // 加 BOM 让部分日历客户端正确识别 UTF-8 中文
  download(`${safeFileName()}.ics`, `\ufeff${buildIcs()}`, 'text/calendar')
}

function buildPrintableHtml() {
  const rows = (view.value.days || [])
    .map((day, di) => {
      const items = (day.items || [])
        .map(
          (it) => `
          <tr>
            <td class="t">${escapeHtml(it.time || '—')}</td>
            <td class="k">${escapeHtml(it.kind || '')}</td>
            <td>
              <div class="n">${escapeHtml(it.title || '')}</div>
              <div class="d">${escapeHtml(detailOf(it))}</div>
            </td>
          </tr>`
        )
        .join('')
      const dateText = dayDates.value[di] ? ` · ${dateLabel(dayDates.value[di])}` : ''
      return `
        <section class="day">
          <h3>Day ${day.day}${dateText}${day.theme ? ` · ${escapeHtml(day.theme)}` : ''}</h3>
          <table>${items}</table>
        </section>`
    })
    .join('')

  const tipsLines = String(view.value.tips || '')
    .replace(/\\n/g, '\n')
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean)
  const tips = tipsLines.length
    ? `<section class="tips"><h3>实用贴士</h3><ul>${tipsLines
        .map((line) => {
          const m = line.match(/^([^：:]{1,10})[：:]\s*(.+)$/)
          return m
            ? `<li><b>${escapeHtml(m[1])}：</b>${escapeHtml(m[2])}</li>`
            : `<li>${escapeHtml(line)}</li>`
        })
        .join('')}</ul></section>`
    : ''

  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>${escapeHtml(view.value.title || '柳州行程')}</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: "PingFang SC", "Microsoft YaHei", -apple-system, sans-serif; color: #14211e; margin: 28px 32px; }
  h1 { font-size: 20px; margin: 0 0 4px; }
  .sub { color: #6b7d78; font-size: 12px; margin: 0 0 20px; }
  .day { margin-bottom: 18px; page-break-inside: avoid; }
  h3 { font-size: 14px; margin: 0 0 8px; padding-bottom: 5px; border-bottom: 1px solid #e4ebe8; color: #0e7c6b; }
  table { width: 100%; border-collapse: collapse; }
  td { padding: 6px 0; vertical-align: top; font-size: 12px; border-bottom: 1px dashed #eef3f1; }
  td.t { width: 54px; color: #0e7c6b; font-weight: 500; white-space: nowrap; }
  td.k { width: 48px; color: #6b7d78; }
  .n { font-size: 13px; font-weight: 600; }
  .d { color: #566a71; margin-top: 2px; }
  .tips { background: #f5f9f8; border: 1px solid #e4efec; border-radius: 8px; padding: 12px 14px; margin-top: 18px; }
  .tips h3 { border: none; margin: 0 0 8px; font-size: 13px; font-weight: 700; }
  .tips ul { list-style: none; margin: 0; padding: 0; }
  .tips li { font-size: 12px; line-height: 1.75; margin: 2px 0; color: #3f5158; }
  .tips b { color: #14211e; font-weight: 700; }
  @media print { body { margin: 0; } }
</style>
</head>
<body>
  <h1>${escapeHtml(view.value.title || '柳州行程')}</h1>
  <p class="sub">共 ${dayCount.value} 天 · ${itemCount.value} 项安排 · 由柳州文旅智能体生成</p>
  ${rows}
  ${tips}
</body>
</html>`
}

function escapeHtml(text) {
  return String(text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function exportPdf() {
  const win = window.open('', '_blank')
  if (!win) {
    alert('浏览器拦截了弹窗，请允许弹出窗口后再试')
    return
  }
  win.document.open()
  win.document.write(buildPrintableHtml())
  win.document.close()
  // 等字体与布局稳定后再唤起打印, 用户可在打印对话框里另存为 PDF
  setTimeout(() => {
    win.focus()
    win.print()
  }, 400)
}

async function copyShare() {
  const url = `${window.location.origin}/share/${view.value.shareToken}`
  try {
    await navigator.clipboard.writeText(url)
    alert('分享链接已复制，可直接发给同行旅伴')
  } catch {
    // 非安全上下文(如 http 访问)下 clipboard 不可用, 退化为手动复制
    window.prompt('复制下面的链接发给旅伴：', url)
  }
}
</script>

<style scoped>
.it-card {
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--card);
  overflow: hidden;
  margin: 2px 0 6px;
}

.it-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px 12px;
  background: linear-gradient(135deg, #f2faf7, #ffffff);
  border-bottom: 1px solid var(--line);
}

.it-head-main {
  min-width: 0;
  flex: 1;
}

.it-head-side {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

@media (max-width: 520px) {
  /* 窄屏下标题与操作按钮分行, 避免标题被挤成三四个字一行 */
  .it-head {
    flex-wrap: wrap;
  }

  .it-head-side {
    margin-left: auto;
  }

  .it-tag {
    display: none;
  }
}

.it-title {
  font-size: 15px;
  font-weight: 600;
  margin: 0 0 3px;
  color: var(--teal-900);
  line-height: 1.4;
}

.it-sub {
  margin: 0;
  font-size: 12px;
  color: var(--muted);
}

.it-edited {
  color: var(--teal-700);
}

.it-tag {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--teal-700);
  background: var(--teal-100);
  border-radius: 999px;
  padding: 3px 9px;
  white-space: nowrap;
}

.it-mini {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: var(--teal-700);
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 3px 10px;
  transition: background 0.15s, border-color 0.15s;
}

.it-map-toggle[aria-pressed='true'] {
  color: var(--water-deep);
  background: #e3f1f1;
  border-color: #b9d1d2;
}

.it-mini:hover {
  background: var(--teal-100);
  border-color: #cfe6df;
}

.it-day {
  padding: 12px 16px 4px;
}

.it-day + .it-day {
  border-top: 1px dashed var(--line);
}

.it-day-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  flex-wrap: wrap;
}

.it-day-no {
  font-size: 12px;
  font-weight: 600;
  color: #fff;
  background: var(--teal-700);
  border-radius: 6px;
  padding: 2px 8px;
}

.it-day-theme {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}

.it-day-date {
  font-size: 12px;
  color: var(--muted);
}

.it-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.it-item {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 7px 0;
  border-bottom: 1px dashed #eef3f1;
}

.it-item.is-edit {
  display: block;
  padding: 9px 0;
}

.it-item:last-child {
  border-bottom: none;
}

.it-time {
  flex-shrink: 0;
  width: 44px;
  font-size: 12px;
  font-weight: 600;
  color: var(--teal-700);
  padding-top: 1px;
  font-variant-numeric: tabular-nums;
}

.it-kind {
  flex-shrink: 0;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 5px;
  line-height: 1.6;
  margin-top: 1px;
}

/* 标签不再用六种柔彩底色：统一浅灰，只让"美食"带一点品牌橙 */
.k-sight {
  color: var(--ink-soft);
  background: var(--bg-hover);
}

.k-food {
  color: var(--accent-deep);
  background: var(--accent-soft);
}

.k-move {
  color: var(--ink-soft);
  background: var(--bg-hover);
}

.k-stay {
  color: var(--ink-soft);
  background: var(--bg-hover);
}

.k-exp {
  color: var(--ink-soft);
  background: var(--bg-hover);
}

.k-other {
  color: var(--muted);
  background: var(--bg-hover);
}

.it-main {
  min-width: 0;
  flex: 1;
}

.it-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.5;
}

.it-detail {
  display: block;
  font-size: 12.5px;
  color: var(--ink-mid);
  margin-top: 2px;
  line-height: 1.6;
}

/* ---------- 编辑态 ---------- */
.it-card input,
.it-card textarea {
  font-family: inherit;
  font-size: 12px;
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 7px;
  padding: 5px 8px;
  background: #fff;
  outline: none;
  transition: border-color 0.15s, box-shadow 0.15s;
}

.it-card input:focus,
.it-card textarea:focus {
  border-color: var(--teal-500, #2fa88f);
  box-shadow: 0 0 0 2px rgba(47, 168, 143, 0.12);
}

.e-title-main {
  width: 100%;
  font-size: 14px !important;
  font-weight: 600;
  margin-bottom: 4px;
}

.e-day-theme {
  flex: 1;
  min-width: 140px;
}

.e-day-date {
  width: 132px;
}

.e-day-del {
  font-size: 11px;
  color: #b2536a;
  background: #fff;
  border: 1px solid #f2dbe1;
  border-radius: 7px;
  padding: 4px 9px;
}

.e-day-del:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.e-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.e-time {
  width: 62px;
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}

.e-kind {
  width: 64px;
  flex-shrink: 0;
}

.e-name {
  flex: 1;
  min-width: 0;
}

.e-ops {
  display: flex;
  gap: 3px;
  flex-shrink: 0;
}

.e-ops button {
  width: 24px;
  height: 26px;
  font-size: 12px;
  color: var(--muted);
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 6px;
  line-height: 1;
}

.e-ops button:hover:not(:disabled) {
  color: var(--teal-700);
  background: var(--teal-100);
}

.e-ops button:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.e-ops button.danger:hover {
  color: #b2536a;
  background: #fdeef1;
  border-color: #f2dbe1;
}

.e-toggle {
  margin-top: 5px;
  font-size: 11px;
  color: var(--teal-700);
  background: none;
  border: none;
  padding: 0;
  cursor: pointer;
}

.e-toggle:hover {
  text-decoration: underline;
}

.e-detail {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 6px;
  padding: 8px;
  background: #f8fbfa;
  border-radius: 8px;
}

.e-full,
.e-note {
  width: 100%;
}

.e-note {
  resize: vertical;
  line-height: 1.6;
}

.e-half {
  flex: 1;
  min-width: 0;
}

.it-add {
  display: block;
  width: 100%;
  margin: 6px 0 10px;
  padding: 7px;
  font-size: 12px;
  color: var(--teal-700);
  background: #f7faf9;
  border: 1px dashed #cfe6df;
  border-radius: 8px;
}

.it-add:hover {
  background: var(--teal-100);
}

.it-add-day {
  margin: 2px 16px 10px;
  width: calc(100% - 32px);
  padding: 8px;
  color: var(--teal-700);
  background: none;
  border: none;
  border-top: 1px solid var(--line);
  border-radius: 0;
}

.it-add-day:hover {
  background: var(--teal-100);
}

.e-tips {
  width: 100%;
  resize: vertical;
  line-height: 1.7;
  background: #fff;
}

.it-tips {
  margin: 10px 16px 0;
  padding: 12px 14px;
  background: #f5f9f8;
  border: 1px solid #e4efec;
  border-radius: 10px;
}

.it-tips-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 700;
  color: var(--teal-900);
  letter-spacing: 0.3px;
  margin-bottom: 8px;
}

/* 标题前小色条，替代图标，保持克制 */
.it-tips-title::before {
  content: '';
  width: 3px;
  height: 13px;
  border-radius: 2px;
  background: var(--accent);
}

.it-tips-body {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.it-tip {
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--ink-soft);
  white-space: pre-wrap;
}

.it-tip-label {
  font-weight: 700;
  color: var(--ink);
}

.it-tip-text {
  color: var(--ink-soft);
}

.it-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px 14px;
  flex-wrap: wrap;
}

.it-btn {
  font-size: 12px;
  padding: 6px 13px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: #fff;
  color: var(--teal-700);
  transition: background 0.15s, border-color 0.15s;
}

.it-btn:hover:not(:disabled) {
  background: var(--teal-100);
  border-color: #cfe6df;
}

.it-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.it-btn-primary {
  color: #fff;
  background: var(--teal-700);
  border-color: var(--teal-700);
}

.it-btn-primary:hover:not(:disabled) {
  background: var(--teal-900);
  border-color: var(--teal-900);
}

.it-hint {
  font-size: 11px;
  color: var(--muted);
}

.it-hint-ok {
  color: var(--teal-700);
}

.it-hint-error {
  color: #b2536a;
}
</style>
