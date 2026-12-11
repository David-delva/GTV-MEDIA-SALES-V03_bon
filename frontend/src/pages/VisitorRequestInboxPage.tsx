import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { Modal } from '../components/ui/Modal';
import { Alert, Badge } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { confirmAction } from '../components/ui/ConfirmDialog';
import { useAuthStore } from '../store/authStore';
import { visitorApi } from '../services/api';
import type { VisitorInboxItem } from '../services/api';
import { fcfa, fdatetime } from '../utils/salesFormat';

const STATUSES = [
  ['ACCUSE_RECU', 'Accusé réception'],
  ['EN_QUALIFICATION', 'En cours d’étude'],
  ['EN_ATTENTE_CLIENT', 'Attente du client'],
  ['DEVIS_EN_PREPARATION', 'Devis en préparation'],
  ['DEVIS_ENVOYE', 'Devis transmis'],
  ['AJUSTEMENT_DEMANDE', 'Ajustement demandé'],
  ['ACCEPTE', 'Acceptée'],
  ['REFUSE', 'Refusée'],
  ['EXPIRE', 'Expirée'],
  ['CLOS', 'Clôturée'],
] as const;

export function VisitorRequestInboxPage() {
  return (
    <AppShell eyebrow="Espace commercial" title="Demandes">
      <VisitorRequestInboxContent />
    </AppShell>
  );
}

export function VisitorRequestInboxContent() {
  const [requests, setRequests] = useState<VisitorInboxItem[]>([]);
  const more = useShowMore(requests);
  const canWrite = useAuthStore((s) => s.user?.role) !== 'DG'; // le DG consulte sans modifier
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [converting, setConverting] = useState<VisitorInboxItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [convertError, setConvertError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const openConversion = (item: VisitorInboxItem) => {
    setConvertError(null);
    setConverting(item);
  };

  // Rien n'est créé avant la confirmation : « Annuler » laisse la demande intacte.
  const convert = async () => {
    if (!converting || busy) return;
    setBusy(true);
    setConvertError(null);
    try {
      const { data } = await visitorApi.toQuote(converting.reference, {});
      navigate(`/devis/${data.quoteId}`);
    } catch (err) {
      setConvertError(err instanceof Error ? err.message : 'Impossible de créer le devis.');
      setBusy(false);
    }
  };

  const removeRequest = async (item: VisitorInboxItem) => {
    if (!(await confirmAction({
      title: 'Supprimer la demande',
      message: `Supprimer la demande ${item.reference} de ${item.companyName} ? Elle ira dans la corbeille, d’où vous pourrez la restaurer ou la supprimer définitivement.`,
      confirmLabel: 'Supprimer',
    }))) return;
    setError(null);
    setNotice(null);
    try {
      await visitorApi.remove(item.reference);
      setRequests((current) => current.filter((r) => r.reference !== item.reference));
      setNotice(`La demande ${item.reference} a été déplacée dans la corbeille.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Suppression impossible.');
    }
  };

  const loadRequests = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    try {
      const { data } = await visitorApi.inbox();
      setRequests(data);
    } catch (err) {
      if (!silent) setError(err instanceof Error ? err.message : 'Impossible de charger les demandes.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void loadRequests(); }, [loadRequests]);
  useAutoRefresh(() => void loadRequests(true), 3000); // une nouvelle demande apparaît sans actualiser

  return (
    <main className="mx-auto max-w-6xl px-5 py-7 lg:px-8">
        <div className="mb-5 flex items-center justify-between gap-4">
          <p className="text-sm text-slate-500">Demandes de devis envoyées depuis le site public et l’espace client.</p>
          <button type="button" onClick={() => void loadRequests()} disabled={loading} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50">
            Actualiser
          </button>
        </div>

        <ExportButtons title="Demandes de devis" rows={requests} className="mb-4" columns={[
          ['Référence', (r) => r.reference], ['Entreprise', (r) => r.companyName], ['Nom complet', (r) => r.fullName],
          ['E-mail', (r) => r.email], ['Téléphone', (r) => r.phone], ['Objectif', (r) => r.objective ?? r.brief.objective],
          ['Statut', (r) => statusLabel(r.status)],
          ['Envoyée le', (r) => (r.submittedAt ? fdatetime(r.submittedAt) : '')],
          ['Formats demandés', (r) => r.plan.map((l) => `${l.formatLabel} x${l.quantity}${l.airTime ? ` (vers ${l.airTime})` : ''}`).join(', ')],
          ['Montant brut', (r) => r.plan.reduce((sum, l) => sum + l.grossTotal, 0)],
        ]} />

        {error && <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
        {notice && <div className="mb-4"><Alert kind="success">{notice}</Alert></div>}

        {loading ? (
          <div className="surface-card px-5 py-12 text-center text-sm text-slate-500">Chargement des demandes…</div>
        ) : requests.length === 0 ? (
          <div className="surface-card px-5 py-14 text-center">
            <p className="font-semibold text-slate-700">Aucune demande visiteur</p>
            <p className="mt-1 text-sm text-slate-400">Les demandes de devis publiques apparaîtront ici.</p>
          </div>
        ) : (
          <div className="space-y-4">
            {more.visible.map((item) => {
              const totalCents = item.plan.reduce((sum, line) => sum + Math.round(line.grossTotal * 100), 0);
              const total = totalCents / 100;
              const currency = item.plan[0]?.currency ?? 'FCFA';
              return (
                <article key={item.reference} className="surface-card p-5">
                  <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
                    <div className="min-w-0">
                      <p className="font-mono text-xs font-semibold text-brand-600">{item.reference}</p>
                      <h2 className="mt-1 text-base font-semibold text-slate-800">{item.companyName}</h2>
                      <p className="mt-1 break-words text-sm text-slate-500">{item.fullName} · <a className="break-all text-brand-600 hover:underline" href={`mailto:${encodeURIComponent(item.email)}`}>{item.email}</a></p>
                      <p className="mt-2 text-xs text-slate-400">
                        {item.objective ?? item.brief.objective}
                        {item.brief.targetSegment ? ` · ${item.brief.targetSegment}` : ''}
                        {item.submittedAt ? ` · ${fdatetime(item.submittedAt)}` : ''}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-3">
                      {item.plan.length > 0 && (
                        <span className="text-sm font-semibold text-slate-700">{money(total, currency)}</span>
                      )}
                      <Badge label={statusLabel(item.status)} tone="blue" />
                      {item.projectId ? (
                        <Link to={`/projects/${item.projectId}`} className="rounded-lg bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800 hover:underline">
                          Dossier {item.projectReference}
                        </Link>
                      ) : canWrite && !['REFUSE', 'CLOS', 'EXPIRE'].includes(item.status) && (
                        <button type="button" onClick={() => openConversion(item)}
                          className="rounded-lg bg-brand-600 px-3 py-2 text-xs font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
                          Transformer en devis
                        </button>
                      )}
                      {canWrite && (
                        <button type="button" onClick={() => void removeRequest(item)} aria-label={`Supprimer la demande ${item.reference}`}
                          className="rounded-lg border border-red-200 px-3 py-2 text-xs font-semibold text-red-700 hover:bg-red-50">
                          Supprimer
                        </button>
                      )}
                    </div>
                  </div>

                  {item.plan.length > 0 && (
                    <div className="mt-4 border-t border-slate-100 pt-3">
                      <p className="text-2xs font-semibold uppercase tracking-wide text-slate-400">Formats demandés</p>
                      <ul className="mt-2 flex flex-wrap gap-2">
                        {item.plan.map((line, index) => (
                          <li key={`${line.formatId}-${index}`} className="rounded-md bg-slate-50 px-2.5 py-1.5 text-xs text-slate-600">
                            {line.formatLabel} · {line.quantity} passage(s){line.airTime ? ` · vers ${line.airTime}` : ''}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </article>
              );
            })}
            <ShowMore more={more} />
          </div>
        )}

        {converting && (
          <Modal title="Transformer en devis" eyebrow={converting.reference} description={`${converting.companyName} · ${converting.fullName}`}
            onClose={() => setConverting(null)} closeDisabled={busy}>
            <div className="space-y-4">
              <dl className="grid gap-x-4 gap-y-1 text-sm text-slate-600 sm:grid-cols-2">
                <div><dt className="inline font-semibold">E-mail : </dt><dd className="inline break-all">{converting.email}</dd></div>
                {converting.phone && <div><dt className="inline font-semibold">Téléphone : </dt><dd className="inline">{converting.phone}</dd></div>}
                <div><dt className="inline font-semibold">Objectif : </dt><dd className="inline">{converting.objective ?? converting.brief.objective}</dd></div>
                {converting.brief.targetSegment && <div><dt className="inline font-semibold">Audience : </dt><dd className="inline">{converting.brief.targetSegment}</dd></div>}
                {converting.brief.budgetHT != null && <div><dt className="inline font-semibold">Budget : </dt><dd className="inline">{money(Number(converting.brief.budgetHT), 'FCFA')}</dd></div>}
                {(converting.brief.periodStart || converting.brief.periodEnd) && <div><dt className="inline font-semibold">Période : </dt><dd className="inline">{converting.brief.periodStart ?? '…'} → {converting.brief.periodEnd ?? '…'}</dd></div>}
              </dl>
              {converting.plan.length === 0 ? (
                <Alert kind="warning">Cette demande ne contient aucun format : elle ne peut pas être transformée directement en devis.</Alert>
              ) : (
                <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 px-3 text-sm">
                  {converting.plan.map((line, index) => (
                    <li key={`${line.formatId}-${index}`} className="flex justify-between gap-3 py-2">
                      <span>
                        <span className="font-semibold text-slate-800">{line.formatLabel}</span>
                        <span className="block text-xs text-slate-500">{line.channel} · {line.daypart} · {line.quantity} passage(s)</span>
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums">{money(line.grossTotal, line.currency)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="text-xs text-slate-500">La transformation crée un devis brouillon, aux tarifs de la grille en vigueur, que vous pourrez modifier avant de l’envoyer.</p>
              {convertError && <Alert>{convertError}</Alert>}
              <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
                <button type="button" className="btn-secondary" disabled={busy} onClick={() => setConverting(null)}>Annuler</button>
                <button type="button" className="btn-primary" disabled={busy || converting.plan.length === 0} onClick={() => void convert()}>
                  {busy ? 'Transformation…' : 'Transformer en devis'}
                </button>
              </div>
            </div>
          </Modal>
        )}
    </main>
  );
}

function statusLabel(status: string) {
  return STATUSES.find(([value]) => value === status)?.[1] ?? 'Nouvelle demande';
}

function money(value: number, currency: string) {
  return fcfa(value, currency);
}
