// =============================================================================
// GTV Media Sales — Administration : clients (annonceurs)
// GET/POST /admin/clients, PATCH /admin/clients/:id, PATCH …/:id/active.
// =============================================================================

import React, { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { clientsApi, type AdminClientDto } from '../../services/api';

export function ClientsPanel({
  onNotice,
  onError,
}: {
  onNotice: (message: string) => void;
  onError: (message: string | null) => void;
}) {
  const [clients, setClients] = useState<AdminClientDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState('');
  const [sector, setSector] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [search, setSearch] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await clientsApi.listAdmin();
      setClients(data);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Impossible de charger les clients.');
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { void load(); }, [load]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return q ? clients.filter((c) => `${c.name} ${c.sector ?? ''}`.toLowerCase().includes(q)) : clients;
  }, [clients, search]);

  const reset = () => { setEditingId(null); setName(''); setSector(''); };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onError(null);
    setSaving(true);
    try {
      const payload = { name: name.trim(), sector: sector.trim() || null };
      if (editingId) {
        await clientsApi.update(editingId, payload);
        onNotice(`Client « ${payload.name} » modifié.`);
      } else {
        await clientsApi.create(payload);
        onNotice(`Client « ${payload.name} » créé.`);
      }
      reset();
      await load();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Le client n'a pas pu être enregistré.");
    } finally {
      setSaving(false);
    }
  };

  const toggle = async (client: AdminClientDto) => {
    onError(null);
    setBusyId(client.id);
    try {
      await clientsApi.setActive(client.id, !client.isActive);
      setClients((current) => current.map((c) => (c.id === client.id ? { ...c, isActive: !client.isActive } : c)));
      onNotice(client.isActive ? `Client « ${client.name} » désactivé.` : `Client « ${client.name} » réactivé.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Mise à jour impossible.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="grid items-start gap-5 xl:grid-cols-[0.8fr_1.2fr]">
      <form onSubmit={(event) => void submit(event)} className="surface-card space-y-4 p-5 sm:p-6">
        <div>
          <p className="text-xs font-bold uppercase tracking-wide text-[#0055B8]">{editingId ? 'Modification' : 'Nouveau client'}</p>
          <h2 className="mt-1 text-lg font-bold text-slate-900">{editingId ? 'Modifier le client' : 'Créer un client'}</h2>
        </div>
        <label className="block text-xs font-bold text-slate-600">Nom
          <input required maxLength={150} value={name} onChange={(e) => setName(e.target.value)} className="form-control mt-1.5" />
        </label>
        <label className="block text-xs font-bold text-slate-600">Secteur (facultatif)
          <input maxLength={50} value={sector} onChange={(e) => setSector(e.target.value)} className="form-control mt-1.5" placeholder="Ex. BANQUE, TELECOM" />
        </label>
        <div className="flex gap-2">
          <button type="submit" disabled={saving} className="h-11 flex-1 rounded-lg bg-[#0055B8] px-4 text-sm font-bold text-white hover:bg-[#00338D] disabled:opacity-50">
            {saving ? 'Enregistrement…' : editingId ? 'Enregistrer' : 'Créer le client'}
          </button>
          {editingId && (
            <button type="button" onClick={reset} className="h-11 rounded-lg border border-slate-200 px-4 text-sm font-bold text-slate-600 hover:bg-slate-50">
              Annuler
            </button>
          )}
        </div>
      </form>

      <section className="surface-card min-w-0 p-5 sm:p-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-xs font-bold uppercase tracking-wide text-slate-400">Annonceurs</p>
            <h2 className="mt-1 text-lg font-bold text-slate-900">{clients.length} client(s)</h2>
          </div>
          <input type="search" aria-label="Rechercher un client" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Rechercher…" className="form-control !min-h-[38px] !w-48 !py-1.5" />
        </div>
        {loading ? (
          <p className="mt-5 text-sm text-slate-500">Chargement…</p>
        ) : visible.length === 0 ? (
          <p className="mt-5 text-sm text-slate-500">Aucun client à afficher.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-100">
            {visible.map((client) => (
              <li key={client.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0">
                  <p className={`break-words text-sm font-bold ${client.isActive ? 'text-slate-800' : 'text-slate-400'}`}>{client.name}</p>
                  <p className="text-xs text-slate-500">{client.sector ?? 'Secteur non renseigné'} · {client.projectCount} projet(s)</p>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${client.isActive ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>
                    {client.isActive ? 'Actif' : 'Inactif'}
                  </span>
                  <button type="button" onClick={() => { setEditingId(client.id); setName(client.name); setSector(client.sector ?? ''); }} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-bold text-[#0055B8] hover:bg-[#eef3fb]">
                    Modifier
                  </button>
                  <button type="button" disabled={busyId === client.id} onClick={() => void toggle(client)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-bold text-slate-600 hover:bg-slate-50 disabled:opacity-40">
                    {busyId === client.id ? '…' : client.isActive ? 'Désactiver' : 'Réactiver'}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 rounded-lg bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-500">
          Un client désactivé n’est plus proposé à la création de projets ; ses projets existants sont conservés.
        </p>
      </section>
    </section>
  );
}
