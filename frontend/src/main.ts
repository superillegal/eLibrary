import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import { restoreSession, user } from './api'
import './theme.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: () => import('./pages/Catalog.vue'),
      meta: { title: 'Каталог' },
    },
    {
      path: '/books/:id(\\d+)',
      component: () => import('./pages/Book.vue'),
      meta: { title: 'Карточка книги' },
    },
    {
      path: '/discover',
      component: () => import('./pages/OpenLibrary.vue'),
      meta: { title: 'Open Library' },
    },
    {
      path: '/login',
      component: () => import('./pages/Auth.vue'),
      meta: { title: 'Вход' },
    },
    {
      path: '/register',
      component: () => import('./pages/Auth.vue'),
      meta: { title: 'Регистрация' },
    },
    {
      path: '/account',
      component: () => import('./pages/Account.vue'),
      meta: { private: true, title: 'Моя библиотека' },
    },
    {
      path: '/manage',
      component: () => import('./pages/Manage.vue'),
      meta: { private: true, title: 'Редактор каталога' },
    },
    {
      path: '/:pathMatch(.*)*',
      component: () => import('./pages/NotFound.vue'),
      meta: { title: 'Страница не найдена' },
    },
  ],
  scrollBehavior(to, from, saved) {
    return saved ?? (to.path !== from.path ? { top: 0 } : undefined)
  },
})
const initialSession = restoreSession().catch(() => undefined)
router.beforeEach(async (to) => {
  await initialSession
  if (to.meta.private && !user.value)
    return { path: '/login', query: { next: to.fullPath } }
})
router.afterEach((to) => {
  document.title = to.meta.title + ' · Переплёт'
})
createApp(App).use(router).mount('#app')
