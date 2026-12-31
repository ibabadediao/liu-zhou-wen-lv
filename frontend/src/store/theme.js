/* 主题（白天 / 夜间）
   - 首次进入跟随系统 prefers-color-scheme，用户手动切换后写入 localStorage 永久生效
   - 主题写在 <html data-theme="..."> 上，色板覆盖见 styles.css 的 :root[data-theme='dark']
   - index.html 里有一段同逻辑的内联脚本，放在首屏渲染前执行，避免深色下闪一下白
   - 切换时用 View Transitions 做「圆形覆盖」：新主题从按钮位置漫开盖住旧画面。
     起点坐标与覆盖半径写在 <html> 的 --reveal-x / --reveal-y / --reveal-r 上，
     动画定义在 styles.css「主题切换：圆形覆盖」一节 */
import { nextTick, ref } from 'vue'

const STORAGE_KEY = 'lz-theme'
const media = window.matchMedia('(prefers-color-scheme: dark)')
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

function readStored() {
  try {
    const v = localStorage.getItem(STORAGE_KEY)
    return v === 'light' || v === 'dark' ? v : null
  } catch {
    return null
  }
}

function systemTheme() {
  return media.matches ? 'dark' : 'light'
}

const stored = readStored()
export const theme = ref(stored || systemTheme())

/* 用户是否手动选过。没选过时跟系统走，不写 localStorage */
let explicit = Boolean(stored)

function apply(value) {
  const root = document.documentElement
  root.dataset.theme = value
  root.style.colorScheme = value
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', value === 'dark' ? '#0d1517' : '#f8fbfa')
}

apply(theme.value)

function commit(value) {
  theme.value = value
  apply(value)
  try {
    localStorage.setItem(STORAGE_KEY, value)
  } catch {
    /* 隐私模式下写不进去也没关系，本次会话内仍然生效 */
  }
}

/* 是否走「圆形覆盖」过渡：浏览器不支持 View Transitions 或用户要求减少动效时直接换 */
function canReveal() {
  return typeof document.startViewTransition === 'function' && !reduceMotion.matches
}

/* 覆盖圆的起点默认在页面右上角（各页主题按钮大致都在那一带） */
function setRevealOrigin(origin) {
  const root = document.documentElement
  const w = window.innerWidth
  const h = window.innerHeight
  const x = origin && Number.isFinite(origin.x) ? origin.x : w - 44
  const y = origin && Number.isFinite(origin.y) ? origin.y : 44
  /* 半径取到四角最远距离，保证任何比例视口都能恰好盖满 */
  const r = Math.ceil(
    Math.max(
      Math.hypot(x, y),
      Math.hypot(w - x, y),
      Math.hypot(x, h - y),
      Math.hypot(w - x, h - y),
    ),
  )
  root.style.setProperty('--reveal-x', `${x}px`)
  root.style.setProperty('--reveal-y', `${y}px`)
  root.style.setProperty('--reveal-r', `${r}px`)
}

function clearRevealOrigin() {
  const root = document.documentElement
  root.style.removeProperty('--reveal-x')
  root.style.removeProperty('--reveal-y')
  root.style.removeProperty('--reveal-r')
}

let activeTransition = null

/**
 * 切换主题
 * @param {'light'|'dark'} value 目标主题
 * @param {{ origin?: { x: number, y: number }, animate?: boolean }} [options]
 *        origin 为覆盖圆的起点（一般是当前点击的主题按钮中心）；animate=false 时跳过过渡动效
 * @returns {boolean} 是否真的发生了切换（已是目标主题时返回 false）
 */
export function setTheme(value, options = {}) {
  if (value !== 'light' && value !== 'dark') return false
  if (value === theme.value) return false
  explicit = true

  if (options.animate === false || !canReveal()) {
    commit(value)
    return true
  }

  setRevealOrigin(options.origin)
  const run = document.startViewTransition(async () => {
    commit(value)
    /* 等 Vue 把依赖 theme 的节点（如图标）刷完，新快照里才是新主题的完整画面 */
    await nextTick()
  })
  activeTransition = run
  run.finished
    .catch(() => {
      /* 过渡被新一次切换打断时会以 AbortError 结束，属于正常情况 */
    })
    .finally(() => {
      if (activeTransition === run) {
        activeTransition = null
        clearRevealOrigin()
      }
    })
  return true
}

export function toggleTheme(origin) {
  return setTheme(theme.value === 'dark' ? 'light' : 'dark', { origin })
}

/* 系统主题变化：只有用户没手动选过才跟随 */
if (typeof media.addEventListener === 'function') {
  media.addEventListener('change', (e) => {
    if (explicit) return
    theme.value = e.matches ? 'dark' : 'light'
    apply(theme.value)
  })
}
