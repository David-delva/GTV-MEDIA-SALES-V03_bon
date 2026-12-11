import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AppShell } from '../components/ui/AppShell';
import { confirmAction } from '../components/ui/ConfirmDialog';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { Alert, Badge, Empty, Loading } from '../components/sales/SalesUi';
import { useAuthStore } from '../store/authStore';
import { trashApi, type TrashItemDto } from '../services/api';
import { errorMessage, fdatetime } from '../utils/salesFormat';

interface Zone { zone: string; label: string; items: TrashItemDto[] }

/** Une zone d'origine : ses éléments, avec « Plus » au-delà de 10. */
function ZoneSection({ zone, canWrite, busyId, onRestore, onPurge, onEmpty }: {
  zone: Zone;
  canWrite: boolean;
  busyId: string | null;
  onRestore: (item: TrashItemDto) => void;
  onPurge: (item: TrashItemDto) => void;
  onEmpty: (zone: Zone) => void;
}) {
  const more = useShowMore(zone.items);
  return (
    <section className="surface-card">
      <header className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-5 py-3">
        <h2 className="text-sm font-semibold text-slate-800">{zone.label}</h2>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-2xs font-semibold text-slate-600">{zone.items.length}</span>
        {canWrite && (
          <button type="button" disabled={busyId !== null} onClick={() => onEmpty(zone)}
            className="ml-auto text-xs font-semibold text-red-700 hover:underline disabled:opacity-40">
            Vider cette zone
          </button>
        )}
      </header>
      <ul className="divide-y divide-slate-100">
        {more.visible.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
            <div className="min-w-0 flex-1">
              <p className="break-words text-sm font-semibold text-slate-800">{item.label}</p>
              <p className="mt-0.5 text-xs text-slate-500">
                Supprimé le {fdatetime(item.deletedAt)}{item.deletedByName ? ` par ${item.deletedByName}` : ''}
              </p>
            </div>
            <Badge label={item.kindLabel} tone="slate" />
            {canWrite && (
              <>
                <button type="button" className="btn-primary !py-1.5 text-xs" disabled={busyId !== null} onClick={() => onRestore(item)}>
                  {busyId === item.id ? 'En cours…' : 'Restaurer'}
                </button>
                <button type="button" disabled={busyId !== null} onClick={() => onPurge(item)}
                  className="rounded-lg border border-red-200 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-40">
                  Supprimer définitivement
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
      <ShowMore more={more} />
    </section>
  );
}

/** Corbeille : tout ce qui a été supprimé, rangé par zone d'origine, avec restauration et suppression définitive. */
export function TrashPage() {
  const role = useAuthStore((s) => s.user?.role);
  const canWrite = role !== 'DG'; // le DG consulte la corbeille sans rien modifier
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

  const zones = useMemo<Zone[]>(() => {
    const byZone = new Map<string, Zone>();
    for (const item of items ?? []) {
      const zone = byZone.get(item.zone) ?? { zone: item.zone, label: item.zoneLabel, items: [] };
      zone.items.push(item);
      byZone.set(item.zone, zone);
    }
    return [...byZone.values()].sort((a, b) => a.label.localeCompare(b.label, 'fr'));
  }, [items]);

  const run = async (id: string, action: () => Promise<unknown>, success: string, failure: string) => {
    setBusyId(id);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(success);
      await load();
    } catch (err) {
      setError(errorMessage(err, failure));
    } finally {
      setBusyId(null);
    }
  };

  const restore = async (item: TrashItemDto) => {
    if (!(await confirmAction({ title: 'Restaurer', message: `Restaurer « ${item.label} » ?`, confirmLabel: 'Restaurer' }))) return;
    await run(item.id, () => trashApi.restore(item.id), `« ${item.label} » a été restauré.`, 'Restauration impossible.');
  };

  const purge = async (item: TrashItemDto) => {
    if (!(await confirmAction({
      title: 'Supprimer définitivement',
      message: `Supprimer définitivement « ${item.label} » ? Cette action est irréversible : vous ne pourrez plus le restaurer.`,
      confirmLabel: 'Supprimer définitivement',
    }))) return;
    await run(item.id, () => trashApi.purge(item.id), `« ${item.label} » a été supprimé définitivement.`, 'Suppression impossible.');
  };

  const empty = async (zone?: Zone) => {
    const count = zone ? zone.items.length : items?.length ?? 0;
    if (!(await confirmAction({
      title: zone ? 'Vider la zone' : 'Vider la corbeille',
      message: `Supprimer définitivement ${count} élément(s)${zone ? ` de « ${zone.label} »` : ''} ? Cette action est irréversible.`,
      confirmLabel: 'Tout supprimer',
    }))) return;
    await run('all', () => trashApi.empty(zone?.zone), `${count} élément(s) supprimé(s) définitivement.`, 'Suppression impossible.');
  };

  return (
    <AppShell eyebrow="Données supprimées" title="Corbeille">
      <main className="mx-auto max-w-4xl space-y-4 px-5 py-7 lg:px-8">
        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}
        {!items ? <Loading /> : items.length === 0 ? (
          <Empty title="La corbeille est vide" hint="Les éléments supprimés apparaîtront ici, rangés par zone d’origine." />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-sm text-slate-500">{items.length} élément(s) dans {zones.length} zone(s).</p>
              {canWrite && (
                <button type="button" disabled={busyId !== null} onClick={() => void empty()}
                  className="ml-auto rounded-lg border border-red-200 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-40">
                  Vider toute la corbeille
                </button>
              )}
            </div>
            {zones.map((zone) => (
              <ZoneSection key={zone.zone} zone={zone} canWrite={canWrite} busyId={busyId}
                onRestore={(item) => void restore(item)} onPurge={(item) => void purge(item)} onEmpty={(z) => void empty(z)} />
            ))}
          </>
        )}
      </main>
    </AppShell>
  );
}
