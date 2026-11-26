import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // .env, .env.development... sont lus à la racine du projet (partagés avec le backend Django)
  envDir: '..',
  server: {
    port: 5173,
    // Redirige les appels /api vers le backend Express
    proxy: {
      '/api': 'http://localhost:3000',
    },
  },
  build: {
    outDir: 'dist',
  },
});
