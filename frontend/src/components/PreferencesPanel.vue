<template>
  <div class="pref-mask" @click.self="$emit('close')">
    <div class="pref-panel" role="dialog" aria-label="我的偏好">
      <div class="pref-head">
        <div>
          <h3>我的偏好</h3>
          <p>保存后会跨会话生效：推荐、问答与排行程默认按这里的偏好来；与本次对话里明确说的要求冲突时，以本次为准。</p>
        </div>
        <button class="pref-close" type="button" aria-label="关闭" @click="$emit('close')">×</button>
      </div>

      <div v-if="loading" class="pref-empty">加载中…</div>
      <div v-else-if="error" class="pref-empty is-error">
        {{ error }}
        <button type="button" class="pref-link" @click="load">重试</button>
      </div>
      <form v-else class="pref-form" @submit.prevent="save">
        <label v-for="f in fields" :key="f.key" class="pref-row">
          <span class="pref-label">{{ f.label }}</span>
          <input
            v-model="draft[f.key]"
            class="pref-input"
            maxlength="120"
            :placeholder="f.hint"
          />
        </label>
        <p v-if="notice" class="pref-notice" :class="{ err: noticeError }">{{ notice }}</p>
        <div class="pref-actions">
          <button class="pref-btn primary" type="submit" :disabled="saving">
            {{ saving ? '保存中…' : '保存偏好' }}
          </button>
          <button class="pref-btn" type="button" :disabled="saving || !hasAny" @click="clearAll">
            一键清空
          </button>
          <span class="pref-tip">清空后立即失效，不保留历史。</span>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { preferenceApi } from '../api'

const emit = defineEmits(['close', 'saved'])

const loading = ref(true)
const saving = ref(false)
const error = ref('')
const fields = ref([])
const draft = ref({})
const savedSnapshot = ref('{}')
const notice = ref('')
const noticeError = ref(false)

const hasAny = computed(() => {
  // 已有保存的偏好或表单里填了内容都允许清空/保存
  return Object.values(draft.value).some((v) => String(v || '').trim())
})

function applyPayload(data) {
  fields.value = data?.fields || []
  const next = {}
  for (const f of fields.value) next[f.key] = ''
  for (const item of data?.items || []) {
    if (item.key in next) next[item.key] = item.value || ''
  }
  draft.value = next
  savedSnapshot.value = JSON.stringify(next)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    applyPayload(await preferenceApi.get())
  } catch (e) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

async function save() {
  if (saving.value) return
  saving.value = true
  notice.value = ''
  noticeError.value = false
  try {
    // 只提交有变化的字段，未改的项不重复写库
    const prev = JSON.parse(savedSnapshot.value || '{}')
    const values = {}
    for (const f of fields.value) {
      const val = String(draft.value[f.key] || '').trim()
      if (val !== String(prev[f.key] || '').trim()) values[f.key] = val
    }
    if (!Object.keys(values).length) {
      notice.value = '没有改动需要保存'
      return
    }
    applyPayload(await preferenceApi.save(values))
    notice.value = '已保存，之后的对话会自动带上这些偏好'
    emit('saved', fields.value.filter((f) => draft.value[f.key]).length)
  } catch (e) {
    notice.value = e.message || '保存失败'
    noticeError.value = true
  } finally {
    saving.value = false
  }
}

async function clearAll() {
  if (!window.confirm('清空全部偏好？清空后 AI 将不再记住这些信息。')) return
  saving.value = true
  notice.value = ''
  noticeError.value = false
  try {
    applyPayload(await preferenceApi.clear())
    notice.value = '已清空全部偏好'
    emit('saved', 0)
  } catch (e) {
    notice.value = e.message || '清空失败'
    noticeError.value = true
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.pref-mask {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  background: var(--scrim);
}

.pref-panel {
  width: min(560px, 100%);
  max-height: min(86vh, 720px);
  overflow-y: auto;
  padding: 18px 20px 16px;
  border-radius: 16px;
  background: var(--card, #fff);
  border: 1px solid var(--line, #e3ebe8);
  box-shadow: 0 24px 60px rgba(11, 40, 35, 0.22);
}

.pref-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.pref-head h3 {
  margin: 0 0 4px;
  font-size: 16px;
  color: var(--teal-900, #0f3d35);
}

.pref-head p {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--muted, #6b7d78);
}

.pref-close {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 8px;
  background: var(--bg, #f4f8f7);
  color: var(--muted, #6b7d78);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}

.pref-empty {
  padding: 26px 0;
  text-align: center;
  font-size: 13px;
  color: var(--muted, #6b7d78);
}

.pref-empty.is-error {
  color: var(--danger);
}

.pref-link {
  margin-left: 6px;
  border: none;
  background: none;
  color: var(--teal-700, #0e7c6b);
  cursor: pointer;
  text-decoration: underline;
}

.pref-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.pref-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.pref-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--teal-900, #0f3d35);
}

.pref-input {
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--line, #e3ebe8);
  border-radius: 9px;
  background: var(--bg, #f4f8f7);
  color: var(--ink, #14211e);
  font-size: 13px;
  outline: none;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.pref-input:focus {
  border-color: var(--teal-700, #0e7c6b);
  background: var(--card, #fff);
}

.pref-notice {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--teal-700, #0e7c6b);
}

.pref-notice.err {
  color: var(--danger);
}

.pref-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 4px;
}

.pref-btn {
  padding: 8px 14px;
  border-radius: 9px;
  border: 1px solid var(--line, #e3ebe8);
  background: var(--bg, #f4f8f7);
  color: var(--ink, #14211e);
  font-size: 12.5px;
  cursor: pointer;
}

.pref-btn.primary {
  border-color: var(--solid);
  background: var(--solid);
  color: var(--solid-fg);
}

.pref-btn:disabled {
  opacity: 0.55;
  cursor: default;
}

.pref-btn.primary:hover:not(:disabled) {
  background: var(--solid-hover);
  border-color: var(--solid-hover);
}

.pref-tip {
  font-size: 11px;
  color: var(--muted, #6b7d78);
}
</style>
