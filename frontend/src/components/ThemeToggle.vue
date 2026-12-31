<template>
  <button
    type="button"
    class="theme-toggle"
    :class="{ 'is-spinning': spinning }"
    :title="title"
    :aria-label="title"
    :aria-pressed="theme === 'dark'"
    @click="onClick"
  >
    <!-- 当前是白天 → 图标显示月亮（点了切夜间） -->
    <svg v-if="theme !== 'dark'" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M20 14.5A8.2 8.2 0 0 1 9.5 4a8.3 8.3 0 1 0 10.5 10.5z" />
    </svg>
    <!-- 当前是夜间 → 图标显示太阳 -->
    <svg v-else viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="4.1" />
      <path d="M12 2.6v2.2M12 19.2v2.2M2.6 12h2.2M19.2 12h2.2M5.35 5.35l1.56 1.56M17.09 17.09l1.56 1.56M18.65 5.35l-1.56 1.56M6.91 17.09l-1.56 1.56" />
    </svg>
  </button>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { theme, toggleTheme } from '../store/theme'

const title = computed(() => (theme.value === 'dark' ? '切换到白天模式' : '切换到夜间模式'))

/* 图标换位时转进来，接住屏幕上的圆形覆盖动效；没切换成功（已是目标主题）则不播 */
const spinning = ref(false)
let spinTimer = 0

function onClick(e) {
  const rect = e.currentTarget.getBoundingClientRect()
  const changed = toggleTheme({
    x: rect.left + rect.width / 2,
    y: rect.top + rect.height / 2,
  })
  if (!changed) return

  window.clearTimeout(spinTimer)
  spinning.value = false
  requestAnimationFrame(() => {
    spinning.value = true
    spinTimer = window.setTimeout(() => {
      spinning.value = false
    }, 620)
  })
}

onBeforeUnmount(() => window.clearTimeout(spinTimer))
</script>
