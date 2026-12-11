// =============================================================================
// Boîte de réception : conversations clients à gauche, échange sélectionné à droite.
// =============================================================================

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { Alert } from '../components/sales/SalesUi';
import { MessageThread, initials } from '../components/sales/MessageThread';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { useAuthStore } from '../store/authStore';
import { appendMessage, messagesApi } from '../services/salesApi';
import type { MessageDto, MessageThreadDto } from '../services/salesApi';
import { errorMessage } from '../utils/salesFormat';

// Teinte d'avatar stable par client (dérivée du nom), dans la palette de marque.
const AVATAR_TONES = [
  'bg-brand-100 text-brand-800',
  'bg-success-100 text-success-800',
  'bg-warning-100 text-warning-800',
  'bg-violet-100 text-violet-800',
  'bg-danger-100 text-danger-800',
  'bg-slate-200 text-slate-700',
];
function avatarTone(name: string) {
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
  return AVATAR_TONES[h % AVATAR_TONES.length];
}

function Avatar({ name, size = 'md' }: { name: string; size?: 'md' | 'lg' }) {
  return (
    <span className={`grid shrink-0 place-items-center rounded-full font-semibold ${avatarTone(name)} ${size === 'lg' ? 'h-10 w-10 text-sm' : 'h-9 w-9 text-xs'}`} aria-hidden="true">
      {initials(name)}
    </span>
  );
}

function shortWhen(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const yesterday = new Date();
  yesterday.setDate(now.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === yesterday.toDateString()) return 'Hier';
  if (now.getTime() - d.getTime() < 6 * 86400_000) return d.toLocaleDateString('fr-FR', { weekday: 'short' });
  return d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
}

function longWhen(iso: string): string {
  return new Date(iso).toLocaleString('fr-FR', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });
}

type Filter = 'all' | 'unread';

export function MessagesPage() {
  const role = useAuthStore((s) => s.user?.role);
  const canWrite = role === 'ADMIN' || role === 'COMMERCIAL';
  const [params, setParams] = useSearchParams();
  const selectedId = params.get('client');

  const [threads, setThreads] = useState<MessageThreadDto[] | null>(null);
  const [messages, setMessages] = useState<MessageDto[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');

  const loadThreads = useCallback(() => {
    messagesApi.threads()
      .then(({ data }) => { setThreads(data); setError(null); })
      .catch((err) => setError(errorMessage(err, 'Chargement impossible.')));
  }, []);

  // Évite qu'une réponse tardive d'une autre conversation n'écrase celle affichée.
  const current = useRef(selectedId);
  current.current = selectedId;
  const loadMessages = useCallback((clientId: string) => {
    messagesApi.list(clientId)
      .then(({ data }) => { if (current.current === clientId) setMessages(data); })
      .catch((err) => setError(errorMessage(err, 'Conversation indisponible.')));
  }, []);

  useEffect(loadThreads, [loadThreads]);
  useEffect(() => {
    setMessages(null);
    if (selectedId) loadMessages(selectedId);
  }, [selectedId, loadMessages]);

  useAutoRefresh(() => {
    loadThreads();
    if (selectedId) loadMessages(selectedId);
  }, 3000);

  const sorted = useMemo(() => {
    const q = query.trim().toLowerCase();
    return [...(threads ?? [])]
      .sort((a, b) => b.lastAt.localeCompare(a.lastAt))
      .filter((t) => (filter === 'all' || t.unread > 0) && (!q || t.clientName.toLowerCase().includes(q)));
  }, [threads, query, filter]);

  const unreadTotal = (threads ?? []).reduce((n, t) => n + (t.unread > 0 ? 1 : 0), 0);
  const selected = threads?.find((t) => t.clientId === selectedId) ?? null;
  const select = (clientId: string | null) => setParams(clientId ? { client: clientId } : {}, { replace: false });

  return (
    <AppShell eyebrow="Relation client" title="Messages" hideBanner>
      <main className="grid min-h-0 bg-white lg:grid-cols-[340px_minmax(0,1fr)]" style={{ height: 'calc(100vh - var(--topbar-h))' }}>
        {/* ── Liste des conversations ── */}
        <aside className={`min-h-0 flex-col border-r border-slate-200 ${selectedId ? 'hidden lg:flex' : 'flex'}`} aria-label="Conversations">
          <div className="border-b border-slate-200 px-4 pb-3 pt-4">
            <div className="flex items-baseline justify-between">
              <h1 className="text-lg font-semibold text-slate-900">Messages</h1>
              {unreadTotal > 0 && <span className="text-xs text-slate-500"><span className="font-mono font-medium text-brand-700">{unreadTotal}</span> non lue{unreadTotal > 1 ? 's' : ''}</span>}
            </div>
            <label className="relative mt-3 block">
              <span className="sr-only">Rechercher un client</span>
              <svg viewBox="0 0 16 16" className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" fill="none" stroke="currentColor" strokeWidth="1.8"><circle cx="7" cy="7" r="4.5" /><path d="M10.5 10.5L14 14" strokeLinecap="round" /></svg>
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Rechercher un client…" className="form-control !min-h-[34px] !py-1.5 pl-8 text-sm" />
            </label>
            <div className="segmented mt-3 w-full" role="group" aria-label="Filtrer">
              <button type="button" className="flex-1" aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>Toutes</button>
              <button type="button" className="flex-1" aria-pressed={filter === 'unread'} onClick={() => setFilter('unread')}>Non lues{unreadTotal ? ` (${unreadTotal})` : ''}</button>
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto">
            {!threads ? (
              <div className="space-y-4 p-4" aria-hidden="true">
                {[0, 1, 2, 3, 4].map((i) => (
                  <div key={i} className="flex items-center gap-3">
                    <span className="skeleton h-9 w-9 !rounded-full" />
                    <span className="flex-1 space-y-2"><span className="skeleton h-3 w-2/3" /><span className="skeleton h-2.5 w-1/3" /></span>
                  </div>
                ))}
              </div>
            ) : sorted.length === 0 ? (
              <p className="px-6 py-12 text-center text-sm text-slate-500">
                {threads.length === 0 ? 'Aucune conversation pour l’instant.' : filter === 'unread' ? 'Tout est lu.' : 'Aucun client ne correspond.'}
              </p>
            ) : (
              <ul className="stagger">
                {sorted.map((t) => {
                  const active = t.clientId === selectedId;
                  const unread = t.unread > 0;
                  return (
                    <li key={t.clientId}>
                      <button
                        type="button"
                        onClick={() => select(t.clientId)}
                        aria-current={active ? 'true' : undefined}
                        className={`relative flex w-full items-center gap-3 px-4 py-3 text-left transition-colors ${
                          active ? 'bg-brand-50' : 'hover:bg-slate-50'
                        }`}
                      >
                        {active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r bg-brand-600" aria-hidden="true" />}
                        <Avatar name={t.clientName} />
                        <span className="min-w-0 flex-1">
                          <span className="flex items-baseline justify-between gap-2">
                            <span className={`truncate text-sm ${unread ? 'font-semibold text-slate-900' : 'text-slate-800'}`}>{t.clientName}</span>
                            <span className={`shrink-0 text-2xs ${unread ? 'font-medium text-brand-700' : 'text-slate-400'}`}>{shortWhen(t.lastAt)}</span>
                          </span>
                          <span className="mt-0.5 flex items-center justify-between gap-2">
                            <span className="truncate text-xs text-slate-500">
                              {unread ? `${t.unread} nouveau${t.unread > 1 ? 'x' : ''} message${t.unread > 1 ? 's' : ''}` : `${t.total} message${t.total > 1 ? 's' : ''}`}
                            </span>
                            {unread && (
                              <span className="grid h-[18px] min-w-[18px] place-items-center rounded-full bg-brand-600 px-1 font-mono text-[10px] font-medium text-white">
                                {t.unread}
                              </span>
                            )}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>

        {/* ── Conversation ── */}
        <section className={`min-h-0 flex-col ${selectedId ? 'flex' : 'hidden lg:flex'}`} aria-label="Conversation">
          {error && <div className="p-4"><Alert>{error}</Alert></div>}
          {!selectedId ? (
            <div className="flex flex-1 flex-col items-center justify-center bg-slate-50 px-6 text-center">
              <div className="mb-4 grid h-12 w-12 place-items-center rounded-full border border-slate-200 bg-white text-slate-400">
                <svg viewBox="0 0 20 20" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M3 5h14v9H8l-4 3V5z" strokeLinejoin="round" /></svg>
              </div>
              <p className="font-medium text-slate-800">Sélectionnez une conversation</p>
              <p className="mt-1 max-w-sm text-sm text-slate-500">
                Les clients vous écrivent depuis leur espace client. Pour écrire à un nouveau client, ouvrez sa fiche, onglet Messages.
              </p>
            </div>
          ) : (
            <>
              <header className="flex items-center gap-3 border-b border-slate-200 px-4 py-3 sm:px-5">
                <button type="button" onClick={() => select(null)} aria-label="Retour aux conversations"
                  className="grid h-8 w-8 place-items-center rounded-md text-slate-500 hover:bg-slate-100 lg:hidden">
                  <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M10 3L5 8l5 5" strokeLinecap="round" strokeLinejoin="round" /></svg>
                </button>
                <Avatar name={selected?.clientName ?? '?'} size="lg" />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-slate-900">{selected?.clientName ?? 'Conversation'}</p>
                  {selected && <p className="text-xs text-slate-500">{selected.total} message{selected.total > 1 ? 's' : ''} · dernier échange le {longWhen(selected.lastAt)}</p>}
                </div>
                <Link to={`/clients/${selectedId}`} className="btn-secondary !min-h-[32px] !px-3 !py-1 text-xs">
                  Fiche client
                </Link>
              </header>
              <div className="min-h-0 flex-1">
                {!messages ? (
                  <div className="h-full space-y-4 bg-slate-50 p-6" aria-hidden="true">
                    <span className="skeleton h-10 w-1/2" />
                    <span className="skeleton ml-auto h-10 w-2/5" />
                    <span className="skeleton h-14 w-3/5" />
                  </div>
                ) : (
                  <MessageThread
                    key={selectedId}
                    fill
                    messages={messages}
                    viewer="STAFF"
                    readOnly={!canWrite}
                    allowInternal
                    emptyHint="Aucun échange. Le client voit ces messages dans son espace client et reçoit un e-mail."
                    onSend={async (body, isInternal) => {
                      const { data } = await messagesApi.post(selectedId, body, isInternal);
                      setMessages((current) => appendMessage(current ?? [], data));
                      loadThreads();
                    }}
                  />
                )}
              </div>
            </>
          )}
        </section>
      </main>
    </AppShell>
  );
}
