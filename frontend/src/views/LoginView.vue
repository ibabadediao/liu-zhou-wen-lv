<template>
  <div class="page">
    <ThemeToggle class="theme-corner" />

    <!-- 左侧：自然色基调 + 真实柳江河道。登录前先让人看见产品长什么样 -->
    <aside class="showcase">
      <!-- 柳江城区段真实河道（OSM 水系投影，含"壶城"大回弯）。
           宽粉带是江面，细线是岸线，沿线一朵花瓣随水流移动 -->
      <div class="sc-map" aria-hidden="true">
        <svg viewBox="0 0 520 522" fill="none">
          <defs>
            <path id="riverPath" pathLength="1" d="M88.2 11.5 Q97.2 46.4 99.9 67.2 Q102.6 87.9 99.5 102.9 Q96.3 117.8 85.4 139.6 Q74.5 161.4 74.5 173.6 Q74.5 185.7 79.6 190.9 Q84.8 196.2 89.6 198.3 Q94.4 200.4 104.2 201.6 Q114.1 202.7 123.0 201.3 Q132.0 199.8 140.1 202.3 Q148.2 204.7 152.8 208.7 Q157.3 212.8 190.3 226.1 Q223.3 239.4 239.9 249.3 Q256.5 259.2 260.0 267.9 Q263.4 276.7 261.8 289.9 Q260.2 303.2 262.3 317.0 Q264.4 330.8 267.1 334.6 Q269.8 338.3 275.0 340.6 Q280.2 342.9 289.0 342.2 Q297.8 341.5 303.5 335.0 Q309.3 328.4 306.2 309.3 Q303.1 290.3 306.4 258.9 Q309.7 227.6 309.4 217.1 Q309.2 206.6 306.6 197.7 Q304.0 188.7 306.3 178.5 Q308.5 168.2 318.3 160.1 Q328.1 152.0 334.1 150.0 Q340.1 148.0 346.0 146.9 Q351.8 145.7 373.6 148.0 Q395.4 150.3 404.7 147.9 Q413.9 145.5 421.6 137.6 Q429.4 129.7 433.6 117.1 Q437.9 104.5 446.7 88.9 Q455.4 73.3 464.2 69.2 Q473.0 65.0 480.7 64.5 Q488.4 64.1 492.7 64.8 Q497.1 65.6 502.5 69.3 Q507.8 73.1 512.5 80.4 Q517.1 87.8 517.0 95.8 Q516.8 103.9 494.5 127.1 Q472.2 150.3 470.7 163.9 Q469.2 177.5 471.5 195.1 Q473.8 212.6 472.1 223.0 Q470.4 233.5 457.1 265.1 Q443.8 296.7 419.0 331.2 Q394.3 365.6 386.0 401.2 Q377.6 436.7 380.1 445.9 Q382.5 455.1 387.2 457.1 Q391.9 459.0 395.8 459.6 Q399.6 460.2 410.8 455.1 Q422.0 450.0 428.8 451.0 Q435.5 452.1 441.5 456.2 Q447.4 460.3 447.4 463.7 Q447.4 467.1 437.8 477.4 Q428.2 487.7 425.3 500.7 Q422.5 513.7 456.2 517.3 Q489.9 520.8 495.5 518.2 Q501.1 515.6 510.6 518.0 L520.0 520.5" />
          </defs>
          <use href="#riverPath" class="river-bed" />
          <use href="#riverPath" class="river-line" />
          <use href="#riverPath" class="river-flow" />
          <circle class="city-halo" cx="287.7" cy="306.6" r="9" />
          <circle class="city-dot" cx="287.7" cy="306.6" r="4.2" />
          <text class="city-name" x="299" y="302">柳州</text>
          <g class="river-petal">
            <ellipse rx="2.6" ry="4.6" fill="var(--accent)" />
            <animateMotion dur="18s" begin="0.8s" repeatCount="indefinite" rotate="auto">
              <mpath href="#riverPath" />
            </animateMotion>
          </g>
        </svg>
      </div>

      <!-- 飘落的紫荆花瓣：4 片，极慢，只在左栏 -->
      <span class="petal p1" aria-hidden="true"></span>
      <span class="petal p2" aria-hidden="true"></span>
      <span class="petal p3" aria-hidden="true"></span>
      <span class="petal p4" aria-hidden="true"></span>

      <p class="sc-brand anim a1">
        <span class="sc-mark" aria-hidden="true">
          <!-- 紫荆花：五瓣，柳州市花 -->
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none">
            <g fill="var(--accent)">
              <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" />
              <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(72 12 12)" />
              <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(144 12 12)" />
              <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(216 12 12)" />
              <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(288 12 12)" />
            </g>
            <circle cx="12" cy="12" r="1.3" fill="#fff" />
          </svg>
        </span>
        柳州文旅智能体
      </p>

      <div class="sc-hero">
        <h1 class="anim a2">一条柳江，<br />半城山水半城<em class="sc-pink">粉</em>。</h1>
        <p class="anim a3">问景点、找螺蛳粉、排行程，交给懂柳州本地的 AI 助手。</p>
      </div>

      <!-- 产品窗口：贴住页面底边，底部圆角归零 -->
      <div class="sc-window anim a4">
        <header class="win-head">
          <b>行程助手</b>
          <span>示例对话</span>
        </header>

        <div class="win-body">
          <p class="sc-ask">帮我排个柳州三日游，想爬山，也要吃粉</p>

          <article class="plan">
            <header class="plan-head">
              <strong>柳州 · 3 天 2 夜</strong>
              <span class="plan-tag">AI 生成</span>
            </header>

            <ul class="plan-days">
              <li>
                <em>D1</em>
                <div>
                  <b>柳江与老城</b>
                  <span>游船看夜景 · 窑埠古镇</span>
                </div>
                <i>09:30</i>
              </li>
              <li>
                <em>D2</em>
                <div>
                  <b>融水苗寨</b>
                  <span>爬山 · 长桌宴</span>
                </div>
                <i>08:00</i>
              </li>
              <li>
                <em>D3</em>
                <div>
                  <b>工业与粉</b>
                  <span>五菱工厂 · 老牌粉店</span>
                </div>
                <i>10:00</i>
              </li>
            </ul>

            <footer class="plan-foot">
              <span><b>3</b> 天</span>
              <span><b>7</b> 处</span>
              <span><b>¥860</b> 预算</span>
            </footer>
          </article>

          <p class="sc-input">
            <span>还想加个宵夜…</span>
            <i aria-hidden="true">
              <svg viewBox="0 0 12 12" width="11" height="11" fill="none">
                <path d="M6 9.6V2.6M3.1 5.5 6 2.6l2.9 2.9" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </i>
          </p>
        </div>
      </div>
    </aside>

    <!-- 右侧：表单。只放需要动手的东西 -->
    <main class="auth-wrap">
      <div class="auth">
        <!-- 窄屏时左栏隐藏，品牌标记在这里补回来 -->
        <p class="auth-brand anim b1">
          <span class="sc-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none">
              <g fill="var(--accent)">
                <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" />
                <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(72 12 12)" />
                <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(144 12 12)" />
                <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(216 12 12)" />
                <ellipse cx="12" cy="7.4" rx="2.5" ry="3.5" transform="rotate(288 12 12)" />
              </g>
              <circle cx="12" cy="12" r="1.3" fill="#fff" />
            </svg>
          </span>
          柳州文旅智能体
        </p>

        <h2 class="auth-title anim b1">{{ mode === 'login' ? '欢迎回来' : '创建账号' }}</h2>
        <p class="lede anim b2">
          {{
            mode === 'login'
              ? '用同一个账号继续你的柳州行程。'
              : '注册后可以保存行程，分享给同行的人。'
          }}
        </p>

        <div class="seg anim b3" role="tablist" aria-label="登录或注册">
          <button
            type="button"
            role="tab"
            :aria-selected="mode === 'login'"
            :class="{ on: mode === 'login' }"
            @click="switchMode('login')"
          >
            登录
          </button>
          <button
            v-if="allowRegister"
            type="button"
            role="tab"
            :aria-selected="mode === 'register'"
            :class="{ on: mode === 'register' }"
            @click="switchMode('register')"
          >
            注册
          </button>
        </div>

        <form @submit.prevent="submit" novalidate>
          <label class="field anim b4">
            <span class="sr-only">用户名</span>
            <input
              v-model.trim="username"
              type="text"
              autocomplete="username"
              placeholder="用户名"
              maxlength="32"
              required
            />
          </label>

          <label class="field anim b5">
            <span class="sr-only">密码</span>
            <input
              v-model="password"
              type="password"
              :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
              placeholder="密码，至少 6 位"
              maxlength="64"
              required
            />
          </label>

          <label v-if="mode === 'register' && inviteRequired" class="field anim b5">
            <span class="sr-only">邀请码</span>
            <input
              v-model.trim="inviteCode"
              type="text"
              autocomplete="off"
              placeholder="邀请码"
              maxlength="64"
              required
            />
          </label>

          <p class="err" v-if="error" role="alert">{{ error }}</p>

          <button class="primary anim b6" type="submit" :disabled="loading">
            <span v-if="!loading">{{ mode === 'login' ? '登录' : '创建账号' }}</span>
            <span v-else class="spin" aria-label="处理中"></span>
          </button>
        </form>

        <p class="alt anim b7">
          <template v-if="mode === 'login'">
            <template v-if="allowRegister">
              还没有账号？<button type="button" @click="switchMode('register')">立即注册</button>
            </template>
            <template v-else>当前未开放注册，请联系管理员开通账号</template>
          </template>
          <template v-else>
            已有账号？<button type="button" @click="switchMode('login')">返回登录</button>
          </template>
        </p>
      </div>

      <footer class="foot anim b7">柳州文旅智能体 · 2026</footer>
    </main>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { login, register } from '../store/auth'
import ThemeToggle from '../components/ThemeToggle.vue'
import { authApi } from '../api'

const router = useRouter()
const route = useRoute()

const mode = ref('login')
const username = ref('')
const password = ref('')
const inviteCode = ref('')
const error = ref('')
const loading = ref(false)
// 注册策略由后端下发: 允许关闭注册, 或要求邀请码
const allowRegister = ref(true)
const inviteRequired = ref(false)

onMounted(async () => {
  try {
    const cfg = await authApi.config()
    allowRegister.value = cfg.allow_register !== false
    inviteRequired.value = Boolean(cfg.invite_required)
    if (!allowRegister.value && mode.value === 'register') mode.value = 'login'
  } catch {
    // 策略读取失败按默认开放处理, 真正提交时仍由后端把关
  }
})

function switchMode(next) {
  if (next === 'register' && !allowRegister.value) return
  mode.value = next
  error.value = ''
}

async function submit() {
  error.value = ''

  if (username.value.length < 3) {
    error.value = '用户名至少 3 位'
    return
  }
  if (password.value.length < 6) {
    error.value = '密码至少 6 位'
    return
  }
  if (mode.value === 'register' && inviteRequired.value && !inviteCode.value) {
    error.value = '请填写邀请码'
    return
  }

  loading.value = true
  try {
    if (mode.value === 'login') {
      await login(username.value, password.value)
    } else {
      await register(username.value, password.value, inviteCode.value)
    }
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/chat'
    router.replace(redirect)
  } catch (e) {
    error.value = e.message || '操作失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
/* ==========================================================
   登录页 · 「蓝天、碧水、绿树」自然色为基调 + 紫荆粉点缀
   - 左栏：天光（蓝天）→ 碧水青白的竖向过渡，真实柳江河道用碧水青描出，
     紫荆花瓣是河面上唯一的粉——呼应"粉为局部点缀色"
   - 右栏保持青白，只放需要动手的东西
   - 层次靠字重、留白、发丝线；动效只在装饰层和入场
   ========================================================== */
.page {
  position: relative;
  display: flex;
  min-height: 100vh;
  background: var(--bg);
}

/* 右上角主题切换：两个主题下都放在表单区上方，不压左栏插画 */
.theme-corner {
  position: absolute;
  top: 16px;
  right: 16px;
  z-index: 6;
}

/* ================= 左：自然色展示区 ================= */
.showcase {
  position: relative;
  flex: 0 0 50%;
  max-width: 780px;
  display: flex;
  flex-direction: column;
  padding: 40px clamp(40px, 4vw, 64px) 0;
  /* 蓝天在顶，碧水在下：一整块自然色底 */
  background: linear-gradient(180deg, var(--wash-1) 0%, var(--wash-2) 40%, var(--wash-3) 70%, var(--wash-4) 100%);
  border-right: 1px solid var(--line);
  overflow: hidden;
}

/* 柳江真实河道：从左上流到右下，贯穿整个展示区 */
.sc-map {
  position: absolute;
  z-index: 0;
  top: -196px;
  right: -170px;
  width: min(116%, 800px);
  pointer-events: none;
}

.sc-map svg {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}

.sc-map use {
  fill: none;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* 江面：碧水青宽带，清透不抢字 */
.river-bed {
  stroke: var(--river-bed);
  stroke-width: 16;
  opacity: 0.9;
}

/* 岸线：碧水深青细线，自左上向右下描出 */
.river-line {
  stroke: var(--water);
  stroke-width: 1.1;
  opacity: 0.45;
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: river-draw 2.6s var(--ease-out) 0.15s forwards;
}

@keyframes river-draw {
  to {
    stroke-dashoffset: 0;
  }
}

/* 水纹：短虚线段缓慢流动，比江面略深一档的碧水 */
.river-flow {
  stroke: var(--river-flow);
  stroke-width: 1.6;
  opacity: 0.6;
  stroke-dasharray: 0.012 0.034;
  animation: river-flow 10s linear infinite;
}

@keyframes river-flow {
  to {
    stroke-dashoffset: -1;
  }
}

/* 城中点：碧水深青圆点 + 呼吸光环（粉色留给花瓣和"粉"字） */
.city-dot {
  fill: var(--water-deep);
}

.city-halo {
  fill: none;
  stroke: var(--water);
  stroke-width: 1.4;
  transform-box: fill-box;
  transform-origin: center;
  animation: halo 3s ease-out infinite;
}

@keyframes halo {
  0% {
    transform: scale(0.5);
    opacity: 0.65;
  }
  100% {
    transform: scale(1.9);
    opacity: 0;
  }
}

.city-name {
  fill: var(--water-deep);
  font-size: 11px;
  letter-spacing: 0.16em;
  opacity: 0.85;
}

/* 沿江移动的一朵花瓣 */
.river-petal {
  opacity: 0.9;
}

/* 飘落的紫荆花瓣：4 片，极慢 */
.petal {
  position: absolute;
  z-index: 0;
  top: -22px;
  width: 11px;
  height: 8px;
  border-radius: 80% 0 80% 0;
  background: var(--accent);
  opacity: 0;
  pointer-events: none;
  animation: petal-fall var(--t, 20s) linear infinite;
  animation-delay: var(--d, 0s);
}

.petal.p1 {
  left: 12%;
  --dx: 70px;
  --rot: 240deg;
  --t: 19s;
  --d: 0.5s;
}

.petal.p2 {
  left: 58%;
  width: 9px;
  height: 7px;
  --dx: -46px;
  --rot: -200deg;
  --t: 24s;
  --d: 5s;
}

.petal.p3 {
  left: 82%;
  --dx: 34px;
  --rot: 180deg;
  --t: 21s;
  --d: 10s;
}

.petal.p4 {
  left: 34%;
  width: 8px;
  height: 6px;
  --dx: -60px;
  --rot: -260deg;
  --t: 27s;
  --d: 15s;
}

@keyframes petal-fall {
  0% {
    transform: translate3d(0, 0, 0) rotate(0deg);
    opacity: 0;
  }
  9% {
    opacity: 0.62;
  }
  82% {
    opacity: 0.48;
  }
  100% {
    transform: translate3d(var(--dx, 40px), 94vh, 0) rotate(var(--rot, 220deg));
    opacity: 0;
  }
}

/* 内容层压在河道之上 */
.sc-brand,
.sc-hero,
.sc-window {
  position: relative;
  z-index: 1;
}

/* 入场：只动 transform + opacity，错峰 0.08s 一档 */
.anim {
  animation: rise-in 0.72s var(--ease-out) both;
}

.a1 {
  animation-delay: 0.05s;
}
.a2 {
  animation-delay: 0.14s;
}
.a3 {
  animation-delay: 0.24s;
}
.a4 {
  animation-delay: 0.34s;
}
.b1 {
  animation-delay: 0.2s;
}
.b2 {
  animation-delay: 0.3s;
}
.b3 {
  animation-delay: 0.4s;
}
.b4 {
  animation-delay: 0.48s;
}
.b5 {
  animation-delay: 0.56s;
}
.b6 {
  animation-delay: 0.64s;
}
.b7 {
  animation-delay: 0.74s;
}

@keyframes rise-in {
  from {
    opacity: 0;
    transform: translateY(18px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.sc-brand {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 0;
  flex-shrink: 0;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--ink-soft);
}

.sc-mark {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--mark-bg);
  box-shadow: 0 4px 12px rgba(24, 52, 58, 0.14);
}

/* 全页唯一的"封面"位置：字号压得住版面 */
.sc-hero {
  max-width: 470px;
  margin: auto 0;
}

.sc-hero h1 {
  margin: 0;
  font-size: clamp(30px, 3.1vw, 42px);
  font-weight: 600;
  line-height: 1.26;
  letter-spacing: -0.02em;
  color: var(--ink);
}

/* 句末的"粉"：紫荆粉 + 一道淡粉高光，双关紫荆花与螺蛳粉 */
.sc-pink {
  position: relative;
  font-style: normal;
  color: var(--accent-deep);
  background: linear-gradient(transparent 64%, var(--flower-hi) 64%, var(--flower-hi) 94%, transparent 94%);
  padding: 0 0.03em;
}

.sc-hero p {
  margin: 16px 0 0;
  max-width: 30em;
  font-size: 14px;
  line-height: 1.8;
  color: var(--muted);
}

/* 窗口：撑满内容区、贴住页面底边、底部圆角归零 */
.sc-window {
  flex-shrink: 0;
  width: 100%;
  margin: 0;
  background: var(--card);
  border: 1px solid var(--line);
  border-bottom: none;
  border-radius: var(--r-3) var(--r-3) 0 0;
  box-shadow: 0 -10px 42px rgba(24, 52, 58, 0.08);
  overflow: hidden;
}

.win-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  background: var(--bg-paper);
  border-bottom: 1px solid var(--line);
}

.win-head b {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-soft);
}

.win-head span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 10.5px;
  letter-spacing: 0.08em;
  color: var(--faint);
}

/* 窗口标题旁一枚紫荆粉圆点，与 logo 的粉色呼应 */
.win-head span::before {
  content: '';
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
}

.win-body {
  display: flex;
  flex-direction: column;
  gap: 11px;
  padding: 16px 16px 20px;
}

/* 用户提问：靠右，圆角只收右下角，像一条真实的对话 */
.sc-ask {
  align-self: flex-end;
  max-width: 84%;
  margin: 0;
  padding: 10px 13px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--ink);
  background: var(--bg-hover);
  border-radius: 10px 10px 4px 10px;
}

.plan {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  overflow: hidden;
}

.plan-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--line);
}

.plan-head strong {
  font-size: 13px;
  font-weight: 600;
  letter-spacing: -0.005em;
}

.plan-tag {
  flex-shrink: 0;
  padding: 2px 7px;
  font-size: 10.5px;
  font-weight: 500;
  color: var(--water-deep);
  background: var(--bg-paper);
  border-radius: 4px;
}

.plan-days {
  list-style: none;
  margin: 0;
  padding: 0 14px;
}

.plan-days li {
  display: grid;
  grid-template-columns: 20px 1fr auto;
  gap: 10px;
  align-items: baseline;
  padding: 10px 0;
}

.plan-days li + li {
  border-top: 1px solid var(--line);
}

.plan-days em {
  font-style: normal;
  font-size: 10.5px;
  letter-spacing: 0.04em;
  color: var(--accent-deep);
  font-variant-numeric: tabular-nums;
}

/* 四季彩城：三天各取一个低彩度点缀色，柳绿 → 紫荆粉 → 金 */
.plan-days li:nth-child(1) em {
  color: var(--willow);
}

.plan-days li:nth-child(3) em {
  color: var(--gold);
}

.plan-days i {
  font-style: normal;
  font-size: 11px;
  letter-spacing: 0.02em;
  color: var(--faint);
  font-variant-numeric: tabular-nums;
}

.plan-days b {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}

.plan-days span {
  display: block;
  margin-top: 1px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--muted);
}

.plan-foot {
  display: flex;
  gap: 20px;
  padding: 10px 14px;
  font-size: 12px;
  color: var(--muted);
  border-top: 1px solid var(--line);
  background: var(--bg-paper);
}

.plan-foot b {
  margin-right: 2px;
  font-weight: 600;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

/* 输入框示意：让"这是一个能对话的产品"一眼可辨 */
.sc-input {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 2px 0 0;
  padding: 8px 8px 8px 13px;
  font-size: 12.5px;
  color: var(--faint);
  background: var(--card);
  border: 1px solid var(--line-strong);
  border-radius: var(--r-2);
}

.sc-input i {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  flex-shrink: 0;
  border-radius: 5px;
  background: var(--solid);
  color: var(--solid-fg);
}

/* ================= 右：表单 ================= */
.auth-wrap {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg);
}

.auth {
  width: 100%;
  max-width: 372px;
  margin: auto;
  padding: 0 var(--s-5);
  display: flex;
  flex-direction: column;
  align-items: center;
}

.auth-brand {
  display: none;
  align-items: center;
  gap: 9px;
  margin: 0 0 22px;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--ink-soft);
}

.auth-title {
  margin: 0;
  font-size: clamp(23px, 2.1vw, 27px);
  font-weight: 600;
  line-height: 1.32;
  letter-spacing: -0.015em;
  text-align: center;
  color: var(--ink);
}

.lede {
  margin: 8px 0 var(--s-5);
  font-size: var(--fs-base);
  line-height: 1.65;
  color: var(--muted);
  text-align: center;
  max-width: 32ch;
}

/* 分段控件：浅青槽 + 白滑块 */
.seg {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  margin-bottom: var(--s-5);
  border-radius: var(--r-2);
  background: var(--seg-bg);
}

.seg button {
  padding: 6px 20px;
  border-radius: var(--r-1);
  font-size: var(--fs-sm);
  font-weight: 500;
  color: var(--muted);
  transition:
    background var(--dur-1) ease,
    color var(--dur-1) ease;
}

.seg button:hover {
  color: var(--ink);
}

.seg button.on {
  background: var(--card);
  color: var(--ink);
  box-shadow: var(--shadow-sm);
}

form {
  width: 100%;
}

.field {
  display: block;
  margin-bottom: 10px;
}

.field input {
  width: 100%;
  height: 44px;
  padding: 0 12px;
  font-size: var(--fs-base);
  color: var(--ink);
  background: var(--card);
  border: 1px solid var(--line-strong);
  border-radius: var(--r-2);
  outline: none;
  transition:
    border-color var(--dur-1) ease,
    box-shadow var(--dur-1) ease;
}

.field input::placeholder {
  color: var(--faint);
}

.field input:hover {
  border-color: var(--water);
}

.field input:focus {
  border-color: var(--water-deep);
  box-shadow: 0 0 0 3px rgba(53, 105, 122, 0.14);
}

.err {
  margin: 10px 0 0;
  padding: 9px 12px;
  font-size: var(--fs-sm);
  color: var(--danger);
  background: var(--danger-soft);
  border-radius: var(--r-1);
}

/* 主按钮：墨青实心，稳得住青白底 */
.primary {
  width: 100%;
  height: 44px;
  margin-top: 14px;
  display: grid;
  place-items: center;
  font-size: var(--fs-base);
  font-weight: 500;
  color: var(--solid-fg);
  background: var(--solid);
  border-radius: var(--r-2);
  transition:
    background var(--dur-1) ease,
    transform var(--dur-1) ease,
    box-shadow var(--dur-1) ease;
}

.primary:hover:not(:disabled) {
  background: var(--solid-hover);
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.18);
}

.primary:active:not(:disabled) {
  transform: translateY(1px);
}

.primary:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.spin {
  width: 16px;
  height: 16px;
  border: 1.5px solid var(--spinner-track);
  border-top-color: var(--solid-fg);
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.alt {
  margin: var(--s-4) 0 0;
  font-size: var(--fs-sm);
  color: var(--muted);
  text-align: center;
}

.alt button {
  padding: 2px;
  font-weight: 500;
  color: var(--water-deep);
  text-decoration: underline;
  text-underline-offset: 3px;
  transition: color var(--dur-1) ease;
}

.alt button:hover {
  color: var(--ink);
}

.foot {
  padding: 0 var(--s-5) var(--s-5);
  font-size: var(--fs-xs);
  color: var(--faint);
  text-align: center;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* 减少动态偏好：保留静态最终态，藏掉纯装饰动效 */
@media (prefers-reduced-motion: reduce) {
  .river-line {
    stroke-dashoffset: 0;
  }

  .river-flow,
  .city-halo,
  .river-petal,
  .petal {
    display: none;
  }

  .anim {
    animation: none;
    opacity: 1;
    transform: none;
  }
}

/* 窄屏：藏掉展示区，回到单列 */
@media (max-width: 960px) {
  .page {
    display: block;
  }

  .showcase {
    display: none;
  }

  .auth-wrap {
    min-height: 100vh;
    padding: 6vh 0;
  }

  .auth-brand {
    display: flex;
  }

  .foot {
    padding-bottom: var(--s-6);
  }
}
</style>
