import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { Alert, Empty, Loading } from '../components/sales/SalesUi';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { messagesApi } from '../services/salesApi';
import type { MessageThreadDto } from '../services/salesApi';
import { errorMessage, fdatetime } from '../utils/salesFormat';

export function MessagesPage() {
  const [threads, setThreads] = useState<MessageThreadDto[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    messagesApi.threads()
      .then(({ data }) => { setThreads(data); setError(null); })
      .catch((err) => setError(errorMessage(err, 'Chargement impossible.')));
  };
  useEffect(load, []);
  useAutoRefresh(load, 3000);

  return (
    <AppShell eyebrow="Relation client" title="Messages des clients">
      <main className="mx-auto max-w-4xl px-5 py-7 lg:px-8">
        <p className="mb-5 text-sm text-slate-500">Échanges avec les clients via leur espace client. Pour écrire à un nouveau client, ouvrez sa fiche (onglet Messages).</p>
        {error && <Alert>{error}</Alert>}
        {!threads ? <Loading /> : threads.length === 0 ? <Empty title="Aucune conversation" /> : (
          <ul className="surface-card divide-y divide-slate-100">
            {threads.map((t) => (
              <li key={t.clientId}>
                <Link to={`/clients/${t.clientId}?tab=messages`} className="flex items-center gap-3 px-5 py-4 hover:bg-slate-50">
                  <span className="grid h-9 w-9 place-items-center rounded-full bg-[#eef3fb] text-xs font-bold text-[#0055B8]">{t.clientName.charAt(0)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold text-slate-800">{t.clientName}</span>
                    <span className="text-xs text-slate-500">{t.total} message(s) · dernier le {fdatetime(t.lastAt)}</span>
                  </span>
                  {t.unread > 0 && <span className="rounded-full bg-[#0055B8] px-2.5 py-0.5 text-xs font-bold text-white">{t.unread} non lu{t.unread > 1 ? 's' : ''}</span>}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </main>
    </AppShell>
  );
}
