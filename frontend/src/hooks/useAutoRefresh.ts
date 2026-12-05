// Rafraîchit un écran à intervalle régulier tant qu'il est visible, et au retour sur l'onglet.

import { useEffect, useRef } from 'react';

export function useAutoRefresh(refresh: () => void, intervalMs = 5000) {
  const latest = useRef(refresh);
  latest.current = refresh;
  useEffect(() => {
    const tick = () => { if (!document.hidden) latest.current(); };
    const timer = window.setInterval(tick, intervalMs);
    document.addEventListener('visibilitychange', tick);
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', tick); };
  }, [intervalMs]);
}
