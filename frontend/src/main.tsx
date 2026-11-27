import React from 'react';
import ReactDOM from 'react-dom/client';
import { AppRouter } from './AppRouter';
import { useAuthStore } from './store/authStore';
import './index.css';

// Pose le cookie CSRF et restaure la session (/auth/me) avant le premier rendu des routes protégées
void useAuthStore.getState().init();

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <AppRouter />
  </React.StrictMode>
);
