import { createRouter, createWebHistory } from 'vue-router'
import { loadMe } from '../store/auth'
import LoginView from '../views/LoginView.vue'
import ChatView from '../views/ChatView.vue'
import ItinerariesView from '../views/ItinerariesView.vue'
import AdminView from '../views/AdminView.vue'
import ShareView from '../views/ShareView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/chat' },
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { guestOnly: true },
    },
    {
      path: '/chat',
      name: 'chat',
      component: ChatView,
      meta: { requiresAuth: true },
    },
    {
      // 用 /trips 而不是 /itineraries: 后者已被行程列表 API(GET /itineraries) 占用,
      // 浏览器直接打开会命中接口返回 JSON 而不是页面
      path: '/trips',
      name: 'itineraries',
      component: ItinerariesView,
      meta: { requiresAuth: true },
    },
    {
      path: '/admin',
      name: 'admin',
      component: AdminView,
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      // 行程分享页: 免登录, 凭服务端随机令牌访问
      path: '/share/:token',
      name: 'share',
      component: ShareView,
    },
    { path: '/:pathMatch(.*)*', redirect: '/chat' },
  ],
})

// 路由守卫: 未登录只能进登录页, 已登录不再回登录页, 非管理员不进管理页
router.beforeEach(async (to) => {
  const user = await loadMe()

  if (to.meta.requiresAuth && !user) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.meta.guestOnly && user) {
    return { name: 'chat' }
  }
  if (to.meta.requiresAdmin && !user?.is_admin) {
    return { name: 'chat' }
  }
  return true
})

export default router
