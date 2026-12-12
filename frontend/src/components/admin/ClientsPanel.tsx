// =============================================================================
// GTV Media Sales — Tableau des clients
// Création / modification dans une fenêtre, export Excel / PDF, import Excel.
// Le tableau se rafraîchit seul : les données complétées par un client dans son
// espace y apparaissent sans recharger la page.
// =============================================================================

import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { clientsApi, type AdminClientDto } from '../../services/api';
import { clientDetailApi } from '../../services/salesApi';
import { useAuthStore } from '../../store/authStore';
import { CLIENT_COLUMNS } from '../../utils/clientFields';
import { errorMessage, fdatetime } from '../../utils/salesFormat';
import { BillingFieldsForm, EMPTY_BILLING, toBillingForm, type BillingForm } from '../sales/BillingFieldsForm';
import { Alert, Badge, Empty, Field, Loading } from '../sales/SalesUi';
import { Modal } from '../ui/Modal';
import { ExportButtons, type ExportColumn } from '../ui/TableTools';
import { ShowMore, useShowMore } from '../ui/ShowMore';
import { Avatar, FilterTabs, Kpi, KpiGrid, SearchField, TABLE_HEAD } from '../ui/ListKit';
import { AssignClientsDialog, ManagerChip, useAccountManagers } from '../clients/AccountManager';

const REFRESH_MS = 5000;

const EXPORT_COLUMNS: Array<ExportColumn<AdminClientDto>> = [
  ['Nom du client', (c) => c.name],
  ...CLIENT_COLUMNS.map(([key, label]): ExportColumn<AdminClientDto> => [label, (c) => c[key]]),
  ['Commercial responsable', (c) => c.accountManager?.name ?? ''],
  ['Statut', (c) => (c.isActive ? 'Actif' : 'Inactif')],
  ['Ajouté le', (c) => fdatetime(c.createdAt)],
];

const DAY_MS = 86_400_000;

type StatusFilter = 'all' | 'active' | 'inactive' | 'incomplete';
const STATUS_FILTERS: Record<StatusFilter, string> = { all: 'Tous', active: 'Actifs', inactive: 'Inactifs', incomplete: 'À compléter' };

/** Périmètre du portefeuille : mes clients, sans responsable, tous, ou ceux d'un commercial (id). */
type Scope = 'mine' | 'none' | 'all' | string;

type SortKey = 'name' | 'recent' | 'projects';
const SORTS: Record<SortKey, { label: string; compare: (a: AdminClientDto, b: AdminClientDto) => number }> = {
  name: { label: 'Nom (A → Z)', compare: (a, b) => a.name.localeCompare(b.name, 'fr') },
  recent: { label: 'Plus récents', compare: (a, b) => b.createdAt.localeCompare(a.createdAt) },
  projects: { label: 'Plus de dossiers', compare: (a, b) => b.projectCount - a.projectCount || a.name.localeCompare(b.name, 'fr') },
};

/** Champs utiles à la facturation et au contact encore vides. */
const REQUIRED: Array<[keyof AdminClientDto, string]> = [['email', 'e-mail'], ['phone', 'téléphone'], ['city', 'ville'], ['taxId', 'NIF']];
const missingFields = (c: AdminClientDto) => REQUIRED.filter(([key]) => !c[key]).map(([, label]) => label);


export function ClientsPanel({
  onNotice,
  onError,
}: {
  onNotice: (message: string) => void;
  onError: (message: string | null) => void;
}) {
  const role = useAuthStore((s) => s.user?.role);
  const me = useAuthStore((s) => s.user?.id);
  const isAdmin = role === 'ADMIN';
  const canWrite = isAdmin || role === 'COMMERCIAL';
  const [clients, setClients] = useState<AdminClientDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);
  /** null : fenêtre fermée ; 'new' : création ; sinon le client modifié. */
  const [editing, setEditing] = useState<AdminClientDto | 'new' | null>(null);
  const [status, setStatus] = useState<StatusFilter>('all');
  const [type, setType] = useState('');
  const [sort, setSort] = useState<SortKey>('name');
  const [view, setView] = useState<'list' | 'full'>('list');
  // Un commercial arrive sur son portefeuille ; l'administrateur sur toute la base.
  const [scope, setScope] = useState<Scope>(role === 'COMMERCIAL' ? 'mine' : 'all');
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [assigning, setAssigning] = useState<AdminClientDto[] | null>(null);
  const { managers, reload: reloadManagers } = useAccountManagers(canWrite);

  const load = useCallback(async (silent = false) => {
    try {
      const { data } = await (isAdmin ? clientsApi.listAdmin() : clientsApi.listDetails());
      setClients(data);
    } catch (err) {
      if (!silent) onError(errorMessage(err, 'Impossible de charger les clients.'));
    } finally {
      setLoading(false);
    }
  }, [isAdmin, onError]);

  useEffect(() => {
    void load();
    const refresh = () => { if (!document.hidden) void load(true); };
    const timer = window.setInterval(refresh, REFRESH_MS);
    document.addEventListener('visibilitychange', refresh);
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', refresh); };
  }, [load]);

  const inScope = useCallback((c: AdminClientDto) =>
    scope === 'all' || (scope === 'mine' ? c.accountManager?.id === me : scope === 'none' ? !c.accountManager : c.accountManager?.id === scope),
  [scope, me]);
  const scopeCounts = useMemo(() => ({
    mine: clients.filter((c) => c.accountManager?.id === me).length,
    none: clients.filter((c) => !c.accountManager).length,
    all: clients.length,
  }), [clients, me]);
  const scoped = useMemo(() => clients.filter(inScope), [clients, inScope]);

  const counts = useMemo(() => ({
    all: scoped.length,
    active: scoped.filter((c) => c.isActive).length,
    inactive: scoped.filter((c) => !c.isActive).length,
    incomplete: scoped.filter((c) => missingFields(c).length > 0).length,
    recent: scoped.filter((c) => Date.now() - new Date(c.createdAt).getTime() < 30 * DAY_MS).length,
  }), [scoped]);
  const types = useMemo(() => [...new Set(clients.map((c) => c.clientType).filter(Boolean) as string[])].sort((a, b) => a.localeCompare(b, 'fr')), [clients]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const rows = scoped.filter((c) =>
      (status === 'all' || (status === 'active' && c.isActive) || (status === 'inactive' && !c.isActive) || (status === 'incomplete' && missingFields(c).length > 0))
      && (!type || c.clientType === type)
      && (!q || [c.name, ...CLIENT_COLUMNS.map(([key]) => c[key])].join(' ').toLowerCase().includes(q)));
    return [...rows].sort(SORTS[sort].compare);
  }, [scoped, search, status, type, sort]);
  const more = useShowMore(filtered, 15);
  const shown = more.visible;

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

  const claim = async (client: AdminClientDto) => {
    onError(null);
    setBusyId(client.id);
    try {
      await clientsApi.claim(client.id);
      await Promise.all([load(), reloadManagers()]);
      onNotice(`Vous suivez désormais « ${client.name} ».`);
    } catch (err) {
      onError(errorMessage(err, 'Prise en charge impossible.'));
    } finally {
      setBusyId(null);
    }
  };

  const toggleSelected = (id: string) => setSelected((current) => {
    const next = new Set(current);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const allShownSelected = more.visible.length > 0 && more.visible.every((c) => selected.has(c.id));

  const manager = (client: AdminClientDto) => (
    <div className="flex items-center gap-2">
      <ManagerChip manager={client.accountManager} me={me} />
      {isAdmin ? (
        <button type="button" className="btn-ghost !px-2 !py-0.5 text-2xs opacity-0 transition-opacity focus:opacity-100 group-hover:opacity-100"
          onClick={() => setAssigning([client])}>{client.accountManager ? 'Changer' : 'Attribuer'}</button>
      ) : canWrite && !client.accountManager && (
        <button type="button" className="btn-ghost !px-2 !py-0.5 text-2xs" disabled={busyId === client.id} onClick={() => void claim(client)}>
          {busyId === client.id ? '…' : 'Prendre en charge'}
        </button>
      )}
    </div>
  );

  const actions = (client: AdminClientDto) => canWrite && (
    <div className="flex items-center justify-end gap-1">
      <button type="button" onClick={() => { onError(null); setEditing(client); }} className="btn-ghost !px-2.5 !py-1 text-xs">Modifier</button>
      {isAdmin && (
        <button type="button" disabled={busyId === client.id} onClick={() => void toggle(client)} className="btn-ghost !px-2.5 !py-1 text-xs">
          {busyId === client.id ? '…' : client.isActive ? 'Désactiver' : 'Réactiver'}
        </button>
      )}
    </div>
  );

  return (
    <section className="space-y-5">
      <KpiGrid>
        <Kpi label={scope === 'mine' ? 'Mon portefeuille' : 'Clients'} value={counts.all}
          hint={`${counts.active} actif${counts.active > 1 ? 's' : ''} · ${counts.recent} nouveau${counts.recent > 1 ? 'x' : ''} en 30 j`} />
        <Kpi label="Sans responsable" value={scopeCounts.none} hint={isAdmin ? 'À attribuer' : 'Clients à prendre en charge'}
          tone={scopeCounts.none > 0 ? 'warning' : 'default'} onClick={() => setScope('none')} active={scope === 'none'} />
        <Kpi label="Fiches à compléter" value={counts.incomplete} hint="E-mail, téléphone, ville ou NIF manquant" tone={counts.incomplete > 0 ? 'warning' : 'default'}
          onClick={counts.incomplete > 0 ? () => setStatus('incomplete') : undefined} active={status === 'incomplete'} />
        <Kpi label="Inactifs" value={counts.inactive} hint="Masqués des nouveaux devis" />
      </KpiGrid>

      <div className="surface-card">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-4 py-3">
          <SearchField label="Rechercher un client" value={search} onChange={setSearch} placeholder="Rechercher un client…"
            title="Nom, raison sociale, e-mail, téléphone, ville, NIF…" />
          {types.length > 0 && (
            <select aria-label="Type de client" value={type} onChange={(e) => setType(e.target.value)} className="form-control !min-h-[38px] !w-44 !py-1.5">
              <option value="">Tous les types</option>
              {types.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          )}
          <select aria-label="Trier" value={sort} onChange={(e) => setSort(e.target.value as SortKey)} className="form-control !min-h-[38px] !w-44 !py-1.5">
            {(Object.keys(SORTS) as SortKey[]).map((key) => <option key={key} value={key}>{SORTS[key].label}</option>)}
          </select>
          <span className="hidden flex-1 lg:block" />
          <ExportButtons title="Clients" columns={EXPORT_COLUMNS} rows={filtered}
            importer={canWrite ? { onImport: clientsApi.importExcel, onDone: () => void load(),
              template: { title: 'Modèle clients', columns: ['Nom du client', ...CLIENT_COLUMNS.map(([, label]) => label)] } } : undefined} />
          {canWrite && <button type="button" className="btn-primary" onClick={() => { onError(null); setEditing('new'); }}>+ Nouveau client</button>}
        </div>

        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-4 py-2.5">
          <FilterTabs<Scope> label="Portefeuille" value={['mine', 'none', 'all'].includes(scope) ? scope : 'all'} onChange={(value) => { setScope(value); setSelected(new Set()); }}
            options={[
              ...(role === 'COMMERCIAL' || scopeCounts.mine > 0 ? [{ id: 'mine', label: 'Mes clients', count: scopeCounts.mine }] : []),
              { id: 'none', label: 'Sans responsable', count: scopeCounts.none },
              { id: 'all', label: 'Tous', count: scopeCounts.all },
            ]} />
          {managers.length > 0 && (
            <select aria-label="Commercial responsable" value={['mine', 'none', 'all'].includes(scope) ? '' : scope}
              onChange={(e) => { setScope(e.target.value || 'all'); setSelected(new Set()); }} className="form-control !min-h-[34px] !w-52 !py-1 text-sm">
              <option value="">Par commercial…</option>
              {managers.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.clientCount})</option>)}
            </select>
          )}
          {isAdmin && selected.size > 0 && (
            <div className="ml-auto flex items-center gap-2 rounded-md bg-brand-50 px-3 py-1 text-sm text-brand-800">
              <span className="font-semibold">{selected.size} sélectionné{selected.size > 1 ? 's' : ''}</span>
              <button type="button" className="btn-primary !py-1 text-xs" onClick={() => setAssigning(clients.filter((c) => selected.has(c.id)))}>Attribuer à…</button>
              <button type="button" className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setSelected(new Set())}>Annuler</button>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          <FilterTabs label="Filtrer par statut" value={status} onChange={setStatus}
            options={(Object.keys(STATUS_FILTERS) as StatusFilter[]).map((id) => ({ id, label: STATUS_FILTERS[id], count: counts[id] }))} />
          <div className="segmented" role="group" aria-label="Affichage">
            <button type="button" aria-pressed={view === 'list'} onClick={() => setView('list')}>Liste</button>
            <button type="button" aria-pressed={view === 'full'} onClick={() => setView('full')}>Fiches complètes</button>
          </div>
        </div>

        {loading ? (
          <div className="p-4"><Loading label="Chargement des clients…" /></div>
        ) : filtered.length === 0 ? (
          <div className="p-4">
            <Empty title={clients.length === 0 ? 'Aucun client pour le moment' : 'Aucun client ne correspond'}
              hint={clients.length === 0 ? 'Créez une fiche ou importez votre fichier Excel.' : 'Modifiez la recherche ou les filtres.'} />
          </div>
        ) : view === 'list' ? (
          <div className="overflow-x-auto border-t border-slate-100">
            <table className="w-full min-w-[980px] text-sm">
              <thead className={TABLE_HEAD}>
                <tr>
                  {isAdmin && (
                    <th className="w-10 pl-4 pr-0 py-2.5">
                      <input type="checkbox" aria-label="Tout sélectionner" checked={allShownSelected}
                        onChange={() => setSelected(allShownSelected ? new Set() : new Set(more.visible.map((c) => c.id)))} />
                    </th>
                  )}
                  <th className="px-4 py-2.5">Client</th>
                  <th className="px-3 py-2.5">Contact</th>
                  <th className="px-3 py-2.5">Responsable</th>
                  <th className="px-3 py-2.5">Localisation</th>
                  <th className="px-3 py-2.5 text-right">Dossiers</th>
                  <th className="px-3 py-2.5">Statut</th>
                  {canWrite && <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {shown.map((client) => {
                  const missing = missingFields(client);
                  const subtitle = [client.legalName && client.legalName !== client.name ? client.legalName : null, client.clientType, client.sector].filter(Boolean).join(' · ');
                  return (
                    <tr key={client.id} className={`group ${client.isActive ? '' : 'opacity-60'} ${selected.has(client.id) ? 'bg-brand-50/40' : ''}`}>
                      {isAdmin && (
                        <td className="w-10 pl-4 pr-0 py-3">
                          <input type="checkbox" aria-label={`Sélectionner ${client.name}`} checked={selected.has(client.id)} onChange={() => toggleSelected(client.id)} />
                        </td>
                      )}
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-3">
                          <Avatar name={client.name} />
                          <div className="min-w-0">
                            <Link to={`/clients/${client.id}`} className="block truncate font-semibold text-slate-900 hover:text-brand-600" title="Ouvrir la fiche entreprise">
                              {client.name}
                            </Link>
                            <span className="block truncate text-xs text-slate-500">{subtitle || 'Type non renseigné'}</span>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-3">
                        {client.email ? <a href={`mailto:${client.email}`} className="block max-w-[240px] truncate text-slate-700 hover:text-brand-600">{client.email}</a> : <span className="text-xs text-slate-400">Pas d’e-mail</span>}
                        {client.phone && <a href={`tel:${client.phone.replace(/\s/g, '')}`} className="block text-xs tabular-nums text-slate-500 hover:text-brand-600">{client.phone}</a>}
                      </td>
                      <td className="px-3 py-3">{manager(client)}</td>
                      <td className="px-3 py-3 text-slate-700">
                        {[client.city, client.country].filter(Boolean).join(', ') || <span className="text-xs text-slate-400">—</span>}
                      </td>
                      <td className="px-3 py-3 text-right font-mono tabular-nums text-slate-700">{client.projectCount}</td>
                      <td className="px-3 py-3">
                        <div className="flex flex-col items-start gap-1">
                          <Badge label={client.isActive ? 'Actif' : 'Inactif'} tone={client.isActive ? 'green' : 'slate'} />
                          {missing.length > 0 && <span className="text-2xs font-medium text-warning-700" title={`Manque : ${missing.join(', ')}`}>À compléter</span>}
                        </div>
                      </td>
                      {canWrite && <td className="px-4 py-3">{actions(client)}</td>}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="max-h-[65vh] overflow-auto border-t border-slate-100">
            <table className="w-full min-w-[1900px] text-sm">
              <thead className="sticky top-0 z-20 bg-slate-50 text-left text-2xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="sticky left-0 z-10 bg-slate-50 px-4 py-3">Nom du client</th>
                  {CLIENT_COLUMNS.map(([key, label]) => <th key={key} className="px-3 py-3">{label}</th>)}
                  <th className="px-3 py-3">Responsable</th>
                  <th className="px-3 py-3">Statut</th>
                  <th className="px-3 py-3">Ajouté le</th>
                  {canWrite && <th className="px-3 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {shown.map((client) => (
                  <tr key={client.id}>
                    <td className="sticky left-0 max-w-[220px] bg-white px-4 py-2.5">
                      <Link to={`/clients/${client.id}`} className="font-semibold text-brand-600 hover:underline" title="Ouvrir la fiche entreprise">{client.name}</Link>
                    </td>
                    {CLIENT_COLUMNS.map(([key]) => (
                      <td key={key} className="max-w-[220px] truncate px-3 py-2.5 text-slate-700" title={client[key] ?? undefined}>
                        {client[key] || <span className="text-slate-300">—</span>}
                      </td>
                    ))}
                    <td className="whitespace-nowrap px-3 py-2.5 text-slate-700">{client.accountManager?.name ?? <span className="text-slate-300">—</span>}</td>
                    <td className="px-3 py-2.5"><Badge label={client.isActive ? 'Actif' : 'Inactif'} tone={client.isActive ? 'green' : 'slate'} /></td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-xs text-slate-500">{fdatetime(client.createdAt)}</td>
                    {canWrite && <td className="whitespace-nowrap px-3 py-2.5">{actions(client)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {!loading && filtered.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-2.5 text-xs text-slate-500">
            <span>{shown.length} sur {filtered.length} client{filtered.length > 1 ? 's' : ''}{filtered.length !== clients.length ? ` (${clients.length} dans la base)` : ''}</span>
            <ShowMore more={more} className="!py-0" />
          </div>
        )}
      </div>

      {assigning && (
        <AssignClientsDialog clients={assigning} managers={managers} onClose={() => setAssigning(null)}
          onDone={(message) => { setAssigning(null); setSelected(new Set()); onNotice(message); void load(); void reloadManagers(); }} />
      )}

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
