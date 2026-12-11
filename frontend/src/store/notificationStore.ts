// =============================================================================
// GTV Media Sales — Centre de notifications (commercial & admin)
// État local, persisté par utilisateur dans le navigateur : liste des
// notifications, événements déjà vus (pour ne jamais notifier deux fois),
// préférence de son.
// =============================================================================

import { create } from 'zustand';

export type NotificationKind = 'request' | 'message' | 'quote-accepted' | 'quote-refused' | 'payment';

export interface AppNotification {
  /** Clé stable de l'événement (sert aussi à dédoublonner). */
  id: string;
  kind: NotificationKind;
  title: string;
  body: string;
  amount?: number;
  href: string;
  at: string;
  read: boolean;
}

interface Persisted {
  seen: string[];
  items: AppNotification[];
  muted: boolean;
  /** Sources déjà inventoriées : leur contenu existant n'est pas notifié. */
  sources: string[];
}

interface NotificationState extends Persisted {
  userId: string | null;
  /** Notifications à afficher en bannière (coin de l'écran). */
  popups: AppNotification[];
  load: (userId: string) => void;
  unload: () => void;
  /** Enregistre les événements observés ; renvoie ceux qui sont nouveaux. */
  ingest: (source: string, events: AppNotification[]) => AppNotification[];
  markRead: (id: string) => void;
  markAllRead: () => void;
  clear: () => void;
  dismissPopup: (id: string) => void;
  toggleMuted: () => void;
}

const MAX_ITEMS = 60;
const MAX_SEEN = 800;
const storageKey = (userId: string) => `gtv.notifications.${userId}`;

const EMPTY: Persisted = { seen: [], items: [], muted: false, sources: [] };

function read(userId: string): Persisted {
  try {
    const raw = localStorage.getItem(storageKey(userId));
    return raw ? { ...EMPTY, ...(JSON.parse(raw) as Partial<Persisted>) } : { ...EMPTY };
  } catch {
    return { ...EMPTY };
  }
}

function write(state: NotificationState) {
  if (!state.userId) return;
  const data: Persisted = { seen: state.seen, items: state.items, muted: state.muted, sources: state.sources };
  try { localStorage.setItem(storageKey(state.userId), JSON.stringify(data)); } catch { /* stockage plein : sans gravité */ }
}

export const useNotificationStore = create<NotificationState>()((set, get) => {
  const update = (patch: Partial<NotificationState>) => {
    set(patch);
    write(get());
  };

  return {
    ...EMPTY,
    userId: null,
    popups: [],

    load: (userId) => {
      if (get().userId === userId) return;
      set({ userId, popups: [], ...read(userId) });
    },

    unload: () => set({ userId: null, popups: [], ...EMPTY }),

    ingest: (source, events) => {
      const state = get();
      const seen = new Set(state.seen);
      const fresh = events.filter((e) => !seen.has(e.id));
      const known = state.sources.includes(source);
      if (fresh.length === 0) {
        if (!known) update({ sources: [...state.sources, source] });
        return [];
      }
      fresh.forEach((e) => seen.add(e.id));
      const nextSeen = Array.from(seen).slice(-MAX_SEEN);

      // Premier passage sur cette source : on mémorise l'existant sans rien signaler.
      if (!known) {
        update({ seen: nextSeen, sources: [...state.sources, source] });
        return [];
      }

      const sorted = [...fresh].sort((a, b) => b.at.localeCompare(a.at));
      update({
        seen: nextSeen,
        items: [...sorted, ...state.items].slice(0, MAX_ITEMS),
        popups: [...sorted.slice(0, 3), ...state.popups].slice(0, 3),
      });
      return sorted;
    },

    markRead: (id) => update({ items: get().items.map((n) => (n.id === id ? { ...n, read: true } : n)) }),
    markAllRead: () => update({ items: get().items.map((n) => ({ ...n, read: true })) }),
    clear: () => update({ items: [] }),
    dismissPopup: (id) => set({ popups: get().popups.filter((n) => n.id !== id) }),
    toggleMuted: () => update({ muted: !get().muted }),
  };
});

export const selectUnreadCount = (s: NotificationState) => s.items.reduce((n, item) => n + (item.read ? 0 : 1), 0);
