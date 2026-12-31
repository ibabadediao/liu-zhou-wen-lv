<template>
  <div
    ref="wrapEl"
    class="lz-pan-map"
    :class="{ 'is-drag': dragging }"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="onPointerUp"
    @pointercancel="onPointerUp"
    @dblclick="onDblClick"
    @wheel="onWheel"
  >
    <div class="lz-pan-stage" :style="stageStyle">
      <img
        v-if="baseSrc"
        class="lz-pan-base"
        :src="baseSrc"
        alt="行程地图底图"
        draggable="false"
      />
      <svg
        v-if="imgSize.w"
        class="lz-pan-route"
        :viewBox="`0 0 ${imgSize.w} ${imgSize.h}`"
        aria-hidden="true"
      >
        <polyline
          v-for="r in routes"
          :key="r.key"
          :points="r.points"
          fill="none"
          :stroke="r.color"
          stroke-width="5"
          stroke-opacity="0.85"
          stroke-linejoin="round"
          stroke-linecap="round"
        />
      </svg>
      <button
        v-for="pin in pins"
        :key="pin.key"
        type="button"
        class="lz-pan-pin lz-map-pin"
        :class="{ 'is-active': activeKey === pin.key }"
        :style="{ left: pin.x + 'px', top: pin.y + 'px', '--pin': pin.color }"
        :aria-label="`第 ${pin.day} 天 · ${pin.title}`"
        @pointerdown.stop
        @click="emit('select', pin.key)"
      >
        <span>{{ pin.num }}</span>
      </button>
    </div>

    <div v-if="!baseSrc && loading" class="lz-pan-veil">
      <span class="lz-pan-spin"></span>正在加载地图…
    </div>
    <div v-else-if="!baseSrc && error" class="lz-pan-veil is-error">
      <span>{{ error }}</span>
      <button type="button" class="lz-pan-retry" @click="retry">重试</button>
    </div>

    <template v-if="baseSrc">
      <div v-if="loading" class="lz-pan-pill" role="status">
        <span class="lz-pan-spin"></span>正在更新地图…
      </div>
      <div v-else-if="error" class="lz-pan-pill is-error" role="status">
        {{ error }}
        <button type="button" class="lz-pan-retry" @click="retry">重试</button>
      </div>

      <div v-if="hintVisible && !dragging" class="lz-pan-hint">按住拖动地图 · 点右侧按钮缩放</div>

      <div class="lz-pan-ctrl" @pointerdown.stop @dblclick.stop>
        <button
          type="button"
          class="lz-pan-btn"
          aria-label="放大地图"
          title="放大"
          :disabled="atMax"
          @click="zoomBy(1)"
        >
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path d="M7 2.5v9M2.5 7h9" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
          </svg>
        </button>
        <button
          type="button"
          class="lz-pan-btn"
          aria-label="缩小地图"
          title="缩小"
          :disabled="atMin"
          @click="zoomBy(-1)"
        >
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path d="M2.5 7h9" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
          </svg>
        </button>
        <button
          type="button"
          class="lz-pan-btn"
          aria-label="复位到全部地点"
          title="复位到全部地点"
          @click="fitCurrent"
        >
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path
              d="M2 5V2.5A.5.5 0 0 1 2.5 2H5M9 2h2.5a.5.5 0 0 1 .5.5V5M12 9v2.5a.5.5 0 0 1-.5.5H9M5 12H2.5a.5.5 0 0 1-.5-.5V9"
              fill="none"
              stroke="currentColor"
              stroke-width="1.4"
              stroke-linecap="round"
            />
            <circle cx="7" cy="7" r="1.4" fill="currentColor" />
          </svg>
        </button>
      </div>
      <span class="lz-pan-attr">© 高德地图</span>
    </template>
  </div>
</template>

<script setup>
/**
 * 零密钥可交互地图: 底图由后端用高德「Web 服务」key 按视野生成(静态图接口),
 * 点位/路线由本组件按高德静态图投影(世界像素 = 512 * 2^zoom, GCJ-02)叠加,
 * 支持拖动平移、按钮/双击/滚轮缩放、地点聚焦。配置了 JS API key 时会改走高德 JS SDK, 不走这里。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  itinerary: { type: Object, required: true },
  // 分享页传 true: 底图走免登录的分享令牌接口
  share: { type: Boolean, default: false },
  mapData: { type: Object, required: true },
  // 当前筛选(全部/某天)下的天数据, 已带按天编号 num
  days: { type: Array, default: () => [] },
  // 当前筛选: 'all' 或具体第几天
  selectedDay: { type: [String, Number], default: 'all' },
  activeKey: { type: String, default: '' },
  // 按天索引的真实路径规划结果(有折线时按真实道路画, 否则退回两点直线)
  routes: { type: Object, default: () => ({}) },
})

const emit = defineEmits(['select'])

// 与后端 utils/itinerary_geo.DAY_COLORS 同序同色
const DAY_COLORS = ['#35697A', '#A3476A', '#A2802F', '#5E8A5C', '#A83A2E']

const TILE = 512 // 高德静态图 zoom 每级像素翻倍, 世界像素 = 512 * 2^zoom(实测校准)
const MIN_ZOOM = 3
const MAX_ZOOM = 17
const PREF_PAD = 110 // 底图左右/上下多取的像素, 拖动一小段不至于露底
const MAX_IMG = 1024 // 高德静态图单边上限
const HINT_MS = 7000

const wrapEl = ref(null)
const box = ref({ w: 0, h: 0 })
// 已加载底图对应的视图(标注/路线按它定位, 与当前显示的底图严格对应)
const view = ref({ lng: 109.411, lat: 24.326, zoom: 12 })
// 拖动时画面整体的临时位移(像素), 新底图加载完成后归零
const offset = ref({ x: 0, y: 0 })
const baseSrc = ref('')
const loading = ref(false)
const error = ref('')
const dragging = ref(false)
// 正在加载的目标视图: 加载期间保留旧底图, 完成后原子切换, 避免闪跳
const pending = ref(null)
const lastTarget = ref(null)
const hintVisible = ref(false)

let seq = 0
let drag = null
let ro = null
let hintTimer = 0
let hintDone = false
let wheelAcc = 0
let wheelTimer = 0
let wheelAnchor = null
let initialized = false

function clampZoom(z) {
  return Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, Math.round(z)))
}

function clampLat(lat) {
  return Math.max(-85, Math.min(85, lat))
}

/** 经纬度 → 该缩放级别下的世界像素 */
function project(lng, lat, zoom) {
  const s = TILE * 2 ** zoom
  const rad = (clampLat(lat) * Math.PI) / 180
  return [
    ((lng + 180) / 360) * s,
    ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * s,
  ]
}

/** 世界像素 → 经纬度 */
function unproject(x, y, zoom) {
  const s = TILE * 2 ** zoom
  const n = Math.PI - (2 * Math.PI * y) / s
  return [(x / s) * 360 - 180, (Math.atan(Math.sinh(n)) * 180) / Math.PI]
}

const imgSize = computed(() => {
  const w = Math.max(0, Math.round(box.value.w))
  const h = Math.max(0, Math.round(box.value.h))
  if (!w || !h) return { w: 0, h: 0, padX: 0, padY: 0 }
  // 画布过宽时不再外扩(单边上限 1024), 保证请求合法
  const iw = Math.min(MAX_IMG, Math.max(64, w + 2 * PREF_PAD))
  const ih = Math.min(MAX_IMG, Math.max(64, h + 2 * PREF_PAD))
  return { w: iw, h: ih, padX: Math.max(0, (iw - w) / 2), padY: Math.max(0, (ih - h) / 2) }
})

const stageStyle = computed(() => ({
  width: `${imgSize.value.w}px`,
  height: `${imgSize.value.h}px`,
  left: `${-imgSize.value.padX}px`,
  top: `${-imgSize.value.padY}px`,
  transform: `translate3d(${offset.value.x}px, ${offset.value.y}px, 0)`,
}))

const curZoom = computed(() => pending.value?.zoom ?? view.value.zoom)
const atMin = computed(() => curZoom.value <= MIN_ZOOM)
const atMax = computed(() => curZoom.value >= MAX_ZOOM)

function colorOf(day) {
  const list = props.mapData?.days || []
  const idx = list.findIndex((d) => d.day === day)
  return DAY_COLORS[(idx >= 0 ? idx : 0) % DAY_COLORS.length]
}

/** 已定位点位换算到画布像素坐标(底图左上角为原点) */
function toStage(p) {
  const g = imgSize.value
  const z = view.value.zoom
  const [gx, gy] = project(p.lng, p.lat, z)
  const [cx, cy] = project(view.value.lng, view.value.lat, z)
  return [gx - cx + g.w / 2, gy - cy + g.h / 2]
}

const pins = computed(() => {
  const g = imgSize.value
  const out = []
  for (const d of props.days) {
    const color = colorOf(d.day)
    for (const p of d.points || []) {
      if (!p.resolved || p.lng == null || p.lat == null) continue
      const [x, y] = toStage(p)
      if (x < -30 || y < -30 || x > g.w + 30 || y > g.h + 30) continue
      out.push({ key: `${d.day}-${p.idx}`, day: d.day, num: p.num, title: p.title, color, x, y })
    }
  }
  return out
})

const routes = computed(() => {
  const out = []
  for (const d of props.days) {
    const pts = (d.points || []).filter((p) => p.resolved && p.lng != null && p.lat != null)
    if (pts.length < 2) continue
    const segs = props.routes?.[d.day]?.segments || []
    const segByPair = new Map()
    for (const s of segs) {
      if (Array.isArray(s.polyline) && s.polyline.length >= 2) {
        segByPair.set(`${s.fromIdx}-${s.toIdx}`, s.polyline)
      }
    }
    // 逐段画线: 有真实规划折线用折线, 否则两点直线
    for (let i = 0; i + 1 < pts.length; i++) {
      const a = pts[i]
      const b = pts[i + 1]
      const coords = segByPair.get(`${a.idx}-${b.idx}`) || [[a.lng, a.lat], [b.lng, b.lat]]
      const points = coords
        .map(([lng, lat]) => {
          const [x, y] = toStage({ lng, lat })
          return `${x.toFixed(1)},${y.toFixed(1)}`
        })
        .join(' ')
      out.push({ key: `route-${d.day}-${i}`, color: colorOf(d.day), points })
    }
  }
  return out
})

function baseUrlFor(lng, lat, zoom) {
  const q = `lng=${lng.toFixed(6)}&lat=${lat.toFixed(6)}&zoom=${zoom}&w=${imgSize.value.w}&h=${imgSize.value.h}`
  const token = props.itinerary?.shareToken
  if (props.share && token) {
    return `/share/itinerary/${encodeURIComponent(token)}/map/base.png?${q}`
  }
  return `/itineraries/${props.itinerary.id}/map/base.png?${q}`
}

function scheduleHint() {
  if (hintDone || hintTimer) return
  hintVisible.value = true
  hintTimer = window.setTimeout(() => {
    hintTimer = 0
    hintVisible.value = false
    hintDone = true
  }, HINT_MS)
}

function requestView(lng, lat, zoom) {
  if (!imgSize.value.w) return
  const z = clampZoom(zoom)
  const nLng = Number(lng.toFixed(6))
  const nLat = Number(clampLat(lat).toFixed(6))
  const url = baseUrlFor(nLng, nLat, z)
  lastTarget.value = { lng: nLng, lat: nLat, zoom: z }

  // 同一视野已在加载中: 不重复发请求, 也不能递增 seq 把在途请求作废
  if (loading.value && pending.value?.url === url) return
  const my = ++seq

  // 与当前底图同一视野: 无需重新取图, 直接对齐(例如复位到初始视图)
  if (url === baseSrc.value && !pending.value) {
    view.value = { lng: nLng, lat: nLat, zoom: z }
    offset.value = { x: 0, y: 0 }
    loading.value = false
    error.value = ''
    return
  }

  pending.value = { lng: nLng, lat: nLat, zoom: z, url }
  loading.value = true
  error.value = ''

  const im = new Image()
  im.decoding = 'async'
  im.onload = () => {
    if (my !== seq) return
    view.value = { lng: nLng, lat: nLat, zoom: z }
    baseSrc.value = url
    pending.value = null
    loading.value = false
    error.value = ''
    offset.value = { x: 0, y: 0 }
    scheduleHint()
  }
  im.onerror = () => {
    if (my !== seq) return
    pending.value = null
    loading.value = false
    error.value = '地图底图加载失败'
    offset.value = { x: 0, y: 0 } // 回到旧视图, 保持标注与底图一致
  }
  im.src = url
}

function retry() {
  const t = lastTarget.value || view.value
  requestView(t.lng, t.lat, t.zoom)
}

/** 按当前筛选下的已定位点计算合适的中心与缩放 */
function fitTarget() {
  const pts = []
  for (const d of props.days) {
    for (const p of d.points || []) {
      if (p.resolved && p.lng != null && p.lat != null) pts.push(p)
    }
  }
  const c = props.mapData?.center || { lng: 109.411, lat: 24.326 }
  if (!pts.length) return { lng: c.lng, lat: c.lat, zoom: 11 }

  let minX = Infinity
  let maxX = -Infinity
  let minY = Infinity
  let maxY = -Infinity
  for (const p of pts) {
    const [x, y] = project(p.lng, p.lat, 0)
    if (x < minX) minX = x
    if (x > maxX) maxX = x
    if (y < minY) minY = y
    if (y > maxY) maxY = y
  }
  // 画布内留出边距; span 下限避免单点被放大到最大级别
  const usableW = Math.max(80, box.value.w - 56)
  const usableH = Math.max(80, box.value.h - 64)
  const spanX = Math.max(maxX - minX, 0.01)
  const spanY = Math.max(maxY - minY, 0.01)
  let z = Math.floor(Math.min(Math.log2(usableW / spanX), Math.log2(usableH / spanY)))
  z = Math.max(MIN_ZOOM, Math.min(z, 15))
  const [lng, lat] = unproject((minX + maxX) / 2, (minY + maxY) / 2, 0)
  return { lng, lat, zoom: z }
}

function fitCurrent() {
  if (!imgSize.value.w) return
  const t = fitTarget()
  requestView(t.lng, t.lat, t.zoom)
}

/** 缩放一级; anchor 为画布内像素坐标, 不传则围绕视图中心缩放 */
function zoomBy(delta, anchor = null) {
  if (!baseSrc.value || !imgSize.value.w) return
  const from = curZoom.value
  const z = clampZoom(from + delta)
  if (z === from) return

  if (!anchor) {
    const c = pending.value || view.value
    requestView(c.lng, c.lat, z)
    return
  }
  // 锚点下的地理位置缩放后要留在屏幕同一位置
  const g = imgSize.value
  const [cx, cy] = project(view.value.lng, view.value.lat, view.value.zoom)
  const gx = cx - g.w / 2 + (anchor.x + g.padX - offset.value.x)
  const gy = cy - g.h / 2 + (anchor.y + g.padY - offset.value.y)
  const [aLng, aLat] = unproject(gx, gy, view.value.zoom)
  const [agx, agy] = project(aLng, aLat, z)
  const [nLng, nLat] = unproject(
    agx - (anchor.x + g.padX) + g.w / 2,
    agy - (anchor.y + g.padY) + g.h / 2,
    z
  )
  requestView(nLng, nLat, z)
}

function onPointerDown(e) {
  if (e.pointerType === 'mouse' && e.button !== 0) return
  if (!baseSrc.value || !wrapEl.value) return
  if (e.target.closest('.lz-pan-ctrl') || e.target.closest('.lz-map-pin')) return
  drag = {
    id: e.pointerId,
    sx: e.clientX,
    sy: e.clientY,
    ox: offset.value.x,
    oy: offset.value.y,
    moved: false,
  }
  dragging.value = true
  try {
    wrapEl.value.setPointerCapture(e.pointerId)
  } catch (err) {
    /* 某些环境不支持捕获, 忽略 */
  }
}

function onPointerMove(e) {
  if (!drag || e.pointerId !== drag.id) return
  const dx = e.clientX - drag.sx
  const dy = e.clientY - drag.sy
  if (!drag.moved) {
    if (Math.hypot(dx, dy) <= 4) return
    drag.moved = true
  }
  offset.value = { x: drag.ox + dx, y: drag.oy + dy }
}

function onPointerUp(e) {
  if (!drag || e.pointerId !== drag.id) return
  const cur = drag
  drag = null
  dragging.value = false
  try {
    wrapEl.value.releasePointerCapture(e.pointerId)
  } catch (err) {
    /* ignore */
  }
  if (!cur.moved) {
    offset.value = { x: 0, y: 0 }
    return
  }
  hintVisible.value = false
  if (hintTimer) {
    clearTimeout(hintTimer)
    hintTimer = 0
  }
  hintDone = true

  // 画布中心落在底图上的像素 → 对应经纬度即新中心
  const g = imgSize.value
  const sx = box.value.w / 2 + g.padX - offset.value.x
  const sy = box.value.h / 2 + g.padY - offset.value.y
  const [cx, cy] = project(view.value.lng, view.value.lat, view.value.zoom)
  const gx = cx - g.w / 2 + sx
  const gy = cy - g.h / 2 + sy
  const [nLng, nLat] = unproject(gx, gy, view.value.zoom)
  requestView(nLng, nLat, view.value.zoom)
}

function onDblClick(e) {
  if (!baseSrc.value || !wrapEl.value) return
  if (e.target.closest('.lz-pan-ctrl') || e.target.closest('.lz-map-pin')) return
  const r = wrapEl.value.getBoundingClientRect()
  zoomBy(1, { x: e.clientX - r.left, y: e.clientY - r.top })
}

function onWheel(e) {
  if (!baseSrc.value || !wrapEl.value) return
  const from = curZoom.value
  const dir = e.deltaY > 0 ? -1 : 1
  if (clampZoom(from + dir) === from) return // 到缩放上下限: 不拦，页面可继续滚动
  if (e.cancelable) e.preventDefault()
  const r = wrapEl.value.getBoundingClientRect()
  wheelAnchor = { x: e.clientX - r.left, y: e.clientY - r.top }
  wheelAcc += e.deltaY
  if (wheelTimer) clearTimeout(wheelTimer)
  // 稍作合并: 一次滚轮手势只缩放一级
  wheelTimer = window.setTimeout(() => {
    wheelTimer = 0
    const acc = wheelAcc
    wheelAcc = 0
    if (acc) zoomBy(acc > 0 ? -1 : 1, wheelAnchor)
  }, 140)
}

/** 地点聚焦: 平移到该点并保证至少 15 级视野(列表点击调用) */
function focus(day, idx) {
  const d = props.days.find((x) => x.day === day)
  const p = (d?.points || []).find((x) => x.idx === idx && x.resolved)
  if (!p) return
  requestView(p.lng, p.lat, Math.max(curZoom.value, 15))
}

function syncBox() {
  const el = wrapEl.value
  if (!el) return
  const r = el.getBoundingClientRect()
  const w = Math.round(r.width)
  const h = Math.round(r.height)
  if (!w || !h) return
  const changed = w !== box.value.w || h !== box.value.h
  if (!changed) return
  box.value = { w, h }
  if (!initialized) {
    initialized = true
    fitCurrent()
  } else {
    // 尺寸变化(如旋转屏幕): 保持中心和缩放, 按新画布重新取底图
    const t = pending.value || view.value
    requestView(t.lng, t.lat, t.zoom)
  }
}

watch(
  () => props.selectedDay,
  () => {
    nextTick(() => fitCurrent())
  }
)

onMounted(() => {
  ro = new ResizeObserver(syncBox)
  ro.observe(wrapEl.value)
  syncBox()
})

onBeforeUnmount(() => {
  seq++
  if (ro) ro.disconnect()
  if (hintTimer) clearTimeout(hintTimer)
  if (wheelTimer) clearTimeout(wheelTimer)
})

defineExpose({ focus, fitCurrent })
</script>

<style scoped>
.lz-pan-map {
  position: relative;
  width: 100%;
  height: 340px;
  overflow: hidden;
  background: #eef4f3;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  cursor: grab;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
}

.lz-pan-map.is-drag {
  cursor: grabbing;
}

.lz-pan-stage {
  position: absolute;
  will-change: transform;
}

.lz-pan-base {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
  pointer-events: none;
  -webkit-user-drag: none;
}

.lz-pan-route {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.lz-pan-pin {
  position: absolute;
  padding: 0;
  z-index: 3;
  transform: translate(-50%, -50%);
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.lz-pan-pin:hover {
  transform: translate(-50%, -50%) scale(1.12);
}

.lz-pan-pin.is-active {
  transform: translate(-50%, -50%) scale(1.28);
}

.lz-pan-veil {
  position: absolute;
  inset: 0;
  z-index: 7;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  font-size: 12px;
  color: var(--muted);
  background: rgba(238, 244, 243, 0.86);
}

.lz-pan-veil.is-error {
  flex-direction: column;
  color: var(--accent-deep);
}

.lz-pan-spin {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 2px solid var(--line-strong);
  border-top-color: var(--water);
  display: inline-block;
  animation: lz-pan-spin 0.9s linear infinite;
}

@keyframes lz-pan-spin {
  to {
    transform: rotate(360deg);
  }
}

.lz-pan-pill {
  position: absolute;
  top: 10px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 6;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 11px;
  font-size: 11.5px;
  color: var(--ink-soft);
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid var(--line);
  border-radius: 999px;
  box-shadow: 0 2px 8px rgba(24, 52, 58, 0.12);
  white-space: nowrap;
}

.lz-pan-pill.is-error {
  color: var(--accent-deep);
}

.lz-pan-retry {
  padding: 0;
  margin-left: 2px;
  border: none;
  background: none;
  color: var(--water-deep);
  font-size: inherit;
  text-decoration: underline;
  cursor: pointer;
}

.lz-pan-hint {
  position: absolute;
  left: 50%;
  bottom: 12px;
  transform: translateX(-50%);
  z-index: 5;
  padding: 4px 12px;
  font-size: 11px;
  line-height: 1.5;
  color: #fff;
  background: rgba(24, 52, 58, 0.72);
  border-radius: 999px;
  white-space: nowrap;
  pointer-events: none;
}

.lz-pan-ctrl {
  position: absolute;
  right: 10px;
  bottom: 10px;
  z-index: 6;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.lz-pan-btn {
  width: 30px;
  height: 30px;
  padding: 0;
  display: grid;
  place-items: center;
  color: var(--ink-soft);
  background: rgba(255, 255, 255, 0.96);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: 0 2px 6px rgba(24, 52, 58, 0.14);
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}

.lz-pan-btn:hover:not(:disabled) {
  background: #fff;
  color: var(--water-deep);
}

.lz-pan-btn:disabled {
  opacity: 0.45;
  cursor: default;
}

.lz-pan-attr {
  position: absolute;
  left: 8px;
  bottom: 8px;
  z-index: 4;
  padding: 1px 6px;
  font-size: 10px;
  line-height: 1.5;
  color: #566a6e;
  background: rgba(255, 255, 255, 0.72);
  border-radius: 4px;
  pointer-events: none;
}

@media (max-width: 640px) {
  .lz-pan-map {
    height: 260px;
  }

  .lz-pan-hint {
    bottom: 46px;
    font-size: 10.5px;
  }
}
</style>
