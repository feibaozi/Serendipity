import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {
              name: 'vendor-react',
              test: /[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/,
              priority: 30,
            },
            {
              name: 'vendor-motion',
              test: /[\\/]node_modules[\\/](motion|motion-dom|motion-utils|framer-motion)[\\/]/,
              priority: 28,
            },
            {
              name: 'pro-chart-kit',
              test: /[\\/]src[\\/]components[\\/]charts[\\/]pro[\\/]/,
              priority: 26,
            },
            {
              name: 'vendor-icons',
              test: /[\\/]node_modules[\\/]lucide-react[\\/]/,
              priority: 25,
            },
            {
              name: 'vendor-ui',
              test: /[\\/]node_modules[\\/](cmdk|sonner|@radix-ui|tailwind-merge|clsx)[\\/]/,
              priority: 24,
            },
            {
              name: 'vendor-lightweight-charts',
              test: /[\\/]node_modules[\\/]lightweight-charts[\\/]/,
              priority: 23,
            },
            {
              name: 'vendor-table',
              test: /[\\/]node_modules[\\/]@tanstack[\\/]/,
              priority: 22,
            },
            {
              name: 'vendor-echarts',
              test: /[\\/]node_modules[\\/](echarts|zrender)[\\/]/,
              priority: 20,
            },
            {
              name: 'vendor-three',
              test: /[\\/]node_modules[\\/]three[\\/]/,
              priority: 19,
            },
          ],
        },
      },
    },
  },
  server: {
    proxy: {
      '/api': {
        target: process.env.SERENDIPITY_API_PROXY_TARGET || 'http://127.0.0.1:8703',
        changeOrigin: true,
        xfwd: true,
      },
    },
  },
});
