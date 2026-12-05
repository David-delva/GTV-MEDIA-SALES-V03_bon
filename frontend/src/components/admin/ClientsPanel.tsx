// =============================================================================
// GTV Media Sales — Tableau des clients
// Création / modification dans une fenêtre, export Excel / PDF, import Excel.
// Le tableau se rafraîchit seul : les données complétées par un client dans son
// espace y apparaissent sans recharger la page.
// =============================================================================

import React, { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { clientsApi, type AdminClientDto } from '../../services/api';
import { clientDetailApi } from '../../services/salesApi';
import { useAuthStore } from '../../store/authStore';
import { CLIENT_COLUMNS } from '../../utils/clientFields';
import { errorMessage, fdatetime } from '../../utils/salesFormat';
import { BillingFieldsForm, EMPTY_BILLING, toBillingForm, type BillingForm } from '../sales/BillingFieldsForm';
import { Alert, Field } from '../sales/SalesUi';
import { Modal } from '../ui/Modal';
import { ExportButtons, type ExportColumn } from '../ui/TableTools';

const PAGE = 20;
const REFRESH_MS = 5000;

const EXPORT_COLUMNS: Array<ExportColumn<AdminClientDto>> = [
  ['Nom du client', (c) => c.name],
  ...CLIENT_COLUMNS.map(([key, label]): ExportColumn<AdminClientDto> => [label, (c) => c[key]]),
  ['Statut', (c) => (c.isActive ? 'Actif' : 'Inactif')],
  ['Ajouté le', (c) => fdatetime(c.createdAt)],
];

export function ClientsPanel({
  onNotice,
  onError,
}: {
  onNotice: (message: string) => void;
  onError: (message: string | null) => void;
}) {
  const role = useAuthStore((s) => s.user?.role);
  const isAdmin = role === 'ADMIN';
  const canWrite = isAdmin || role === 'COMMERCIAL';
  const [clients, setClients] = useState<AdminClientDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [limit, setLimit] = useState(PAGE);
  const [busyId, setBusyId] = useState<string | null>(null);
  /** null : fenêtre fermée ; 'new' : création ; sinon le client modifié. */
  const [editing, setEditing] = useState<AdminClientDto | 'new' | null>(null);

  const load = useCallback(async (silent = false) => {
    try {
      const { data } = await clientsApi.listDetails();
      setClients(data);
    } catch (err) {
      if (!silent) onError(errorMessage(err, 'Impossible de charger les clients.'));
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => {
    void load();
    const refresh = () => { if (!document.hidden) void load(true); };
    const timer = window.setInterval(refresh, REFRESH_MS);
    document.addEventListener('visibilitychange', refresh);
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', refresh); };
  }, [load]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return clients;
    return clients.filter((c) => [c.name, ...CLIENT_COLUMNS.map(([key]) => c[key])].join(' ').toLowerCase().includes(q));
  }, [clients, search]);
  const shown = filtered.slice(0, limit);

  const toggle = async (client: AdminClientDto) => {
    onError(null);
    setBusyId(client.id);
    try {
      await clientsApi.setActive(client.id, !client.isActive);
      await load();
      onNotice(client.isActive ? `Client « ${client.name} » désactivé.` : `Client « ${client.name} » réactivé.`);
    } catch (err) {
      onError(errorMessage(err, 'Mise à jour impossible.'));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          {canWrite && <button type="button" className="btn-primary" onClick={() => { onError(null); setEditing('new'); }}>+ Nouveau client</button>}
          <input type="search" aria-label="Rechercher un client" value={search} placeholder="Rechercher…"
            onChange={(e) => { setSearch(e.target.value); setLimit(PAGE); }} className="form-control !min-h-[38px] !w-64 !py-1.5" />
        </div>
        <div className="flex flex-col items-end gap-2">
          <ExportButtons title="Clients" columns={EXPORT_COLUMNS} rows={filtered}
            importer={canWrite ? { onImport: clientsApi.importExcel, onDone: () => void load(),
              template: { title: 'Modèle clients', columns: ['Nom du client', ...CLIENT_COLUMNS.map(([, label]) => label)] } } : undefined} />
        </div>
      </div>

      <div className="surface-card overflow-hidden">
        {loading ? (
          <p className="p-6 text-sm text-slate-500">Chargement…</p>
        ) : filtered.length === 0 ? (
          <p className="p-6 text-sm text-slate-500">Aucun client à afficher.</p>
        ) : (
          <div className="max-h-[65vh] overflow-auto">
            <table className="w-full min-w-[1900px] text-sm">
              <thead className="sticky top-0 z-20 bg-slate-50 text-left text-[11px] font-bold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="sticky left-0 z-10 bg-slate-50 px-4 py-3">Nom du client</th>
                  {CLIENT_COLUMNS.map(([key, label]) => <th key={key} className="px-3 py-3">{label}</th>)}
                  <th className="px-3 py-3">Statut</th>
                  <th className="px-3 py-3">Ajouté le</th>
                  {canWrite && <th className="px-3 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {shown.map((client) => (
                  <tr key={client.id} className="hover:bg-slate-50/70">
                    <td className="sticky left-0 max-w-[220px] bg-white px-4 py-2.5">
                      <Link to={`/clients/${client.id}`} className="font-bold text-[#0055B8] hover:underline" title="Ouvrir la fiche entreprise">{client.name}</Link>
                    </td>
                    {CLIENT_COLUMNS.map(([key]) => (
                      <td key={key} className="max-w-[220px] truncate px-3 py-2.5 text-slate-700" title={client[key] ?? undefined}>
                        {client[key] || <span className="text-slate-300">—</span>}
                      </td>
                    ))}
                    <td className="px-3 py-2.5">
                      <span className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${client.isActive ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>
                        {client.isActive ? 'Actif' : 'Inactif'}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-xs text-slate-500">{fdatetime(client.createdAt)}</td>
                    {canWrite && (
                      <td className="whitespace-nowrap px-3 py-2.5 text-right text-xs font-bold">
                        <button type="button" onClick={() => { onError(null); setEditing(client); }} className="text-[#0055B8] hover:underline">Modifier</button>
                        {isAdmin && (
                          <button type="button" disabled={busyId === client.id} onClick={() => void toggle(client)} className="ml-3 text-slate-600 hover:underline disabled:opacity-40">
                            {busyId === client.id ? '…' : client.isActive ? 'Désactiver' : 'Réactiver'}
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-3 text-xs text-slate-500">
          <span>{shown.length} client(s) affiché(s) sur {filtered.length}</span>
          {filtered.length > shown.length && (
            <button type="button" className="font-bold text-[#0055B8] hover:underline" onClick={() => setLimit((n) => n + PAGE)}>Afficher plus</button>
          )}
        </div>
      </div>

      {editing && (
        <ClientDialog
          client={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(message) => { setEditing(null); onNotice(message); void load(); }}
        />
      )}
    </section>
  );
}

function ClientDialog({ client, onClose, onSaved }: {
  client: AdminClientDto | null;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const [name, setName] = useState(client?.name ?? '');
  const [form, setForm] = useState<BillingForm>(() => (client ? toBillingForm(client) : EMPTY_BILLING));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const displayName = name.trim() || form.legalName.trim() || form.fullName.trim();
    if (!displayName) {
      setError('Saisissez au moins le nom complet ou la raison sociale.');
      return;
    }
    setSaving(true);
    try {
      if (client) await clientDetailApi.update(client.id, { ...form, name: displayName });
      else await clientsApi.create({ ...form, name: displayName });
      onSaved(client ? `Client « ${displayName} » modifié.` : `Client « ${displayName} » créé.`);
    } catch (err) {
      setError(errorMessage(err, "Le client n'a pas pu être enregistré."));
      setSaving(false);
    }
  };

  return (
    <Modal title={client ? 'Modifier le client' : 'Nouveau client'} eyebrow="Clients" onClose={onClose} closeDisabled={saving}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Nom du client (affiché sur les listes)" hint="Laissé vide : la raison sociale, sinon le nom complet">
          <input value={name} maxLength={150} onChange={(e) => setName(e.target.value)} className="form-control" />
        </Field>
        <BillingFieldsForm value={form} onChange={setForm} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Annuler</button>
          <button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Enregistrement…' : client ? 'Enregistrer' : 'Créer le client'}</button>
        </div>
      </form>
    </Modal>
  );
}
