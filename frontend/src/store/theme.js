/* 主题（白天 / 夜间）
   - 首次进入跟随系统 prefers-color-scheme，用户手动切换后写入 localStorage 永久生效
   - 主题写在 <html data-theme="..."> 上，样式层 racing 在 styles.css 的 :root[data-theme='dark']
   - index.html 里有一段同逻辑的内联脚本，放在首屏渲染前执行，避免深色下闪一下白 */
import { ref } from 'vue'

const STORAGE_KEY = 'lz-theme'
const media = window.matchMedia('(prefers-color-scheme: dark)')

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

export function setTheme(value) {
  if (value !== 'light' && value !== 'dark') return
  explicit = true
  theme.value = value
  apply(value)
  try {
    localStorage.setItem(STORAGE_KEY, value)
  } catch {
    /* 隐私模式下写不进去也没关系，本次会话内仍然生效 */
  }
}

export function toggleTheme() {
  setTheme(theme.value === 'dark' ? 'light' : 'dark')
}

/* 系统主题变化：只有用户没手动选过才跟随 */
if (typeof media.addEventListener === 'function') {
  media.addEventListener('change', (e) => {
    if (explicit) return
    theme.value = e.matches ? 'dark' : 'light'
    apply(theme.value)
  })
}
