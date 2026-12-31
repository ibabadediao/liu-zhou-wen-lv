<template>
  <div class="share-page">
    <header class="share-top">
      <div class="share-logo" aria-hidden="true">
        <svg viewBox="0 0 64 64" width="20" height="20" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="4">
          <path d="M16 46c6-3 9-8 10-15" />
          <path d="M26 31c1-6 5-9 11-10" />
          <path d="M37 21c5-1 8 2 9 7" />
          <circle cx="46" cy="16" r="4" fill="var(--accent)" stroke="none" />
        </svg>
      </div>
      <span class="share-brand">柳州文旅智能体</span>
      <ThemeToggle class="share-theme" />
    </header>

    <main class="share-main">
      <div v-if="loading" class="share-state">正在加载行程…</div>

      <div v-else-if="error" class="share-state">
        <p class="share-error">{{ error }}</p>
        <p class="share-hint">分享链接可能已失效，或行程所属的对话已被删除。</p>
      </div>

      <template v-else-if="itinerary">
        <p class="share-intro">这份行程由柳州文旅智能体生成，可切换地图查看路线，也可保存、打印或加入手机日历。</p>
        <ItineraryCard :itinerary="itinerary" share-mode />
        <p class="share-foot">
          想去柳州玩？打开柳州文旅智能体，说出你的天数和偏好，即可获得专属行程。
        </p>
      </template>
    </main>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { itineraryApi } from '../api'
import ItineraryCard from '../components/ItineraryCard.vue'
import ThemeToggle from '../components/ThemeToggle.vue'

const route = useRoute()
const itinerary = ref(null)
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  const token = route.params.token
  if (!token) {
    loading.value = false
    error.value = '分享链接不完整'
    return
  }
  try {
    // 分享接口只返回行程内容, 地图接口需要令牌, 这里把 URL 上的令牌一起带上
    const data = await itineraryApi.share(token)
    itinerary.value = { ...data, shareToken: token }
  } catch (e) {
    error.value = e.message || '行程不存在'
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.share-page {
  min-height: 100vh;
  background: var(--bg);
  display: flex;
  flex-direction: column;
}

.share-top {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 16px 24px;
  border-bottom: 1px solid var(--line);
  background: var(--card);
}

.share-theme {
  margin-left: auto;
}

.share-logo {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  background: var(--solid);
  color: var(--solid-fg);
}

.share-brand {
  font-size: 14px;
  font-weight: 500;
  color: var(--teal-900);
}

.share-main {
  width: min(760px, 100% - 32px);
  margin: 0 auto;
  padding: 28px 0 56px;
}

.share-intro {
  font-size: 13px;
  color: var(--muted);
  margin: 0 0 14px;
}

.share-state {
  text-align: center;
  padding: 70px 20px;
  color: var(--muted);
  font-size: 14px;
}

.share-error {
  color: var(--ink);
  font-size: 15px;
  margin: 0 0 8px;
}

.share-hint {
  font-size: 13px;
  margin: 0;
}

.share-foot {
  margin: 22px 0 0;
  text-align: center;
  font-size: 12px;
  color: var(--muted);
  line-height: 1.8;
}
</style>
