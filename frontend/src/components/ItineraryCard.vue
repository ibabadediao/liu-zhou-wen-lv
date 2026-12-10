<template>
  <div class="it-card">
    <div class="it-head">
      <div class="it-head-main">
        <h3 class="it-title">{{ itinerary.title }}</h3>
        <p class="it-sub">{{ dayCount }} 天 · {{ itemCount }} 项安排</p>
      </div>
      <span class="it-tag">行程卡片</span>
    </div>

    <div v-for="(d, di) in itinerary.days" :key="d.day" class="it-day">
      <div class="it-day-head">
        <span class="it-day-no">Day {{ d.day }}</span>
        <span v-if="d.theme" class="it-day-theme">{{ d.theme }}</span>
        <span class="it-day-date">{{ dateLabel(dayDates[di]) }}</span>
      </div>
      <ul class="it-list">
        <li v-for="(it, idx) in d.items" :key="idx" class="it-item">
          <span class="it-time">{{ it.time || '—' }}</span>
          <span class="it-kind" :class="'k-' + kindClass(it.kind)">{{ it.kind || '安排' }}</span>
          <div class="it-main">
            <span class="it-name">{{ it.title }}</span>
            <span v-if="detailOf(it)" class="it-detail">{{ detailOf(it) }}</span>
          </div>
        </li>
      </ul>
    </div>

    <div v-if="itinerary.tips" class="it-tips">
      <div class="it-tips-title">实用贴士</div>
      <p class="it-tips-body">{{ itinerary.tips }}</p>
    </div>

    <div class="it-actions">
      <button class="it-btn" type="button" @click="exportPdf">导出 PDF</button>
      <button class="it-btn" type="button" @click="exportIcs">加入日历</button>
      <button v-if="itinerary.shareToken" class="it-btn" type="button" @click="copyShare">
        复制分享链接
      </button>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  itinerary: { type: Object, required: true },
})

const dayCount = computed(() => props.itinerary.days?.length || 0)
const itemCount = computed(
  () => (props.itinerary.days || []).reduce((n, d) => n + (d.items?.length || 0), 0)
)
// 卡片与日历共用同一套日期推导, 避免"卡片没日期、日历却排到某天"的错位
const dayDates = computed(() => resolveDayDates())

const KIND_MAP = {
  景点: 'sight',
  美食: 'food',
  交通: 'move',
  住宿: 'stay',
  体验: 'exp',
}

function kindClass(kind) {
  return KIND_MAP[kind] || 'other'
}

function detailOf(item) {
  // cost 为 "0" 时多半是免费, 与 note 里的"免费"重复, 跳过
  const cost = item.cost && String(item.cost).trim() !== '0' ? item.cost : ''
  return [item.duration, item.transport, item.note, cost].filter(Boolean).join(' · ')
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
  const days = props.itinerary.days || []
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

  ;(props.itinerary.days || []).forEach((day, di) => {
    const date = dates[di]
    ;(day.items || []).forEach((item) => {
      seq += 1
      const hm = parseHM(item.time)
      const desc = detailOf(item)
      lines.push('BEGIN:VEVENT')
      lines.push(`UID:itinerary-${props.itinerary.id || 'local'}-${seq}@liuzhou`)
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
  return (props.itinerary.title || '柳州行程').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 40)
}

function exportIcs() {
  // 加 BOM 让部分日历客户端正确识别 UTF-8 中文
  download(`${safeFileName()}.ics`, `\ufeff${buildIcs()}`, 'text/calendar')
}

function buildPrintableHtml() {
  const rows = (props.itinerary.days || [])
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

  const tips = props.itinerary.tips
    ? `<section class="tips"><h3>实用贴士</h3><p>${escapeHtml(props.itinerary.tips)}</p></section>`
    : ''

  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>${escapeHtml(props.itinerary.title || '柳州行程')}</title>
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
  .n { font-size: 13px; }
  .d { color: #6b7d78; margin-top: 2px; }
  .tips { background: #f5f8f6; border-radius: 8px; padding: 12px 14px; margin-top: 18px; }
  .tips h3 { border: none; margin: 0 0 6px; }
  .tips p { font-size: 12px; line-height: 1.7; margin: 0; color: #3c4b47; }
  @media print { body { margin: 0; } }
</style>
</head>
<body>
  <h1>${escapeHtml(props.itinerary.title || '柳州行程')}</h1>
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
  const url = `${window.location.origin}/share/${props.itinerary.shareToken}`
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

.it-tag {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--teal-700);
  background: var(--teal-100);
  border-radius: 999px;
  padding: 3px 9px;
  white-space: nowrap;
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

.it-item:last-child {
  border-bottom: none;
}

.it-time {
  flex-shrink: 0;
  width: 44px;
  font-size: 12px;
  font-weight: 500;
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

.k-sight {
  color: #0e7c6b;
  background: #e3f4ef;
}

.k-food {
  color: #b2536a;
  background: #fdeef1;
}

.k-move {
  color: #4a6b8a;
  background: #eaf1f7;
}

.k-stay {
  color: #7a5ea8;
  background: #f1ecf9;
}

.k-exp {
  color: #a06a1f;
  background: #fbf1e2;
}

.k-other {
  color: var(--muted);
  background: #f2f5f4;
}

.it-main {
  min-width: 0;
  flex: 1;
}

.it-name {
  font-size: 13px;
  color: var(--ink);
  line-height: 1.5;
}

.it-detail {
  display: block;
  font-size: 12px;
  color: var(--muted);
  margin-top: 2px;
  line-height: 1.5;
}

.it-tips {
  margin: 10px 16px 0;
  padding: 10px 12px;
  background: #f7faf9;
  border-radius: 10px;
}

.it-tips-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--teal-700);
  margin-bottom: 4px;
}

.it-tips-body {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: #3c4b47;
  white-space: pre-wrap;
}

.it-actions {
  display: flex;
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

.it-btn:hover {
  background: var(--teal-100);
  border-color: #cfe6df;
}
</style>
