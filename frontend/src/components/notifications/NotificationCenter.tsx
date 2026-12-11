// =============================================================================
// GTV Media Sales — Centre de notifications (commercial & admin)
//   <NotificationHost />  : surveillance, son, bannières, titre d'onglet (monté une fois dans le routeur)
//   <NotificationBell />  : cloche + panneau dans la barre du haut
// =============================================================================

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuthStore } from '../../store/authStore';
import { selectUnreadCount, useNotificationStore, type AppNotification, type NotificationKind } from '../../store/notificationStore';
import { useNotificationPolling } from '../../hooks/useNotificationPolling';
import { fcfa } from '../../utils/salesFormat';

const SOUND_URL = '/notifications/notification.mp3';
const POPUP_MS = 8000;
const BASE_TITLE = 'GTV Media Sales';

export const canReceiveNotifications = (role?: string | null) => role === 'COMMERCIAL' || role === 'ADMIN';

// ── Apparence par type ───────────────────────────────────────────────────────

const KIND: Record<NotificationKind, { tone: string; path: string }> = {
  request: {
    tone: 'bg-brand-50 text-brand-700 ring-brand-100',
    path: 'M4 4h12v9H8l-4 3V4z',
  },
  message: {
    tone: 'bg-ink-100 text-ink-700 ring-ink-200',
    path: 'M3 5h14v10H3zM3 5l7 5 7-5',
  },
  'quote-accepted': {
    tone: 'bg-success-50 text-success-700 ring-success-100',
    path: 'M5 10.5l3 3 7-7',
  },
  'quote-refused': {
    tone: 'bg-danger-50 text-danger-700 ring-danger-100',
    path: 'M6 6l8 8M14 6l-8 8',
  },
  payment: {
    tone: 'bg-warning-50 text-warning-700 ring-warning-100',
    path: 'M3 6h14v9H3zM3 9h14M6 12.5h3',
  },
};

function KindIcon({ kind, size = 'md' }: { kind: NotificationKind; size?: 'md' | 'lg' }) {
  const k = KIND[kind];
  return (
    <span className={`grid shrink-0 place-items-center rounded-full ring-1 ring-inset ${k.tone} ${size === 'lg' ? 'h-10 w-10' : 'h-8 w-8'}`} aria-hidden="true">
      <svg viewBox="0 0 20 20" className={size === 'lg' ? 'h-[18px] w-[18px]' : 'h-4 w-4'} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
        <path d={k.path} />
      </svg>
    </span>
  );
}

function timeAgo(iso: string): string {
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (s < 45) return 'à l’instant';
  const m = Math.round(s / 60);
  if (m < 60) return `il y a ${m} min`;
  const h = Math.round(m / 60);
  if (h < 24) return `il y a ${h} h`;
  const d = Math.round(h / 24);
  if (d === 1) return 'hier';
  if (d < 7) return `il y a ${d} j`;
  return new Date(iso).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
}

/** Rafraîchit l'affichage des durées relatives. */
function useTick(ms = 30_000) {
  const [, setN] = useState(0);
  useEffect(() => {
    const t = window.setInterval(() => setN((n) => n + 1), ms);
    return () => window.clearInterval(t);
  }, [ms]);
}

// ── Son ──────────────────────────────────────────────────────────────────────

let audio: HTMLAudioElement | null = null;
function playSound() {
  try {
    audio ??= new Audio(SOUND_URL);
    audio.volume = 0.7;
    audio.currentTime = 0;
    // Le navigateur peut refuser la lecture tant que l'utilisateur n'a pas interagi avec la page.
    void audio.play().catch(() => undefined);
  } catch { /* lecture audio indisponible */ }
}

// ── Hôte global ──────────────────────────────────────────────────────────────

export function NotificationHost() {
  const user = useAuthStore((s) => s.user);
  const navigate = useNavigate();
  const enabled = canReceiveNotifications(user?.role) ? user : null;
  const unread = useNotificationStore(selectUnreadCount);
  const popups = useNotificationStore((s) => s.popups);

  useEffect(() => {
    if (!enabled) useNotificationStore.getState().unload();
  }, [enabled]);

  const onNew = useCallback((items: AppNotification[]) => {
    if (!useNotificationStore.getState().muted) playSound();
    window.dispatchEvent(new CustomEvent('gtv:notification'));
    // Onglet en arrière-plan : notification du système, si l'utilisateur l'a autorisée.
    if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
      items.slice(0, 3).forEach((n) => {
        let native: Notification;
        try {
          native = new Notification(n.title, {
          body: n.amount ? `${n.body} — ${fcfa(n.amount)}` : n.body,
          icon: '/images/Logo_GabonTV.png',
          tag: n.id,
          silent: true,
          });
        } catch {
          return; // mobile : notifications réservées au service worker
        }
        native.onclick = () => {
          window.focus();
          useNotificationStore.getState().markRead(n.id);
          navigate(n.href);
          native.close();
        };
      });
    }
  }, [navigate]);

  useNotificationPolling(enabled, onNew);

  // Compteur dans le titre de l'onglet, comme une boîte de réception.
  useEffect(() => {
    const base = document.title.replace(/^\(\d+\)\s*/, '') || BASE_TITLE;
    document.title = enabled && unread > 0 ? `(${unread}) ${base}` : base;
  }, [unread, enabled]);

  if (!enabled || popups.length === 0) return null;
  return (
    <div className="pointer-events-none fixed right-4 top-[68px] z-[90] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2.5" aria-live="polite">
      {popups.map((n) => <Popup key={n.id} item={n} />)}
    </div>
  );
}

function Popup({ item }: { item: AppNotification }) {
  const navigate = useNavigate();
  const dismiss = useNotificationStore((s) => s.dismissPopup);
  const markRead = useNotificationStore((s) => s.markRead);
  const [leaving, setLeaving] = useState(false);
  const [paused, setPaused] = useState(false);

  const close = useCallback(() => {
    setLeaving(true);
    window.setTimeout(() => dismiss(item.id), 220);
  }, [dismiss, item.id]);

  useEffect(() => {
    if (paused) return;
    const t = window.setTimeout(close, POPUP_MS);
    return () => window.clearTimeout(t);
  }, [paused, close]);

  const open = () => {
    markRead(item.id);
    navigate(item.href);
    close();
  };

  return (
    <div
      role="status"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      className={`notif-popup pointer-events-auto relative overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl ${leaving ? 'is-leaving' : ''}`}
    >
      <button type="button" onClick={open} className="flex w-full items-start gap-3 p-4 pr-10 text-left">
        <KindIcon kind={item.kind} size="lg" />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-2">
            <span className="text-sm font-semibold text-slate-900">{item.title}</span>
          </span>
          <span className="mt-0.5 block truncate text-sm text-slate-600">{item.body}</span>
          {item.amount ? (
            <span className={`mt-1.5 inline-block font-mono text-sm font-medium ${item.kind === 'quote-accepted' ? 'text-success-700' : 'text-slate-900'}`}>
              {item.kind === 'quote-accepted' ? '+ ' : ''}{fcfa(item.amount)}
            </span>
          ) : null}
        </span>
      </button>
      <button
        type="button"
        onClick={close}
        aria-label="Fermer la notification"
        className="absolute right-2 top-2 grid h-7 w-7 place-items-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
      >
        <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2"><path d="M4 4l8 8M12 4l-8 8" strokeLinecap="round" /></svg>
      </button>
      <span
        aria-hidden="true"
        className="notif-timer absolute inset-x-0 bottom-0 h-0.5 bg-brand-600/50"
        style={{ animationDuration: `${POPUP_MS}ms`, animationPlayState: paused ? 'paused' : 'running' }}
      />
    </div>
  );
}

// ── Cloche + panneau ─────────────────────────────────────────────────────────

export function NotificationBell() {
  const role = useAuthStore((s) => s.user?.role);
  const items = useNotificationStore((s) => s.items);
  const muted = useNotificationStore((s) => s.muted);
  const unread = useNotificationStore(selectUnreadCount);
  const { markRead, markAllRead, clear, toggleMuted } = useNotificationStore.getState();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [ring, setRing] = useState(false);
  const [permission, setPermission] = useState<NotificationPermission | 'unsupported'>(
    typeof window !== 'undefined' && 'Notification' in window ? Notification.permission : 'unsupported'
  );
  const panel = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useTick();

  // La cloche « sonne » à chaque arrivée.
  useEffect(() => {
    const onNew = () => { setRing(false); requestAnimationFrame(() => setRing(true)); };
    window.addEventListener('gtv:notification', onNew);
    return () => window.removeEventListener('gtv:notification', onNew);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !trigger.current?.contains(t)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); trigger.current?.focus(); } };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  if (!canReceiveNotifications(role)) return null;

  const go = (n: AppNotification) => {
    markRead(n.id);
    setOpen(false);
    navigate(n.href);
  };

  const askPermission = async () => {
    if (!('Notification' in window)) return;
    setPermission(await Notification.requestPermission());
  };

  const today = new Date().toDateString();
  const groups: Array<[string, AppNotification[]]> = [
    ['Aujourd’hui', items.filter((n) => new Date(n.at).toDateString() === today)],
    ['Plus tôt', items.filter((n) => new Date(n.at).toDateString() !== today)],
  ];

  return (
    <div className="relative">
      <button
        ref={trigger}
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={unread ? `Notifications : ${unread} non lue${unread > 1 ? 's' : ''}` : 'Notifications'}
        className={`relative grid h-9 w-9 place-items-center rounded-md text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 ${open ? 'bg-slate-100 text-slate-900' : ''}`}
      >
        <svg
          viewBox="0 0 20 20"
          className={`h-[18px] w-[18px] ${ring ? 'bell-ring' : ''}`}
          onAnimationEnd={() => setRing(false)}
          fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"
        >
          <path d="M5 8a5 5 0 0110 0c0 4 1.5 5.5 1.5 5.5h-13S5 12 5 8z" />
          <path d="M8.5 16.5a1.5 1.5 0 003 0" />
        </svg>
        {unread > 0 && (
          <span className="notif-badge absolute -right-0.5 -top-0.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-danger-600 px-1 font-mono text-[10px] font-medium leading-none text-white ring-2 ring-white">
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>

      {open && (
        <div
          ref={panel}
          role="dialog"
          aria-label="Notifications"
          className="absolute right-0 top-[calc(100%+8px)] z-[60] flex max-h-[min(560px,calc(100vh-88px))] w-[min(400px,calc(100vw-1.5rem))] origin-top-right flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl animate-fade-in-scale"
        >
          <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-900">Notifications</h2>
              {unread > 0 && <span className="rounded-full bg-slate-100 px-1.5 font-mono text-2xs text-slate-600">{unread}</span>}
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={toggleMuted}
                title={muted ? 'Activer le son' : 'Couper le son'}
                aria-label={muted ? 'Activer le son' : 'Couper le son'}
                aria-pressed={!muted}
                className="grid h-8 w-8 place-items-center rounded-md text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900"
              >
                <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M3 8v4h3l4 3.5v-11L6 8H3z" />
                  {muted ? <path d="M13.5 8l4 4M17.5 8l-4 4" /> : <path d="M13.5 7.5a3.5 3.5 0 010 5M15.5 5.5a6.5 6.5 0 010 9" />}
                </svg>
              </button>
              <button
                type="button"
                onClick={markAllRead}
                disabled={unread === 0}
                className="rounded-md px-2 py-1.5 text-xs font-medium text-brand-600 transition-colors hover:bg-brand-50 disabled:text-slate-400 disabled:hover:bg-transparent"
              >
                Tout marquer comme lu
              </button>
            </div>
          </header>

          {permission === 'default' && (
            <div className="flex items-center justify-between gap-3 border-b border-slate-100 bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
              <span>Être averti même quand l’onglet est en arrière-plan.</span>
              <button type="button" onClick={() => void askPermission()} className="shrink-0 font-medium text-brand-600 hover:underline">
                Activer
              </button>
            </div>
          )}

          <div className="flex-1 overflow-y-auto">
            {items.length === 0 ? (
              <div className="px-6 py-14 text-center">
                <div className="mx-auto mb-3 grid h-11 w-11 place-items-center rounded-full border border-slate-200 bg-slate-50 text-slate-400">
                  <svg viewBox="0 0 20 20" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M5 8a5 5 0 0110 0c0 4 1.5 5.5 1.5 5.5h-13S5 12 5 8z" /><path d="M8.5 16.5a1.5 1.5 0 003 0" /></svg>
                </div>
                <p className="text-sm font-medium text-slate-800">Rien de nouveau pour l’instant</p>
                <p className="mx-auto mt-1 max-w-[260px] text-xs leading-5 text-slate-500">
                  Demandes, messages, devis acceptés et paiements apparaîtront ici dès leur arrivée.
                </p>
              </div>
            ) : (
              groups.filter(([, list]) => list.length).map(([label, list]) => (
                <section key={label}>
                  <h3 className="sticky top-0 z-[1] bg-white/95 px-4 pb-1 pt-3 text-2xs font-medium uppercase tracking-[0.06em] text-slate-500">{label}</h3>
                  <ul>
                    {list.map((n) => (
                      <li key={n.id}>
                        <button
                          type="button"
                          onClick={() => go(n)}
                          className={`group flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-slate-50 ${n.read ? '' : 'bg-brand-50/40'}`}
                        >
                          <KindIcon kind={n.kind} />
                          <span className="min-w-0 flex-1">
                            <span className="flex items-baseline justify-between gap-3">
                              <span className={`truncate text-sm ${n.read ? 'text-slate-700' : 'font-semibold text-slate-900'}`}>{n.title}</span>
                              <span className="shrink-0 text-2xs text-slate-500">{timeAgo(n.at)}</span>
                            </span>
                            <span className="mt-0.5 block truncate text-xs text-slate-600">{n.body}</span>
                            {n.amount ? <span className="mt-1 block font-mono text-xs text-slate-800">{fcfa(n.amount)}</span> : null}
                          </span>
                          <span
                            aria-label={n.read ? undefined : 'Non lue'}
                            className={`mt-2 h-2 w-2 shrink-0 rounded-full transition-opacity ${n.read ? 'opacity-0' : 'bg-brand-600'}`}
                          />
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              ))
            )}
          </div>

          {items.length > 0 && (
            <footer className="flex items-center justify-between border-t border-slate-100 px-4 py-2.5 text-xs">
              <span className="text-slate-500">{items.length} notification{items.length > 1 ? 's' : ''}</span>
              <button type="button" onClick={clear} className="font-medium text-slate-600 transition-colors hover:text-danger-700">
                Effacer l’historique
              </button>
            </footer>
          )}
        </div>
      )}
    </div>
  );
}
