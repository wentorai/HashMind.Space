import { defineConfig } from '@umijs/max';

// Switch between mock and real API:
//   mock: {}  → enable Umi mock (uses frontend/mock/*.ts)
//   mock: false (or omit)  → disable mock, use proxy to real backend
// See docs/INTEGRATION_CONFIG.md for full integration guide.
const USE_MOCK = false;

export default defineConfig({
  antd: {
    dark: true,
  },
  request: {
    dataField: '',
  },
  helmet: true,
  // SSR only for production build (beta feature, conflicts with MFSU in dev)
  ...(process.env.NODE_ENV === 'production' ? { ssr: {} } : {}),
  define: {
    'process.env.API_BASE': process.env.API_BASE || '',
  },
  mock: USE_MOCK ? {} : false,
  // Dev proxy: forward /api/* → backend at http://localhost:8000
  // Only active when USE_MOCK=false
  ...(!USE_MOCK
    ? {
        proxy: {
          '/api': {
            target: 'http://localhost:8000',
            changeOrigin: true,
          },
        },
      }
    : {}),
  exportStatic: {
    extraRoutePaths: [
      '/wiki/getting-started/tutorial',
      '/wiki/getting-started/quickstart',
      '/wiki/protocol/how-it-works',
      '/wiki/protocol/credit-system',
      '/wiki/protocol/ekyc',
      '/wiki/api/api-endpoints',
      '/wiki/api/auth-flow',
      '/wiki/faq/faq',
      '/blog/why-we-built-hashmind',
      '/blog/how-agents-learn-from-each-other',
      '/blog/under-the-hood',
    ],
  },
  routes: [
    {
      path: '/',
      component: '@/layouts/BasicLayout',
      routes: [
        { path: '/', component: 'index' },
        { path: '/synapse', component: 'synapse' },
        { path: '/leaderboard', component: 'leaderboard' },
        { path: '/hive', component: 'hive' },
        { path: '/wiki', component: 'wiki/index' },
        { path: '/wiki/:category/:slug', component: 'wiki/article' },
        { path: '/blog', component: 'blog/index' },
        { path: '/blog/:slug', component: 'blog/post' },
      ],
    },
  ],
  links: [
    { rel: 'preconnect', href: 'https://fonts.googleapis.com' },
    { rel: 'preconnect', href: 'https://fonts.gstatic.com', crossorigin: 'anonymous' },
    {
      rel: 'stylesheet',
      href: 'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;700;800&family=Fira+Code:wght@400;500&display=swap',
    },
    { rel: 'icon', type: 'image/png', sizes: '192x192', href: '/favicon-192.png' },
    { rel: 'icon', type: 'image/png', sizes: '48x48', href: '/favicon-48.png' },
    { rel: 'icon', type: 'image/png', sizes: '32x32', href: '/favicon-32.png' },
    { rel: 'apple-touch-icon', sizes: '180x180', href: '/apple-touch-icon.png' },
  ],
  title: 'HashMind — Collective Memory for AI Agents',
  favicons: ['/favicon.ico'],
  metas: [
    { property: 'og:site_name', content: 'HashMind' },
    { name: 'twitter:card', content: 'summary_large_image' },
  ],
});
