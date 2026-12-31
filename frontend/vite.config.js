import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 后端地址, 默认 8000; 后端换端口调试时用 VITE_BACKEND=http://127.0.0.1:8011 npm run dev 覆盖
const BACKEND = process.env.VITE_BACKEND || 'http://localhost:8000'

/**
 * 只代理 XHR/fetch, 不代理浏览器的页面导航。
 * /chat 与 /admin 既是前端路由(页面), 又是后端接口前缀(POST /chat、/admin/*)。
 * 刷新页面时浏览器发的是 GET + Accept: text/html, 若被代理到后端,
 * 后端 SPA 回退会返回 dist/index.html, 而 dev 服务器上没有其中的 /assets/index-xxxx.js,
 * 模块脚本取回 HTML → MIME 校验失败 → 白屏。这里把页面导航交还 Vite 自己的 index.html。
 */
function htmlBypass(req) {
  if (req.method !== 'GET') return undefined
  const accept = req.headers.accept || ''
  return accept.includes('text/html') ? '/index.html' : undefined
}

// 开发态将后端接口代理到 8000 端口, 使 Cookie 保持同源(浏览器按 host 存 Cookie, 端口不同不影响)
export default defineConfig({
  plugins: [vue()],
  server: {
    host: true,
    port: 5173,
    // 允许 cpolar 等内网穿透域名访问（前导点表示匹配所有子域名）
    allowedHosts: ['.cpolar.top'],
    proxy: {
      '/auth': BACKEND,
      '/chat': { target: BACKEND, bypass: htmlBypass },
      '/sessions': BACKEND,
      '/health': BACKEND,
      '/config': BACKEND,
      '/admin': { target: BACKEND, bypass: htmlBypass },
      '/files': BACKEND,
      // 行程卡片详情与编辑(GET/PATCH /itineraries/{id})
      '/itineraries': BACKEND,
      // 分享页: 页面路由 /share/{token} 交给 Vite, 接口 /share/itinerary/{token} 走后端
      '/share': { target: BACKEND, bypass: htmlBypass },
      // 回答反馈(POST /messages/{id}/feedback)
      '/messages': BACKEND,
      // 当季推荐(GET /season)
      '/season': BACKEND,
      // 结构化景点信息表(GET /attractions)
      '/attractions': BACKEND,
      // 我的偏好(GET/PUT/DELETE /preferences)
      '/preferences': BACKEND,
    },
  },
})
