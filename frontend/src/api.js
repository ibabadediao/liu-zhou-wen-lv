/**
 * 后端接口封装
 * 所有请求携带 credentials: 'include', 让浏览器自动带上 httpOnly Cookie
 * 401 统一抛出 status=401 的错误, 由上层跳转登录页
 */

/** 后端错误提示统一取字符串: 兼容 detail 为字符串或 FastAPI 原始校验错误数组两种形态 */
function errorMessage(data, fallback) {
  const detail = data && data.detail
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail) && detail.length) {
    const msg = detail.map((e) => (typeof e === 'string' ? e : e && e.msg ? e.msg : '')).filter(Boolean).join('；')
    if (msg) return msg
  }
  return fallback
}

async function request(path, { method = 'GET', body } = {}) {
  const res = await fetch(path, {
    method,
    credentials: 'include',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })

  const data = await res.json().catch(() => ({}))
  if (res.status === 401) {
    // 优先展示后端文案(如"用户名或密码错误"), 避免登录失败被误报为登录过期
    const err = new Error(errorMessage(data, '未登录或登录已过期'))
    err.status = 401
    throw err
  }

  if (!res.ok) {
    const err = new Error(errorMessage(data, `请求失败(${res.status})`))
    err.status = res.status
    throw err
  }
  return data
}

export const authApi = {
  // 注册策略: 是否开放注册 / 是否需要邀请码
  config: () => request('/auth/config'),
  me: () => request('/auth/me'),
  login: (username, password) =>
    request('/auth/login', { method: 'POST', body: { username, password } }),
  register: (username, password, inviteCode) =>
    request('/auth/register', {
      method: 'POST',
      body: { username, password, ...(inviteCode ? { invite_code: inviteCode } : {}) },
    }),
  logout: () => request('/auth/logout', { method: 'POST' }),
}

export const sessionApi = {
  list: () => request('/sessions'),
  messages: (id) => request(`/sessions/${id}/messages`),
  remove: (id) => request(`/sessions/${id}`, { method: 'DELETE' }),
}

export const feedbackApi = {
  // 对某条助手回答点赞/点踩, 重复提交为覆盖
  submit: (messageId, payload) =>
    request(`/messages/${messageId}/feedback`, { method: 'POST', body: payload }),
  // 后台: 好评率/原因分布/最近点踩
  admin: (days = 30) => request(`/admin/feedback?days=${days}`),
  // 后台: 导出点踩问题为评测集候选
  candidates: (days = 30) => request(`/admin/feedback/candidates?days=${days}`),
}

export const kbApi = {
  list: () => request('/admin/kb/documents'),
  remove: (name) =>
    request(`/admin/kb/documents/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  reingest: (name) =>
    request(`/admin/kb/documents/${encodeURIComponent(name)}/ingest`, { method: 'POST' }),
  ingestPending: () => request('/admin/kb/documents/ingest-pending', { method: 'POST' }),
  reingestAll: () => request('/admin/kb/reingest-all', { method: 'POST' }),
}

export const userApi = {
  list: () => request('/admin/users'),
  create: (username, password, isAdmin) =>
    request('/admin/users', { method: 'POST', body: { username, password, is_admin: isAdmin } }),
  resetPassword: (id, password) =>
    request(`/admin/users/${id}/password`, { method: 'POST', body: { password } }),
  setAdmin: (id, isAdmin) =>
    request(`/admin/users/${id}/admin`, { method: 'POST', body: { is_admin: isAdmin } }),
  remove: (id) => request(`/admin/users/${id}`, { method: 'DELETE' }),
  sessions: (id) => request(`/admin/users/${id}/sessions`),
  messages: (sessionId) => request(`/admin/sessions/${sessionId}/messages`),
}

export const statsApi = {
  get: () => request('/admin/stats'),
}

export const analyticsApi = {
  // 问询热力图 + 资料缺口分析
  get: (days = 30) => request(`/admin/analytics?days=${days}`),
}

export const itineraryApi = {
  // 我的行程列表(需登录, 仅本人): 摘要字段, 按最近修改倒序; q 可按标题/景点/贴士过滤
  list: (q = '') =>
    request(q ? `/itineraries?q=${encodeURIComponent(q)}` : '/itineraries'),
  // 本人行程详情(需登录)
  get: (id) => request(`/itineraries/${id}`),
  // 保存用户对卡片的修改(需登录, 且只能改自己的)
  update: (id, payload) =>
    request(`/itineraries/${id}`, { method: 'PATCH', body: payload }),
  // 删除本人的行程(需登录)
  remove: (id) => request(`/itineraries/${id}`, { method: 'DELETE' }),
  // 分享页: 凭令牌免登录访问
  share: (token) => request(`/share/itinerary/${encodeURIComponent(token)}`),
  // 行程可行性检查(闭馆日/偏满/午餐/远郊混排, 纯规则)
  check: (id) => request(`/itineraries/${id}/check`),
  shareCheck: (token) => request(`/share/itinerary/${encodeURIComponent(token)}/check`),
  // 相邻地点真实路线与用时(步行/驾车, 带缓存)
  routes: (id) => request(`/itineraries/${id}/routes`),
  shareRoutes: (token) => request(`/share/itinerary/${encodeURIComponent(token)}/routes`),
  // 行程地图: 把条目解析为坐标(GCJ-02), 返回每天点位与路线
  getMap: (id) => request(`/itineraries/${id}/map`),
  shareMap: (token) => request(`/share/itinerary/${encodeURIComponent(token)}/map`),
  // 预算单(按人数与住宿档位: economy/comfort/quality), 纯计算
  budget: (id, people = 1, level = 'comfort') =>
    request(`/itineraries/${id}/budget?people=${people}&level=${level}`),
  shareBudget: (token, people = 1, level = 'comfort') =>
    request(`/share/itinerary/${encodeURIComponent(token)}/budget?people=${people}&level=${level}`),
}

export const seasonApi = {
  // 当季推荐: 进行中与未来 N 天即将开始的花季/节庆/时令物产
  get: (days = 30) => request(`/season?days=${days}`),
}

export const preferenceApi = {
  // 我的偏好: 跨会话生效的长期偏好
  get: () => request('/preferences'),
  // 合并保存: values 里值为空串表示删除该项
  save: (values) => request('/preferences', { method: 'PUT', body: { values } }),
  clear: () => request('/preferences', { method: 'DELETE' }),
}

export const kbTaskApi = {
  // 后台: 资料补充任务(来自资料缺口与点踩聚类)
  list: ({ status = '', q = '' } = {}) => {
    const qs = new URLSearchParams()
    if (status) qs.set('status', status)
    if (q) qs.set('q', q)
    const s = qs.toString()
    return request(`/admin/kb-tasks${s ? '?' + s : ''}`)
  },
  generate: (days = 30) => request(`/admin/kb-tasks/generate?days=${days}`, { method: 'POST' }),
  claim: (id, assignee = '') =>
    request(`/admin/kb-tasks/${id}/claim`, { method: 'POST', body: { assignee } }),
  complete: (id, note = '') =>
    request(`/admin/kb-tasks/${id}/complete`, { method: 'POST', body: { note } }),
  reopen: (id) => request(`/admin/kb-tasks/${id}/reopen`, { method: 'POST' }),
  drop: (id) => request(`/admin/kb-tasks/${id}/drop`, { method: 'POST' }),
  remove: (id) => request(`/admin/kb-tasks/${id}`, { method: 'DELETE' }),
}

export const mapApi = {
  // 地图前端配置(是否配置 JS API key / 是否可用静态路线图)
  config: () => request('/config/map'),
}

export const settingsApi = {
  get: () => request('/admin/settings'),
  save: (values) => request('/admin/settings', { method: 'PUT', body: { values } }),
  savePrompt: (name, content) =>
    request(`/admin/settings/prompts/${encodeURIComponent(name)}`, {
      method: 'PUT',
      body: { content },
    }),
}

/**
 * 管理员上传知识库文档(txt/pdf), 后端自动向量化入库
 */
export async function uploadKbDocument(file) {
  const fd = new FormData()
  fd.append('file', file)
  const res = await fetch('/admin/kb/documents', {
    method: 'POST',
    credentials: 'include',
    body: fd,
  })
  if (res.status === 401) {
    const err = new Error('未登录或登录已过期')
    err.status = 401
    throw err
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(errorMessage(data, `上传失败(${res.status})`))
  }
  return data
}

/**
 * 文件上传: multipart/form-data, 后端保存 + 解析后返回预览和全文
 */
export async function uploadFile(file) {
  const fd = new FormData()
  fd.append('file', file)
  const res = await fetch('/upload', {
    method: 'POST',
    credentials: 'include',
    body: fd,
  })
  if (res.status === 401) {
    const err = new Error('未登录或登录已过期')
    err.status = 401
    throw err
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(errorMessage(data, `上传失败(${res.status})`))
  }
  return data
}

/**
 * 流式对话: 用 fetch + ReadableStream 解析 SSE
 * (EventSource 不支持自定义请求体与 POST, 因此手写解析)
 */
export async function streamChat({ query, sessionId, uploadedFiles, replyTo, retryOf, onEvent, signal }) {
  const body = { query, session_id: sessionId }
  if (uploadedFiles && uploadedFiles.length) {
    body.uploaded_files = uploadedFiles
  }
  // 回答追问卡片时带上那轮追问的助手消息ID, 后端据此沿用原智能体
  if (replyTo) {
    body.reply_to = replyTo
  }
  // 重试"已落库但没收到回复"的用户消息: 后端复用它, 不重复落库
  if (retryOf) {
    body.retry_of = retryOf
  }

  // 空闲超时: 服务端每 10s 发一次 SSE 注释心跳, 45s 收不到任何字节视为连接已卡死,
  // 主动 abort 让上层结束 loading 并展示"重新发送", 而不是无限转圈
  const controller = new AbortController()
  let idleTimer = null
  const bump = () => {
    clearTimeout(idleTimer)
    idleTimer = setTimeout(() => controller.abort(), 45000)
  }
  const onOuterAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) controller.abort()
    else signal.addEventListener('abort', onOuterAbort, { once: true })
  }
  const timeoutError = () => {
    const err = new Error('等待回答超时，请点击「重新发送」')
    err.status = 0
    err.code = 'TIMEOUT'
    return err
  }
  bump()

  const res = await fetch('/chat', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: controller.signal,
  }).catch((e) => {
    clearTimeout(idleTimer)
    if (e?.name === 'AbortError') throw timeoutError()
    throw e
  })

  try {
    if (res.status === 401) {
      const err = new Error('未登录或登录已过期')
      err.status = 401
      throw err
    }
    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      throw new Error(errorMessage(data, `请求失败(${res.status})`))
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      let chunk
      try {
        chunk = await reader.read()
      } catch (e) {
        if (e?.name === 'AbortError') throw timeoutError()
        throw new Error('连接中断了，请点击「重新发送」')
      }
      const { value, done } = chunk
      if (done) break
      bump()
      buffer += decoder.decode(value, { stream: true })

      let idx
      while ((idx = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, idx)
        buffer = buffer.slice(idx + 2)

        let event = 'message'
        let data = ''
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) event = line.slice(6).trim()
          else if (line.startsWith('data:')) data += line.slice(5).trim()
        }
        if (!data) continue

        try {
          onEvent(event, JSON.parse(data))
        } catch {
          // 单帧解析失败不影响后续帧
        }
      }
    }
  } finally {
    clearTimeout(idleTimer)
    if (signal) signal.removeEventListener('abort', onOuterAbort)
  }
}
