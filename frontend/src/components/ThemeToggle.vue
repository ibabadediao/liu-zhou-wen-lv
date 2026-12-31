<template>
  <button
    type="button"
    class="theme-toggle"
    :title="title"
    :aria-label="title"
    :aria-pressed="theme === 'dark'"
    @click="toggleTheme"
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
import { computed } from 'vue'
import { theme, toggleTheme } from '../store/theme'

const title = computed(() => (theme.value === 'dark' ? '切换到白天模式' : '切换到夜间模式'))
</script>
