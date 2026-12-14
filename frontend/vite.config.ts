import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  base: '/ui/',
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/v1/public': {
        target: 'https://genesisworld.dk',
        changeOrigin: true,
        secure: true,
      },
      '/health/ready': {
        target: 'https://genesisworld.dk',
        changeOrigin: true,
        secure: true,
      },
    },
  },
})
