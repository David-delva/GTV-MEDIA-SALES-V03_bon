import React, { useCallback, useEffect, useState } from 'react';
import { AppShell } from '../components/ui/AppShell';
import { confirmAction } from '../components/ui/ConfirmDialog';
import { Alert, Badge, Empty, Loading } from '../components/sales/SalesUi';
import { trashApi, type TrashItemDto } from '../services/api';
import { errorMessage, fdatetime } from '../utils/salesFormat';

/** Corbeille : tout ce qui a été supprimé, avec restauration. */
export function TrashPage() {
  const [items, setItems] = useState<TrashItemDto[] | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems((await trashApi.list()).data);
    } catch (err) {
      setItems([]);
      setError(errorMessage(err, 'La corbeille est indisponible.'));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const restore = async (item: TrashItemDto) => {
    if (!(await confirmAction({ title: 'Restaurer', message: `Restaurer « ${item.label} » ?`, confirmLabel: 'Restaurer' }))) return;
    setBusyId(item.id);
    setError(null);
    setNotice(null);
    try {
      await trashApi.restore(item.id);
      setNotice(`« ${item.label} » a été restauré.`);
      await load();
    } catch (err) {
      setError(errorMessage(err, 'Restauration impossible.'));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <AppShell eyebrow="Données supprimées" title="Corbeille">
      <main className="mx-auto max-w-4xl space-y-4 px-5 py-7 lg:px-8">
        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}
        {!items ? <Loading /> : items.length === 0 ? (
          <Empty title="La corbeille est vide" hint="Les éléments supprimés apparaîtront ici." />
        ) : (
          <ul className="surface-card divide-y divide-slate-100">
            {items.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                <div className="min-w-0 flex-1">
                  <p className="break-words text-sm font-bold text-slate-800">{item.label}</p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Supprimé le {fdatetime(item.deletedAt)}{item.deletedByName ? ` par ${item.deletedByName}` : ''}
                  </p>
                </div>
                <Badge label={item.kindLabel} tone="slate" />
                <button type="button" className="btn-primary !py-1.5 text-xs" disabled={busyId !== null} onClick={() => void restore(item)}>
                  {busyId === item.id ? 'Restauration…' : 'Restaurer'}
                </button>
              </li>
            ))}
          </ul>
        )}
      </main>
    </AppShell>
  );
}
