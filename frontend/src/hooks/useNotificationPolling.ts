// =============================================================================
// Surveille les événements commerciaux à partir des API existantes
// (aucun endpoint dédié côté backend) et alimente le centre de notifications :
//   · nouvelles demandes de devis des visiteurs
//   · nouveaux messages clients non lus
//   · devis acceptés / refusés par le client depuis son espace
//   · paiements déclarés en attente de validation
// =============================================================================

import { useEffect, useRef } from 'react';
import { visitorApi } from '../services/api';
import { messagesApi, paymentsApi, quotesApi } from '../services/salesApi';
import { useNotificationStore, type AppNotification } from '../store/notificationStore';
import type { AuthUser } from '../types/auth';

const VISIBLE_INTERVAL = 20_000;
const HIDDEN_INTERVAL = 45_000;
/** Au-delà, un événement n'est plus « nouveau ». */
const WINDOW_MS = 7 * 24 * 3600 * 1000;

const recent = (iso: string | null | undefined) => !!iso && Date.now() - new Date(iso).getTime() < WINDOW_MS;

type Source = { key: string; fetch: (user: AuthUser) => Promise<AppNotification[]> };

const SOURCES: Source[] = [
  {
    key: 'requests',
    fetch: async () => (await visitorApi.inbox()).data
      .filter((r) => recent(r.submittedAt))
      .map((r) => ({
        id: `request:${r.reference}`,
        kind: 'request',
        title: 'Nouvelle demande de devis',
        body: [r.companyName, r.fullName].filter(Boolean).join(' · '),
        amount: r.plan.reduce((sum, line) => sum + (line.grossTotal || 0), 0) || undefined,
        href: '/demandes-visiteurs',
        at: r.submittedAt,
        read: false,
      })),
  },
  {
    key: 'messages',
    fetch: async () => (await messagesApi.threads()).data
      .filter((t) => t.unread > 0 && recent(t.lastAt))
      .map((t) => ({
        id: `message:${t.clientId}:${t.lastAt}`,
        kind: 'message',
        title: 'Nouveau message',
        body: `${t.clientName} · ${t.unread} non lu${t.unread > 1 ? 's' : ''}`,
        href: `/messages?client=${t.clientId}`,
        at: t.lastAt,
        read: false,
      })),
  },
  {
    key: 'quotes',
    fetch: async () => (await quotesApi.list({ scope: 'all' })).data
      .filter((q) => (q.status === 'ACCEPTED' || q.status === 'REFUSED') && q.decidedVia === 'PORTAL' && recent(q.clientDecisionAt))
      .map((q) => ({
        id: `quote:${q.id}:${q.status}`,
        kind: q.status === 'ACCEPTED' ? 'quote-accepted' : 'quote-refused',
        title: q.status === 'ACCEPTED' ? 'Devis accepté' : 'Devis refusé',
        body: `${q.clientName} · ${q.reference}`,
        amount: q.totalTtc,
        href: `/devis/${q.id}`,
        at: q.clientDecisionAt as string,
        read: false,
      })),
  },
  {
    key: 'payments',
    fetch: async (user) => (await paymentsApi.list()).data
      .filter((p) => p.status === 'PENDING' && !p.cancelledAt && p.receivedByName !== user.name && recent(p.createdAt))
      .map((p) => ({
        id: `payment:${p.id}`,
        kind: 'payment',
        title: 'Paiement à valider',
        body: `${p.clientName} · ${p.invoiceReference}`,
        amount: p.amount,
        href: `/factures/${p.invoiceId}`,
        at: p.createdAt,
        read: false,
      })),
  },
];

/** Démarre la surveillance tant que `user` est défini ; appelle `onNew` à chaque lot de nouveautés. */
export function useNotificationPolling(user: AuthUser | null, onNew: (items: AppNotification[]) => void) {
  const latest = useRef(onNew);
  latest.current = onNew;

  useEffect(() => {
    if (!user) return;
    const store = useNotificationStore.getState();
    store.load(user.id);

    let alive = true;
    let timer: number | undefined;
    // Une source refusée (droits insuffisants) n'est plus interrogée pendant la session.
    const disabled = new Set<string>();

    const cycle = async () => {
      const results = await Promise.allSettled(
        SOURCES.filter((s) => !disabled.has(s.key)).map(async (s) => {
          try {
            return { key: s.key, events: await s.fetch(user) };
          } catch (err) {
            const status = (err as { status?: number })?.status;
            if (status === 401 || status === 403 || status === 404) disabled.add(s.key);
            throw err;
          }
        })
      );
      if (!alive) return;
      const fresh: AppNotification[] = [];
      for (const r of results) {
        if (r.status === 'fulfilled') fresh.push(...useNotificationStore.getState().ingest(r.value.key, r.value.events));
      }
      if (fresh.length) latest.current(fresh);
    };

    const schedule = () => {
      timer = window.setTimeout(async () => {
        await cycle().catch(() => undefined);
        if (alive) schedule();
      }, document.hidden ? HIDDEN_INTERVAL : VISIBLE_INTERVAL);
    };

    const onVisible = () => { if (!document.hidden) void cycle().catch(() => undefined); };

    void cycle().catch(() => undefined).finally(() => alive && schedule());
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      alive = false;
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [user]);
}
