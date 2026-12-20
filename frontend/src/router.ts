import { createRouter, createWebHistory } from 'vue-router'
import { session } from './api'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: () => import('./views/LoginView.vue'), meta: { public: true } },
    { path: '/', name: 'projects', component: () => import('./views/ProjectsView.vue') },
    { path: '/evaluation', name: 'evaluation', component: () => import('./views/EvaluationView.vue') },
    {
      path: '/projects/:projectId',
      component: () => import('./views/ProjectLayout.vue'),
      props: (route) => ({ projectId: Number(route.params.projectId) }),
      children: [
        { path: '', redirect: (to) => `/projects/${to.params.projectId}/library` },
        { path: 'library', name: 'library', component: () => import('./views/LibraryView.vue') },
        { path: 'ask', name: 'ask', component: () => import('./views/AskView.vue') },
        { path: 'search', name: 'search', component: () => import('./views/SearchView.vue') },
        { path: 'compare', name: 'compare', component: () => import('./views/CompareView.vue') },
        { path: 'review', name: 'review', component: () => import('./views/ReviewView.vue') },
        { path: 'stats', name: 'stats', component: () => import('./views/StatsView.vue') },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (!to.meta.public && !session.token) return { name: 'login', query: { next: to.fullPath } }
})
