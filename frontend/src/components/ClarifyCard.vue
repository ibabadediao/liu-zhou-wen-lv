<template>
  <section class="cl-card" :class="{ 'is-done': disabled || submitted }">
    <header class="cl-head">
      <span class="cl-tag">
        <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M21 12a8.5 8.5 0 0 1-8.5 8.5c-1.4 0-2.7-.3-3.9-.9L3 21l1.4-4.7A8.5 8.5 0 1 1 21 12z" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M8.5 10.5h.01M12 10.5h.01M15.5 10.5h.01" stroke-linecap="round" />
        </svg>
        想先听听你的想法
      </span>
      <span v-if="submitted" class="cl-state">已提交</span>
      <span v-else-if="disabled" class="cl-state">已回答</span>
    </header>

    <p v-if="clarify.intro" class="cl-intro">{{ clarify.intro }}</p>

    <div v-for="(q, qi) in questions" :key="q.id || qi" class="cl-q">
      <p class="cl-q-title">
        <span class="cl-q-no">{{ qi + 1 }}</span>
        <span class="cl-q-text">{{ q.question }}</span>
        <em v-if="q.multiple" class="cl-q-tag">可多选</em>
      </p>

      <div v-if="q.options && q.options.length" class="cl-opts">
        <button
          v-for="opt in q.options"
          :key="opt"
          type="button"
          class="cl-opt"
          :class="{ on: isSelected(q, opt) }"
          :disabled="disabled || submitted"
          :aria-pressed="isSelected(q, opt)"
          @click="toggle(q, opt)"
        >
          <svg v-if="isSelected(q, opt)" viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.6">
            <path d="M5 12.5l4.5 4.5L19 7.5" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          {{ opt }}
        </button>
      </div>

      <input
        v-if="q.allowCustom !== false"
        v-model="custom[q.id]"
        type="text"
        class="cl-input"
        maxlength="60"
        :disabled="disabled || submitted"
        :placeholder="q.options && q.options.length ? '其他想法（自己填写）' : '说说你的想法…'"
        @keydown.enter.prevent="submit"
      />
    </div>

    <footer class="cl-foot">
      <span class="cl-hint">
        {{ submitted ? '已提交，正在继续为你安排…' : disabled ? '这张追问已回答' : '选好后提交，也可以直接在下方输入框回复' }}
      </span>
      <button
        v-if="!disabled && !submitted"
        type="button"
        class="cl-submit"
        :disabled="!canSubmit"
        @click="submit"
      >
        提交回答
        <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M4 12h15M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </footer>
  </section>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'

const props = defineProps({
  clarify: { type: Object, required: true },
  // 只有会话里最新一条消息且不在发送中才可作答; 历史里的追问卡片置灰只读
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['submit'])

const questions = computed(() => props.clarify?.questions || [])
// q.id -> 已选选项(单选为 string, 多选为 string[])
const answers = reactive({})
// q.id -> 用户自己填写的补充文字
const custom = reactive({})
const submitted = ref(false)

function isSelected(q, opt) {
  const v = answers[q.id]
  return Array.isArray(v) ? v.includes(opt) : v === opt
}

function toggle(q, opt) {
  if (props.disabled || submitted.value) return
  if (q.multiple) {
    const cur = Array.isArray(answers[q.id]) ? [...answers[q.id]] : []
    const idx = cur.indexOf(opt)
    if (idx >= 0) cur.splice(idx, 1)
    else cur.push(opt)
    answers[q.id] = cur
  } else {
    // 再点一次取消选择, 避免选错后无法回到"未选"
    answers[q.id] = answers[q.id] === opt ? '' : opt
  }
}

const hasAnswer = computed(() =>
  questions.value.some((q) => {
    const v = answers[q.id]
    const picked = Array.isArray(v) ? v.length > 0 : !!v
    return picked || !!(custom[q.id] || '').trim()
  })
)

const canSubmit = computed(() => !props.disabled && !submitted.value && hasAnswer.value)

function compose() {
  const lines = []
  questions.value.forEach((q) => {
    const parts = []
    const v = answers[q.id]
    if (Array.isArray(v)) parts.push(...v)
    else if (v) parts.push(v)
    const c = (custom[q.id] || '').trim()
    if (c) parts.push(c)
    if (!parts.length) return
    const label = (q.question || '').replace(/[？?：:\s]+$/g, '')
    lines.push(`${lines.length + 1}. ${label}：${parts.join('、')}`)
  })
  if (!lines.length) return ''
  return `（回答上面的问题）\n${lines.join('\n')}`
}

function submit() {
  if (!canSubmit.value) return
  const text = compose()
  if (!text) return
  submitted.value = true
  emit('submit', { text })
}
</script>

<style scoped>
.cl-card {
  max-width: 640px;
  margin-top: 10px;
  padding: 15px 17px 13px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  box-shadow: var(--shadow-sm);
  transition: opacity var(--dur-2) ease;
}

.cl-card.is-done {
  opacity: 0.78;
}

.cl-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.cl-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: var(--r-pill);
  font-size: 11.5px;
  font-weight: 500;
  color: var(--accent-deep);
  background: var(--accent-soft);
}

.cl-state {
  font-size: 11.5px;
  color: var(--muted);
}

.cl-intro {
  margin: 0 0 12px;
  font-size: 14px;
  line-height: 1.65;
  color: var(--ink);
}

.cl-q + .cl-q {
  margin-top: 14px;
  padding-top: 13px;
  border-top: 1px dashed var(--line);
}

.cl-q-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  margin: 0 0 9px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--ink);
  line-height: 1.5;
}

.cl-q-no {
  display: inline-grid;
  place-items: center;
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  border-radius: 50%;
  font-size: 11px;
  font-weight: 600;
  color: var(--water-deep);
  background: var(--water-soft);
}

.cl-q-text {
  flex: 1;
  min-width: 0;
}

.cl-q-tag {
  padding: 1px 7px;
  border-radius: var(--r-pill);
  font-size: 10.5px;
  font-style: normal;
  color: var(--muted);
  background: var(--bg);
  border: 1px solid var(--line);
}

.cl-opts {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.cl-opt {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 13px;
  font-size: 13px;
  line-height: 1.4;
  color: var(--ink-soft);
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  transition: all var(--dur-1) ease;
  cursor: pointer;
}

.cl-opt:hover:not(:disabled) {
  color: var(--ink);
  border-color: var(--line-strong);
  background: var(--bg-hover);
}

.cl-opt.on {
  color: var(--water-deep);
  background: var(--water-soft);
  border-color: var(--water);
  font-weight: 500;
}

.cl-opt:disabled {
  cursor: default;
}

.cl-input {
  width: 100%;
  margin-top: 8px;
  padding: 7px 10px;
  font-size: 13px;
  font-family: inherit;
  color: var(--ink);
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  outline: none;
  transition: border-color var(--dur-1) ease, background var(--dur-1) ease;
}

.cl-input::placeholder {
  color: var(--faint);
}

.cl-input:focus {
  background: var(--card);
  border-color: var(--water);
}

.cl-input:disabled {
  cursor: default;
}

.cl-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 14px;
}

.cl-hint {
  font-size: 12px;
  line-height: 1.5;
  color: var(--muted);
}

.cl-submit {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
  padding: 7px 14px;
  font-size: 13px;
  font-weight: 500;
  color: var(--solid-fg);
  background: var(--solid);
  border-radius: var(--r-2);
  transition: background var(--dur-1) ease, opacity var(--dur-1) ease;
  cursor: pointer;
}

.cl-submit:hover:not(:disabled) {
  background: var(--solid-hover);
}

.cl-submit:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

@media (max-width: 640px) {
  .cl-foot {
    flex-direction: column;
    align-items: stretch;
    gap: 8px;
  }

  .cl-submit {
    justify-content: center;
  }
}
</style>
