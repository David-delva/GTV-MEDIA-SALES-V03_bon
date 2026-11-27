import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // .env, .env.development... sont lus à la racine du projet (partagés avec le backend Django)
  envDir: '..',
  server: {
    port: 5173,
    // Même origine : cookies de session et jeton CSRF fonctionnent sans CORS.
    // Redirige les appels /api vers le backend Django
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: 'dist',
  },
});
