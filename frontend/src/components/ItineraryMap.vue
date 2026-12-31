<template>
  <div class="lz-map">
    <div class="lz-map-bar">
      <div class="lz-map-days" role="tablist" aria-label="按天查看路线">
        <button
          class="lz-chip"
          :class="{ on: selectedDay === 'all' }"
          type="button"
          role="tab"
          :aria-selected="selectedDay === 'all'"
          @click="selectedDay = 'all'"
        >
          全部
        </button>
        <button
          v-for="d in mapDays"
          :key="d.day"
          class="lz-chip"
          :class="{ on: selectedDay === d.day }"
          type="button"
          role="tab"
          :aria-selected="selectedDay === d.day"
          @click="selectedDay = d.day"
        >
          <i class="lz-dot" :style="{ background: colorOf(d.day) }"></i>Day {{ d.day }}
        </button>
      </div>
      <span v-if="mapData" class="lz-map-stat">
        {{ mapData.resolved }}/{{ mapData.total }} 个地点已定位
      </span>
    </div>

    <div v-if="loading" class="lz-map-state">
      <span class="lz-spinner"></span>正在定位行程地点…
    </div>
    <div v-else-if="error" class="lz-map-state is-error">{{ error }}</div>

    <template v-else-if="mapData">
      <div v-if="mapData.resolved === 0" class="lz-map-state">
        {{ mapFallbackNote }}
      </div>

      <div v-show="mapData.resolved > 0" class="lz-map-canvas-wrap">
        <!-- 交互地图(需配置 AMAP_JS_KEY) -->
        <div
          v-show="mode === 'interactive' && !sdkFailed"
          ref="mapEl"
          class="lz-map-canvas"
        ></div>

        <!-- 可拖动/缩放的地图(未配置 JS key 或 SDK 加载失败时, 后端按视野出底图, 前端叠加标注) -->
        <ItineraryPanMap
          v-if="mode === 'static' || sdkFailed"
          ref="panRef"
          :itinerary="itinerary"
          :share="share"
          :map-data="mapData"
          :days="listDays"
          :selected-day="selectedDay"
          :active-key="activeKey || ''"
          :routes="routes"
          @select="activeKey = $event"
        />
        <p v-if="sdkFailed" class="lz-map-note">
          交互地图未能加载，已切换为可拖动的底图
        </p>

        <!-- 选中地点信息浮层 -->
        <div v-if="activePoint" class="lz-map-pop">
          <div class="lz-pop-head">
            <span class="lz-pop-no" :style="{ background: colorOf(activePoint.day) }">
              {{ activePoint.num }}
            </span>
            <strong>{{ activePoint.title }}</strong>
            <button type="button" class="lz-pop-close" aria-label="关闭" @click="activeKey = null">
              ✕
            </button>
          </div>
          <p class="lz-pop-meta">{{ activePoint.meta }}</p>
          <a class="lz-pop-nav" :href="navUrl(activePoint.point)" target="_blank" rel="noopener">
            在高德地图中打开 / 导航
          </a>
        </div>
      </div>

      <!-- 地点清单: 与地图编号一一对应 -->
      <div v-if="listDays.length" class="lz-map-list">
        <div v-for="d in listDays" :key="d.day" class="lz-map-day">
          <div class="lz-map-day-head">
            <span class="lz-map-day-no" :style="{ background: colorOf(d.day) }">Day {{ d.day }}</span>
            <span v-if="d.theme" class="lz-map-day-theme">{{ d.theme }}</span>
          </div>
          <ul>
            <li
              v-for="p in d.points"
              :key="p.idx"
              :class="{ 'is-active': activeKey === keyOf(d.day, p.idx), 'is-miss': !p.resolved }"
            >
              <button
                v-if="p.resolved"
                type="button"
                class="lz-stop"
                @click="focusPoint(d.day, p)"
              >
                <span class="lz-stop-no" :style="{ background: colorOf(d.day) }">{{ p.num }}</span>
                <span class="lz-stop-main">
                  <span class="lz-stop-name">{{ p.title }}</span>
                  <span class="lz-stop-sub">{{ subOf(p) }}</span>
                </span>
              </button>
              <div v-else class="lz-stop is-miss">
                <span class="lz-stop-no">–</span>
                <span class="lz-stop-main">
                  <span class="lz-stop-name">{{ p.title }}</span>
                  <span class="lz-stop-sub">{{ missNote(p) }}</span>
                </span>
              </div>
            </li>
          </ul>
        </div>
      </div>

      <p class="lz-map-foot">
        地图数据来自高德地图（GCJ-02 坐标），路线按当天安排顺序连接，仅供参考。
      </p>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { itineraryApi, mapApi } from '../api'
import ItineraryPanMap from './ItineraryPanMap.vue'

const props = defineProps({
  itinerary: { type: Object, required: true },
  // 分享页传 true: 走免登录的分享令牌接口
  share: { type: Boolean, default: false },
  // 按天索引的真实路径规划结果(有折线时按真实道路画, 没有时退回两点直线)
  routes: { type: Object, default: () => ({}) },
})

// 与后端 utils/itinerary_geo.DAY_COLORS 保持一致(同序同色), 静态图/交互图颜色统一
const DAY_COLORS = ['#35697A', '#A3476A', '#A2802F', '#5E8A5C', '#A83A2E']

const mapData = ref(null)
const config = ref({})
const loading = ref(true)
const error = ref('')
const mode = ref('none') // interactive | static | none
const sdkFailed = ref(false)
const selectedDay = ref('all')
const activeKey = ref(null)
const mapEl = ref(null)
const panRef = ref(null)

let mapInstance = null
let overlays = []
let markerByKey = {}

// AMap SDK 全局只加载一次
let sdkPromise = null

const mapDays = computed(() =>
  (mapData.value?.days || []).filter((d) => (d.points || []).some((p) => p.resolved))
)

/** 当前筛选下的天数据, 给已定位点按天从 1 编号(与静态路线图编号一致) */
const listDays = computed(() => {
  const days = mapData.value?.days || []
  const picked =
    selectedDay.value === 'all' ? days : days.filter((d) => d.day === Number(selectedDay.value))
  return picked.map((d) => {
    let n = 0
    return {
      day: d.day,
      theme: d.theme || '',
      points: (d.points || []).map((p) => ({ ...p, num: p.resolved ? ++n : null })),
    }
  })
})

const activePoint = computed(() => {
  if (!activeKey.value) return null
  for (const d of listDays.value) {
    for (const p of d.points) {
      if (p.resolved && keyOf(d.day, p.idx) === activeKey.value) {
        return {
          day: d.day,
          num: p.num,
          title: p.title,
          meta: [p.time, p.place, p.address].filter(Boolean).join(' · '),
          point: p,
        }
      }
    }
  }
  return null
})

const mapFallbackNote = computed(() => {
  const d = mapData.value
  if (!d) return ''
  if (!d.available) return '地图服务尚未配置高德密钥，暂时无法在地图上定位行程地点。'
  if (!d.total) return '这份行程还没有安排，先添加地点再来看地图。'
  return '暂无可定位的地点。点击「编辑」把安排写成具体景点、餐厅或商圈名，再回来查看地图。'
})

function keyOf(day, idx) {
  return `${day}-${idx}`
}

function colorOf(day) {
  const days = mapData.value?.days || []
  const idx = days.findIndex((d) => d.day === day)
  return DAY_COLORS[(idx >= 0 ? idx : 0) % DAY_COLORS.length]
}

function subOf(p) {
  return [p.time, p.place && p.place !== p.title ? p.place : '', p.address]
    .filter(Boolean)
    .join(' · ')
}

function missNote(p) {
  if (p.reason === 'not_place') return '事务性安排，无需定位'
  if (p.reason === 'unavailable') return '坐标暂未获取到，稍后再试'
  return '未在高德地图找到匹配地点'
}

function navUrl(p) {
  const name = encodeURIComponent(p.place || p.title || '目的地')
  return `https://uri.amap.com/marker?position=${p.lng},${p.lat}&name=${name}&coordinate=gaode&callnative=0`
}

/** 动态加载高德 JS API 2.0; JS key 由后端 /config/map 下发, 不写死在前端产物里 */
function loadAmapSdk(cfg) {
  if (window.AMap) return Promise.resolve(window.AMap)
  if (sdkPromise) return sdkPromise
  sdkPromise = new Promise((resolve, reject) => {
    if (cfg.amapJsSecurityCode) {
      window._AMapSecurityConfig = { securityJsCode: cfg.amapJsSecurityCode }
    }
    const script = document.createElement('script')
    script.src = `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(
      cfg.amapJsKey
    )}&plugin=AMap.Scale,AMap.ToolBar`
    script.async = true
    script.onload = () => (window.AMap ? resolve(window.AMap) : reject(new Error('AMap 未就绪')))
    script.onerror = () => reject(new Error('AMap 脚本加载失败'))
    document.head.appendChild(script)
  }).catch((err) => {
    sdkPromise = null
    throw err
  })
  return sdkPromise
}

async function startInteractive() {
  try {
    const AMap = await loadAmapSdk(config.value)
    if (!mapEl.value) return
    if (mapInstance) {
      mapInstance.destroy()
      mapInstance = null
    }
    mapInstance = new AMap.Map(mapEl.value, {
      zoom: 12,
      center: [mapData.value.center.lng, mapData.value.center.lat],
      viewMode: '2D',
    })
    mapInstance.addControl(new AMap.Scale())
    mapInstance.addControl(new AMap.ToolBar({ position: 'RB' }))
    renderOverlays(AMap)
  } catch (e) {
    console.warn('[ItineraryMap] 交互地图加载失败, 降级为可拖动底图:', e)
    sdkFailed.value = true
  }
}

/** 某天相邻两站之间的路线: 有真实规划折线就用折线, 否则退回两点直线 */
function dayLinePaths(d) {
  const pts = (d.points || []).filter((p) => p.resolved)
  const segs = props.routes?.[d.day]?.segments || []
  const lines = []
  for (let i = 0; i + 1 < pts.length; i++) {
    const a = pts[i]
    const b = pts[i + 1]
    const seg = segs.find(
      (s) => s.fromIdx === a.idx && s.toIdx === b.idx && Array.isArray(s.polyline) && s.polyline.length >= 2
    )
    lines.push(seg ? seg.polyline : [[a.lng, a.lat], [b.lng, b.lat]])
  }
  return lines
}

function renderOverlays(AMap) {
  if (!mapInstance) return
  if (overlays.length) {
    mapInstance.remove(overlays)
    overlays = []
  }
  markerByKey = {}

  for (const d of listDays.value) {
    const color = colorOf(d.day)
    for (const p of d.points) {
      if (!p.resolved) continue
      const key = keyOf(d.day, p.idx)
      const marker = new AMap.Marker({
        position: [p.lng, p.lat],
        anchor: 'center',
        zIndex: 120 + (p.num || 0),
        content: `<div class="lz-map-pin${
          activeKey.value === key ? ' is-active' : ''
        }" data-key="${key}" style="--pin:${color}"><span>${p.num}</span></div>`,
      })
      marker.on('click', () => {
        activeKey.value = key
      })
      markerByKey[key] = marker
      overlays.push(marker)
    }
    for (const path of dayLinePaths(d)) {
      if (path.length < 2) continue
      overlays.push(
        new AMap.Polyline({
          path,
          strokeColor: color,
          strokeWeight: 5,
          strokeOpacity: 0.85,
          lineJoin: 'round',
          lineCap: 'round',
          showDir: true,
          zIndex: 100,
        })
      )
    }
  }

  if (!overlays.length) return
  // 标注与路线必须先加入地图才会显示, 随后才能按全部覆盖物自适应视野
  mapInstance.add(overlays)
  mapInstance.setFitView(overlays, true, [64, 64, 64, 64])
  // 单点/相邻点会把地图放到最大级别, 统一压到 15 级保持街区视野
  if (mapInstance.getZoom() > 15) mapInstance.setZoom(15)
}

function highlightPin(key) {
  const root = mapEl.value
  if (!root) return
  root.querySelectorAll('.lz-map-pin').forEach((el) => {
    el.classList.toggle('is-active', el.dataset.key === key)
  })
}

function focusPoint(day, p) {
  const key = keyOf(day, p.idx)
  activeKey.value = key
  if (mode.value === 'interactive' && !sdkFailed.value) {
    const AMap = window.AMap
    const marker = markerByKey[key]
    if (AMap && mapInstance && marker) {
      mapInstance.setZoomAndCenter(Math.max(mapInstance.getZoom(), 15), marker.getPosition(), false, 300)
    }
    return
  }
  // 底图模式: 平移到该点并放大到街区级
  panRef.value?.focus(day, p.idx)
}

watch(selectedDay, () => {
  activeKey.value = null
  if (mode.value === 'interactive' && !sdkFailed.value && window.AMap && mapInstance) {
    renderOverlays(window.AMap)
  }
})

// 真实路线晚于地图数据到达时, 重绘未加入的折线(优先使用真实道路路径)
watch(
  () => props.routes,
  () => {
    if (mode.value === 'interactive' && !sdkFailed.value && window.AMap && mapInstance) {
      renderOverlays(window.AMap)
    }
  },
  { deep: true }
)

watch(activeKey, (key) => {
  highlightPin(key)
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const token = props.itinerary?.shareToken
    const dataPromise =
      props.share && token
        ? itineraryApi.shareMap(token)
        : itineraryApi.getMap(props.itinerary.id)
    const cfgPromise = mapApi.config().catch(() => ({}))
    const [data, cfg] = await Promise.all([dataPromise, cfgPromise])
    mapData.value = data
    config.value = cfg || {}
    if (data && data.resolved > 0) {
      if (config.value.amapJsKey) mode.value = 'interactive'
      else if (config.value.staticMap) mode.value = 'static'
      else mode.value = 'none'
    } else {
      mode.value = 'none'
    }
  } catch (e) {
    error.value =
      e.status === 401 ? '登录已过期，请重新登录后查看地图' : e.message || '地图加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
  if (!error.value && mode.value === 'interactive') {
    await nextTick()
    await startInteractive()
  }
}

onMounted(load)

onBeforeUnmount(() => {
  if (mapInstance) {
    mapInstance.destroy()
    mapInstance = null
  }
  overlays = []
  markerByKey = {}
})
</script>

<style scoped>
.lz-map {
  border-top: 1px solid var(--line);
}

.lz-map-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 16px 8px;
  flex-wrap: wrap;
}

.lz-map-days {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  max-width: 100%;
}

.lz-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
  font-size: 12px;
  color: var(--ink-soft);
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 4px 11px;
  transition: background 0.15s, border-color 0.15s, color 0.15s;
}

.lz-chip:hover {
  background: var(--bg-paper);
}

.lz-chip.on {
  color: var(--water-deep);
  background: var(--water-soft);
  border-color: var(--line-strong);
  font-weight: 600;
}

.lz-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  display: inline-block;
}

.lz-map-stat {
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
}

.lz-map-canvas-wrap {
  position: relative;
}

.lz-map-canvas {
  position: relative;
  width: 100%;
  height: 340px;
  background: var(--map-bg);
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  overflow: hidden;
}

.lz-map-state {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 34px 20px;
  font-size: 13px;
  color: var(--muted);
  line-height: 1.7;
  text-align: center;
}

.lz-map-state.is-error {
  color: var(--accent-deep);
}

.lz-map-note {
  margin: 0;
  padding: 6px 16px;
  font-size: 11px;
  color: var(--muted);
  background: var(--bg-paper);
  border-bottom: 1px solid var(--line);
}

.lz-spinner {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid var(--line-strong);
  border-top-color: var(--water);
  display: inline-block;
  animation: lz-spin 0.9s linear infinite;
}

@keyframes lz-spin {
  to {
    transform: rotate(360deg);
  }
}

/* 地图上的选中地点信息卡 */
.lz-map-pop {
  position: absolute;
  left: 12px;
  top: 12px;
  z-index: 8;
  width: min(280px, calc(100% - 24px));
  padding: 10px 12px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 10px;
  box-shadow: var(--shadow-md);
}

.lz-pop-head {
  display: flex;
  align-items: center;
  gap: 7px;
}

.lz-pop-head strong {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.lz-pop-no {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  display: grid;
  place-items: center;
}

.lz-pop-close {
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  border: none;
  background: none;
  color: var(--muted);
  font-size: 12px;
  line-height: 1;
  border-radius: 6px;
}

.lz-pop-close:hover {
  background: var(--bg-hover);
  color: var(--ink);
}

.lz-pop-meta {
  margin: 5px 0 7px;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--muted);
}

.lz-pop-nav {
  display: inline-block;
  font-size: 12px;
  color: var(--water-deep);
  text-decoration: none;
  border-bottom: 1px solid currentColor;
}

.lz-pop-nav:hover {
  color: var(--ink);
}

/* 地点清单 */
.lz-map-list {
  padding: 6px 16px 2px;
}

.lz-map-day {
  padding: 6px 0 2px;
}

.lz-map-day + .lz-map-day {
  border-top: 1px dashed var(--line);
}

.lz-map-day-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 3px;
}

.lz-map-day-no {
  font-size: 11px;
  font-weight: 600;
  color: #fff;
  border-radius: 6px;
  padding: 2px 7px;
  line-height: 1.5;
}

.lz-map-day-theme {
  font-size: 12px;
  color: var(--ink-soft);
}

.lz-map-list ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

.lz-map-list li {
  border-bottom: 1px dashed var(--line);
  border-radius: 8px;
}

.lz-map-list li:last-child {
  border-bottom: none;
}

.lz-map-list li.is-active {
  background: var(--bg-paper);
}

.lz-stop {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  width: 100%;
  padding: 7px 6px;
  background: none;
  border: none;
  text-align: left;
  border-radius: 8px;
  cursor: pointer;
}

button.lz-stop:hover {
  background: var(--bg-paper);
}

.lz-stop.is-miss {
  cursor: default;
}

.lz-stop-no {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
  margin-top: 1px;
  border-radius: 50%;
  background: var(--bg-hover);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  display: grid;
  place-items: center;
  font-variant-numeric: tabular-nums;
}

.lz-stop.is-miss .lz-stop-no {
  background: transparent;
  color: var(--faint);
  border: 1px dashed var(--line-strong);
}

.lz-stop-main {
  min-width: 0;
  flex: 1;
}

.lz-stop-name {
  display: block;
  font-size: 13px;
  color: var(--ink);
  line-height: 1.45;
}

.lz-stop.is-miss .lz-stop-name {
  color: var(--ink-mid);
}

.lz-stop-sub {
  display: block;
  font-size: 11.5px;
  color: var(--muted);
  line-height: 1.55;
  margin-top: 1px;
  overflow-wrap: anywhere;
}

.lz-map-foot {
  margin: 0;
  padding: 6px 16px 12px;
  font-size: 11px;
  line-height: 1.6;
  color: var(--faint);
}

@media (max-width: 640px) {
  .lz-map-canvas {
    height: 250px;
  }
}
</style>

<!-- 地图标注由高德 SDK 注入到地图容器里, 不在组件 DOM 作用域内, 样式需全局生效 -->
<style>
.lz-map-pin {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: var(--pin, #35697a);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  display: grid;
  place-items: center;
  border: 2px solid #fff;
  box-shadow: 0 2px 6px rgba(24, 52, 58, 0.32);
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
  box-sizing: border-box;
  user-select: none;
}

.lz-map-pin:hover {
  transform: scale(1.12);
}

.lz-map-pin.is-active {
  transform: scale(1.28);
  box-shadow: 0 0 0 4px rgba(255, 255, 255, 0.7), 0 4px 10px rgba(24, 52, 58, 0.36);
}
</style>
