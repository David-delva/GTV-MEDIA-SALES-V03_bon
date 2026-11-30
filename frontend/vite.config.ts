// =============================================================================
// GTV Media Sales — Configuration Vite (frontend React)
// Aucun proxy : Vite ne sert QUE le frontend. Les requêtes de l'API partent du
// navigateur directement vers Django (VITE_API_URL, ex. http://localhost:8000/api).
// Django autorise l'origine du frontend via CORS_ALLOWED_ORIGINS + CSRF_TRUSTED_ORIGINS.
// =============================================================================

import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],

  // Un seul jeu de fichiers .env à la racine du dépôt, partagé avec Django.
  envDir: '..',

  server: {
    host: true,        // écoute sur 0.0.0.0 (nécessaire dans le conteneur Docker)
    port: 5173,
    strictPort: true,  // échoue plutôt que de changer de port : Django n'autorise que :5173
  },
});
