import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { AppShell } from '../components/ui/AppShell';
import { useAuthStore } from '../store/authStore';
import { ExportButtons } from '../components/ui/TableTools';
import { FormatsPanel } from '../components/admin/FormatsPanel';
import { BillingSettingsPanel } from '../components/admin/BillingSettingsPanel';
import { UserEditDialog } from '../components/admin/UserEditDialog';
import { CapacitiesPanel } from '../components/admin/CapacitiesPanel';
import { AdBreaksPanel } from '../components/admin/AdBreaksPanel';
import { ReassignPortfolioDialog, useAccountManagers } from '../components/clients/AccountManager';
import {
  adminUsersApi,
  ApiError,
  formatsApi,
  rateCardsApi,
  type AdminRateCardDto,
  type AdminUserDto,
  type FormatDto,
} from '../services/api';
import { confirmAction } from '../components/ui/ConfirmDialog';
import { Fcfa } from '../components/ui/FormInputs';
import { fcfa, fdatetime } from '../utils/salesFormat';

type AdminTab = 'rates' | 'formats' | 'capacities' | 'screens' | 'billing' | 'users';

const TABS: Array<{ id: AdminTab; label: string }> = [
  { id: 'rates', label: 'Grilles tarifaires' },
  { id: 'formats', label: 'Formats' },
  { id: 'capacities', label: 'Capacités' },
  { id: 'screens', label: 'Écrans' },
  { id: 'billing', label: 'Facturation' },
  { id: 'users', label: 'Comptes' },
];

export function AdminPage() {
  const [tab, setTab] = useState<AdminTab>('rates');
  const [users, setUsers] = useState<AdminUserDto[]>([]);
  const [rateCards, setRateCards] = useState<AdminRateCardDto[]>([]);
  const [formats, setFormats] = useState<FormatDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const [userResponse, cardResponse, formatResponse] = await Promise.all([
        adminUsersApi.list(),
        rateCardsApi.listAdmin(),
        formatsApi.list(),
      ]);
      setUsers(userResponse.data);
      setRateCards(cardResponse.data);
      setFormats(formatResponse.data);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'Impossible de charger les données administratives.');
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => { void loadData(); }, [loadData]);

  return (
    <AppShell eyebrow="Espace sécurisé · Administrateur" title="Administration">
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-5 lg:px-8">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-slate-500">Réglez les tarifs, les formats, la facturation et les comptes.</p>
          <button type="button" onClick={() => void loadData()} disabled={loading} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50">
            Actualiser
          </button>
        </div>

        <div role="tablist" aria-label="Sections d’administration" className="mb-6 flex gap-1 overflow-x-auto rounded-xl border border-slate-200 bg-white p-1">
          {TABS.map((item) => (
            <button
              key={item.id}
              id={`admin-tab-${item.id}`}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              aria-controls={`admin-panel-${item.id}`}
              onClick={() => { setTab(item.id); setNotice(null); }}
              className={`shrink-0 rounded-lg px-3 py-2.5 text-xs font-semibold transition sm:px-4 sm:text-sm ${
                tab === item.id ? 'bg-brand-600 text-white shadow-sm' : 'text-slate-500 hover:bg-slate-50 hover:text-slate-800'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {error && <div role="alert" className="mb-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
        {notice && <div role="status" className="mb-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</div>}
        {loading ? (
          <div className="surface-card px-5 py-16 text-center text-sm text-slate-500">Chargement de l’espace d’administration…</div>
        ) : (
          <div id={`admin-panel-${tab}`} role="tabpanel" aria-labelledby={`admin-tab-${tab}`}>
            {tab === 'rates' && (
              <RateCardsPanel
                cards={rateCards}
                formats={formats}
                onChanged={async (message) => { setNotice(message); await loadData(true); }}
                onError={setError}
              />
            )}
            {tab === 'formats' && (
              <FormatsPanel
                onNotice={setNotice}
                onError={setError}
                onChanged={() => { void formatsApi.list().then(({ data }) => setFormats(data)).catch(() => undefined); }}
              />
            )}
            {tab === 'capacities' && <CapacitiesPanel onNotice={setNotice} onError={setError} />}
            {tab === 'screens' && <AdBreaksPanel onNotice={setNotice} onError={setError} />}
            {tab === 'billing' && <BillingSettingsPanel onNotice={setNotice} onError={setError} />}
            {tab === 'users' && (
              <UsersPanel
                users={users}
                onChanged={(nextUsers, message) => { setUsers(nextUsers); setNotice(message); }}
                onError={setError}
              />
            )}
          </div>
        )}
      </main>
    </AppShell>
  );
}

function RateCardsPanel({
  cards,
  formats,
  onChanged,
  onError,
}: {
  cards: AdminRateCardDto[];
  formats: FormatDto[];
  onChanged: (message: string) => Promise<void>;
  onError: (message: string | null) => void;
}) {
  const today = localDate();
  const [name, setName] = useState('');
  const [validFrom, setValidFrom] = useState(today);
  const [validTo, setValidTo] = useState('');
  const [creating, setCreating] = useState(false);
  const [editingCardId, setEditingCardId] = useState<string | null>(null);
  const [deletingCardId, setDeletingCardId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [lineFormatId, setLineFormatId] = useState('');
  const [daypart, setDaypart] = useState('DAY');
  const [channel, setChannel] = useState('GABON 1ère');
  const [grossPrice, setGrossPrice] = useState('');
  const [discountMaxPct, setDiscountMaxPct] = useState('0');
  const [isNegotiable, setIsNegotiable] = useState(true);
  const [savingLine, setSavingLine] = useState(false);
  const [activatingId, setActivatingId] = useState<string | null>(null);
  const [duplicatingId, setDuplicatingId] = useState<string | null>(null);
  const [editingLineId, setEditingLineId] = useState<string | null>(null);
  const [deletingLineId, setDeletingLineId] = useState<string | null>(null);

  const selectedCard = cards.find((card) => card.id === selectedId);

  useEffect(() => {
    if (!selectedId || !cards.some((card) => card.id === selectedId)) {
      setSelectedId(cards.find((card) => card.status === 'DRAFT')?.id ?? cards[0]?.id ?? '');
    }
  }, [cards, selectedId]);
  useEffect(() => {
    if (!lineFormatId && formats.length > 0) setLineFormatId(formats[0].id);
  }, [formats, lineFormatId]);

  const createCard = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onError(null);
    setCreating(true);
    try {
      if (editingCardId) {
        await rateCardsApi.update(editingCardId, {
          name: name.trim(),
          validFrom,
          validTo: validTo || null,
        });
        setEditingCardId(null);
        setName('');
        setValidTo('');
        await onChanged('Grille brouillon modifiée.');
      } else {
        const { data } = await rateCardsApi.create({
          name: name.trim(),
          validFrom,
          ...(validTo ? { validTo } : {}),
        });
        setName('');
        setValidTo('');
        setSelectedId(data.id);
        await onChanged('Grille brouillon créée. Ajoutez ses tarifs avant de l’activer.');
      }
    } catch (error) {
      onError(error instanceof Error ? error.message : 'L’enregistrement de la grille a échoué.');
    } finally {
      setCreating(false);
    }
  };

  const startEditCard = (card: AdminRateCardDto) => {
    setEditingCardId(card.id);
    setName(card.name);
    setValidFrom(card.validFrom);
    setValidTo(card.validTo ?? '');
  };

  const deleteCard = async (card: AdminRateCardDto) => {
    if (!(await confirmAction({ message: `Supprimer définitivement le brouillon « ${card.name} » et ses ${card.lines.length} ligne(s) ?` }))) return;
    onError(null);
    setDeletingCardId(card.id);
    try {
      await rateCardsApi.remove(card.id);
      if (editingCardId === card.id) {
        setEditingCardId(null);
        setName('');
        setValidTo('');
      }
      if (selectedId === card.id) setSelectedId('');
      await onChanged(`Grille « ${card.name} » supprimée.`);
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Impossible de supprimer cette grille.');
    } finally {
      setDeletingCardId(null);
    }
  };

  const addLine = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedCard || selectedCard.status !== 'DRAFT') return;
    onError(null);
    setSavingLine(true);
    const wasEditing = Boolean(editingLineId);
    try {
      const payload = {
        formatId: lineFormatId,
        daypart,
        channel: channel.trim(),
        grossPrice: Number(grossPrice),
        discountMaxPct: Number(discountMaxPct),
        currency: 'FCFA',
        isNegotiable,
      };
      if (editingLineId) {
        await rateCardsApi.updateLine(selectedCard.id, editingLineId, payload);
      } else {
        await rateCardsApi.addLine(selectedCard.id, payload);
      }
      setGrossPrice('');
      setEditingLineId(null);
      await onChanged(wasEditing ? 'Ligne tarifaire modifiée.' : 'Ligne tarifaire ajoutée.');
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Impossible d’ajouter cette ligne tarifaire.');
    } finally {
      setSavingLine(false);
    }
  };

  const editLine = (line: AdminRateCardDto['lines'][number]) => {
    setEditingLineId(line.id);
    setLineFormatId(line.formatId);
    setDaypart(line.daypart);
    setChannel(line.channel);
    setGrossPrice(String(line.grossPrice));
    setDiscountMaxPct(String(line.discountMaxPct));
    setIsNegotiable(line.isNegotiable);
  };

  const deleteLine = async (lineId: string) => {
    if (!selectedCard || !(await confirmAction({ message: 'Voulez-vous vraiment supprimer cette ligne de la grille ? Vous pourrez la restaurer depuis la corbeille.' }))) return;
    onError(null);
    setDeletingLineId(lineId);
    try {
      await rateCardsApi.deleteLine(selectedCard.id, lineId);
      if (editingLineId === lineId) setEditingLineId(null);
      await onChanged('Ligne tarifaire supprimée.');
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Impossible de supprimer cette ligne tarifaire.');
    } finally {
      setDeletingLineId(null);
    }
  };

  // Les grilles publiées sont immuables : on en fait un brouillon, on l'ajuste, puis on l'active.
  const duplicate = async (card: AdminRateCardDto) => {
    onError(null);
    setDuplicatingId(card.id);
    try {
      const { data } = await rateCardsApi.duplicate(card.id);
      await onChanged(`Brouillon « ${data.name} » créé avec ${card.lines.length} ligne(s) : modifiez les tarifs puis activez-le.`);
      setEditingLineId(null);
      setSelectedId(data.id);
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Impossible de dupliquer cette grille.');
    } finally {
      setDuplicatingId(null);
    }
  };

  const activate = async (card: AdminRateCardDto) => {
    if (!window.confirm(`Activer « ${card.name} » ? La grille actuellement active sera archivée.`)) return;
    onError(null);
    setActivatingId(card.id);
    try {
      await rateCardsApi.activate(card.id);
      await onChanged(`La grille « ${card.name} » est maintenant active.`);
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Impossible d’activer cette grille.');
    } finally {
      setActivatingId(null);
    }
  };

  return (
    <section className="space-y-5">
      <form onSubmit={(event) => void createCard(event)} className="surface-card grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_auto] lg:items-end">
        <label className="block text-xs font-semibold text-slate-600">
          Nom de la nouvelle grille
          <input required maxLength={150} value={name} onChange={(event) => setName(event.target.value)} className="form-control mt-1.5" placeholder="Ex. Grille commerciale 2026" />
        </label>
        <label className="block text-xs font-semibold text-slate-600">
          Valide à partir du
          <input required type="date" value={validFrom} onChange={(event) => setValidFrom(event.target.value)} className="form-control mt-1.5" />
        </label>
        <label className="block text-xs font-semibold text-slate-600">
          Valide jusqu’au (facultatif)
          <input type="date" min={nextDate(validFrom)} value={validTo} onChange={(event) => setValidTo(event.target.value)} className="form-control mt-1.5" />
        </label>
        <div className="flex flex-wrap gap-2">
          <button type="submit" disabled={creating} className="h-11 rounded-lg bg-brand-600 px-4 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
            {creating ? 'Enregistrement…' : editingCardId ? 'Enregistrer la grille' : 'Créer une grille'}
          </button>
          {editingCardId && (
            <button type="button" onClick={() => { setEditingCardId(null); setName(''); setValidFrom(today); setValidTo(''); }} className="h-11 rounded-lg border border-slate-200 px-3 text-sm font-semibold text-slate-600 hover:bg-slate-50">
              Annuler
            </button>
          )}
        </div>
      </form>

      <div className="grid items-start gap-5 xl:grid-cols-[1fr_1.15fr]">
        <div className="space-y-3">
          {cards.length === 0 && <div className="surface-card p-8 text-center text-sm text-slate-500">Aucune grille n’a encore été créée.</div>}
          {cards.map((card) => (
            <article key={card.id} className={`surface-card min-w-0 p-4 sm:p-5 ${selectedId === card.id ? 'border-brand-600/40 ring-1 ring-brand-600/10' : ''}`}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <button type="button" onClick={() => { setEditingLineId(null); setSelectedId(card.id); }} className="min-w-0 text-left">
                  <span className="block break-words font-semibold text-slate-900">{card.name}</span>
                  <span className="mt-1 block text-xs text-slate-500">
                    Du {formatDate(card.validFrom)}{card.validTo ? ` au ${formatDate(card.validTo)}` : ' · sans date de fin'} · {card.lines.length} ligne(s)
                  </span>
                </button>
                <StatusBadge status={card.status} />
              </div>
              {card.status !== 'DRAFT' && (
                <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2">
                  <button type="button" disabled={duplicatingId !== null} onClick={() => void duplicate(card)} className="btn-secondary !py-1.5 text-xs">
                    {duplicatingId === card.id ? 'Duplication…' : 'Dupliquer en brouillon'}
                  </button>
                  <span className="text-2xs text-slate-500">Grille publiée : non modifiable. Dupliquez-la pour changer les tarifs.</span>
                </div>
              )}
              {card.status === 'DRAFT' && (
                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={!card.lines.length || activatingId !== null}
                    onClick={() => void activate(card)}
                    className="h-9 rounded-lg border border-brand-600/25 px-3 text-xs font-semibold text-brand-600 hover:bg-brand-50 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {activatingId === card.id ? 'Activation…' : card.lines.length ? 'Activer cette grille' : 'Ajoutez une ligne pour activer'}
                  </button>
                  <button
                    type="button"
                    onClick={() => startEditCard(card)}
                    className="h-9 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                  >
                    Modifier
                  </button>
                  <button
                    type="button"
                    disabled={deletingCardId === card.id}
                    onClick={() => void deleteCard(card)}
                    className="h-9 rounded-lg border border-red-200 px-3 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-40"
                  >
                    {deletingCardId === card.id ? 'Suppression…' : 'Supprimer'}
                  </button>
                </div>
              )}
            </article>
          ))}
        </div>

        <section className="surface-card min-w-0 p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Détail tarifaire</p>
              <h2 className="mt-1 break-words text-base font-semibold text-slate-900">{selectedCard?.name ?? 'Sélectionnez une grille'}</h2>
            </div>
            {selectedCard && <StatusBadge status={selectedCard.status} />}
          </div>
          {selectedCard && (
            <>
              <div className="mt-3 flex flex-col items-end gap-2">
                <ExportButtons title={`Tarifs - ${selectedCard.name}`.slice(0, 100)} rows={selectedCard.lines} columns={[
                  ['Format', (l) => formats.find((f) => f.id === l.formatId)?.label ?? l.formatId],
                  ['Période', (l) => daypartLabel(l.daypart)], ['Chaîne', (l) => l.channel],
                  ['Tarif brut', (l) => l.grossPrice], ['Remise max (%)', (l) => l.discountMaxPct], ['Devise', (l) => l.currency],
                ]} key={selectedCard.id} importer={selectedCard.status === 'DRAFT' ? {
                  onImport: (file) => rateCardsApi.importLines(selectedCard.id, file),
                  onDone: () => void onChanged('Import des tarifs terminé.'),
                  template: { title: 'Modèle tarifs', columns: ['Format', 'Période', 'Chaîne', 'Tarif brut', 'Remise max (%)', 'Devise'] },
                } : undefined} />
              </div>
              {selectedCard.status === 'DRAFT' && (
                <form onSubmit={(event) => void addLine(event)} className="mt-5 grid gap-3 sm:grid-cols-2">
                  <label className="text-xs font-semibold text-slate-600 sm:col-span-2">
                    Format
                    <select required disabled={Boolean(editingLineId)} value={lineFormatId} onChange={(event) => setLineFormatId(event.target.value)} className="form-control mt-1.5 disabled:bg-slate-100">
                      <option value="" disabled>Choisir un format</option>
                      {formats.map((format) => <option key={format.id} value={format.id}>{format.label} · {format.category}</option>)}
                    </select>
                  </label>
                  <label className="text-xs font-semibold text-slate-600">
                    Période
                    <select value={daypart} onChange={(event) => setDaypart(event.target.value)} className="form-control mt-1.5">
                      <option value="DAY">Journée</option><option value="PRIME">Prime time</option><option value="NUIT">Nuit</option><option value="WEEKEND">Week-end</option>
                    </select>
                  </label>
                  <label className="text-xs font-semibold text-slate-600">
                    Chaîne / support
                    <input required maxLength={50} value={channel} onChange={(event) => setChannel(event.target.value)} className="form-control mt-1.5" />
                  </label>
                  <label className="text-xs font-semibold text-slate-600">
                    Tarif brut
                    <Fcfa className="mt-1.5">
                      <input required type="number" min="0" step="0.01" value={grossPrice} onChange={(event) => setGrossPrice(event.target.value)} className="form-control !pr-14" />
                    </Fcfa>
                  </label>
                  <label className="text-xs font-semibold text-slate-600">
                    Remise max. (%)
                    <input required type="number" min="0" max="100" step="0.01" value={discountMaxPct} onChange={(event) => setDiscountMaxPct(event.target.value)} className="form-control mt-1.5" />
                  </label>
                  <label className="flex items-center gap-2 text-xs font-semibold text-slate-600 sm:col-span-2">
                    <input type="checkbox" checked={isNegotiable} onChange={(event) => setIsNegotiable(event.target.checked)} className="rounded border-slate-300 text-brand-600 focus:ring-brand-600" />
                    Tarif négociable
                  </label>
                  <div className="flex flex-wrap gap-2 sm:col-span-2">
                    <button type="submit" disabled={savingLine || !formats.length} className="h-10 flex-1 rounded-lg bg-slate-900 px-4 text-sm font-semibold text-white hover:bg-slate-700 disabled:opacity-50">
                      {savingLine ? 'Enregistrement…' : editingLineId ? 'Enregistrer la modification' : 'Ajouter à la grille'}
                    </button>
                    {editingLineId && (
                      <button type="button" disabled={savingLine} onClick={() => setEditingLineId(null)} className="h-10 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50">
                        Annuler
                      </button>
                    )}
                  </div>
                </form>
              )}
              {selectedCard.lines.length > 0 ? (
                <ul className="mt-5 divide-y divide-slate-100 border-t border-slate-100">
                  {selectedCard.lines.map((line) => {
                    const format = formats.find((item) => item.id === line.formatId);
                    return (
                      <li key={line.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                        <div className="min-w-0">
                          <p className="break-words font-semibold text-slate-800">{format?.label ?? line.formatId}</p>
                          <p className="text-xs text-slate-500">{line.channel} · {daypartLabel(line.daypart)} · remise max. {line.discountMaxPct}%</p>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="shrink-0 font-semibold text-slate-800">{fcfa(line.grossPrice, line.currency)}</span>
                          {selectedCard.status === 'DRAFT' && (
                            <>
                              <button type="button" onClick={() => editLine(line)} className="rounded-md border border-slate-200 px-2 py-1 text-2xs font-semibold text-brand-600 hover:bg-brand-50">
                                Modifier
                              </button>
                              <button type="button" disabled={deletingLineId === line.id} onClick={() => void deleteLine(line.id)} className="rounded-md border border-red-100 px-2 py-1 text-2xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50">
                                {deletingLineId === line.id ? '…' : 'Supprimer'}
                              </button>
                            </>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className="mt-5 rounded-lg bg-slate-50 px-3 py-4 text-sm text-slate-500">Aucun tarif saisi dans cette grille.</p>
              )}
            </>
          )}
        </section>
      </div>
      <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-5 text-amber-900">
        Une grille active est immédiatement publiée dans le catalogue visiteur; elle archive la précédente. Les tarifs de démonstration restent fictifs.
      </p>
    </section>
  );
}

function UsersPanel({
  users,
  onChanged,
  onError,
}: {
  users: AdminUserDto[];
  onChanged: (users: AdminUserDto[], message: string) => void;
  onError: (message: string | null) => void;
}) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<AdminUserDto['role']>('COMMERCIAL');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [saving, setSaving] = useState(false);
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  /** Compte dont on transfère le portefeuille (départ d'un commercial). */
  const [reassigning, setReassigning] = useState<AdminUserDto | null>(null);
  const { managers, reload: reloadManagers } = useAccountManagers();
  const [editing, setEditing] = useState<AdminUserDto | null>(null);
  const currentUserId = useAuthStore((state) => state.user?.id);

  const createUser = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onError(null);
    if (password.length < 10) return onError('Le mot de passe doit contenir au moins 10 caractères.');
    if (password !== confirmPassword) return onError('Les deux mots de passe ne correspondent pas.');
    setSaving(true);
    try {
      const { data } = await adminUsersApi.create({ name: name.trim(), email: email.trim(), role, password });
      setName('');
      setEmail('');
      setRole('COMMERCIAL');
      setPassword('');
      setConfirmPassword('');
      onChanged([data, ...users], `Le compte ${data.email} a été créé.`);
    } catch (error) {
      onError(error instanceof Error ? error.message : 'La création du compte a échoué.');
    } finally {
      setSaving(false);
    }
  };

  const toggleActive = async (user: AdminUserDto) => {
    onError(null);
    setUpdatingId(user.id);
    try {
      await adminUsersApi.setActive(user.id, !user.isActive);
      onChanged(users.map((item) => item.id === user.id ? { ...item, isActive: !user.isActive } : item),
        user.isActive ? `Le compte ${user.email} a été désactivé.` : `Le compte ${user.email} a été réactivé.`);
    } catch (error) {
      // Un commercial qui suit encore des clients : on propose directement la réaffectation.
      if (error instanceof ApiError && error.code === 'USER_HAS_CLIENTS') {
        onError(`${error.message} Choisissez son successeur ci-dessous, puis désactivez le compte.`);
        void reloadManagers();
        setReassigning(user);
        return;
      }
      onError(error instanceof Error ? error.message : 'La mise à jour du compte a échoué.');
    } finally {
      setUpdatingId(null);
    }
  };

  return (
    <section className="grid items-start gap-5 xl:grid-cols-[0.8fr_1.2fr]">
      <form onSubmit={(event) => void createUser(event)} className="surface-card space-y-4 p-5 sm:p-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-600">Nouvel accès</p>
          <h2 className="mt-1 text-lg font-semibold text-slate-900">Créer un compte</h2>
        </div>
        <label className="block text-xs font-semibold text-slate-600">Nom complet
          <input required data-kind="fullname" minLength={8} maxLength={100} value={name} onChange={(event) => setName(event.target.value)} className="form-control mt-1.5" autoComplete="name" />
        </label>
        <label className="block text-xs font-semibold text-slate-600">Adresse e-mail
          <input autoCapitalize="none" autoCorrect="off" spellCheck={false} required type="email" maxLength={150} value={email} onChange={(event) => setEmail(event.target.value)} className="form-control mt-1.5" autoComplete="email" />
        </label>
        <label className="block text-xs font-semibold text-slate-600">Rôle
          <select value={role} onChange={(event) => setRole(event.target.value as AdminUserDto['role'])} className="form-control mt-1.5">
            <option value="COMMERCIAL">Commercial</option><option value="DG">Directeur général (lecture seule)</option><option value="ADMIN">Administrateur</option>
          </select>
        </label>
        <label className="block text-xs font-semibold text-slate-600">Mot de passe initial
          <input autoCapitalize="none" autoCorrect="off" spellCheck={false} required type="password" minLength={10} maxLength={128} value={password} onChange={(event) => setPassword(event.target.value)} className="form-control mt-1.5" autoComplete="new-password" />
          <span className="mt-1 block font-normal text-slate-400">10 caractères minimum, ni trop courant ni uniquement numérique. Transmettez-le à la personne de façon sécurisée.</span>
        </label>
        <label className="block text-xs font-semibold text-slate-600">Confirmer le mot de passe
          <input autoCapitalize="none" autoCorrect="off" spellCheck={false} required type="password" minLength={10} maxLength={128} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} className="form-control mt-1.5" autoComplete="new-password" />
        </label>
        <button type="submit" disabled={saving} className="h-11 w-full rounded-lg bg-brand-600 px-4 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
          {saving ? 'Création…' : 'Créer le compte'}
        </button>
      </form>

      <section className="surface-card min-w-0 p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Accès enregistrés</p>
            <h2 className="mt-1 text-lg font-semibold text-slate-900">{users.length} compte(s)</h2>
          </div>
        </div>
        <ExportButtons title="Comptes" rows={users} className="mt-3" columns={[
          ['Nom', (u) => u.name], ['E-mail', (u) => u.email], ['Rôle', (u) => roleLabel(u.role)],
          ['Clients suivis', (u) => u.clientCount],
          ['Statut', (u) => (u.isActive ? 'Actif' : 'Désactivé')], ['Créé le', (u) => fdatetime(u.createdAt)],
        ]} />
        {users.length === 0 ? (
          <p className="mt-5 text-sm text-slate-500">Aucun compte à afficher.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-100">
            {users.map((user) => (
              <li key={user.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0">
                  <p className="break-words text-sm font-semibold text-slate-800">{user.name}</p>
                  <p className="break-all text-xs text-slate-500">{user.email} · {roleLabel(user.role)}</p>
                  <p className="mt-1 text-2xs text-slate-400">
                    Créé le {fdatetime(user.createdAt)}
                    {user.clientCount > 0 && <> · <span className="font-semibold text-brand-700">{user.clientCount} client{user.clientCount > 1 ? 's' : ''} suivi{user.clientCount > 1 ? 's' : ''}</span></>}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {user.clientCount > 0 && (
                    <button type="button" onClick={() => { void reloadManagers(); setReassigning(user); }}
                      className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50">
                      Réaffecter
                    </button>
                  )}
                  <StatusBadge status={user.isActive ? 'ACTIVE' : 'INACTIVE'} />
                  <button
                    type="button"
                    onClick={() => setEditing(user)}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-brand-600 hover:bg-brand-50"
                  >
                    Modifier
                  </button>
                  <button
                    type="button"
                    disabled={updatingId === user.id || user.id === currentUserId}
                    onClick={() => void toggleActive(user)}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                    title={user.id === currentUserId ? 'Vous ne pouvez pas désactiver votre propre compte.' : undefined}
                  >
                    {updatingId === user.id ? '…' : user.isActive ? 'Désactiver' : 'Réactiver'}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 rounded-lg bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-500">
          La désactivation bloque immédiatement les nouvelles requêtes authentifiées de ce compte. Le dernier administrateur actif ne peut pas être désactivé.
        </p>
      </section>
      {reassigning && (
        <ReassignPortfolioDialog from={reassigning} managers={managers} onClose={() => setReassigning(null)}
          onDone={(message) => {
            const moved = reassigning.id;
            setReassigning(null);
            void reloadManagers();
            onError(null);
            onChanged(users.map((item) => (item.id === moved ? { ...item, clientCount: 0 } : item)), message);
          }} />
      )}
      {editing && (
        <UserEditDialog
          user={editing}
          isSelf={editing.id === currentUserId}
          onClose={() => setEditing(null)}
          onSaved={(updated, message) => {
            setEditing(null);
            onChanged(users.map((item) => (item.id === updated.id ? updated : item)), message);
          }}
        />
      )}
    </section>
  );
}

function StatusBadge({ status }: { status: string }) {
  const labels: Record<string, string> = {
    DRAFT: 'Brouillon',
    ACTIVE: 'Active',
    ARCHIVED: 'Archivée',
    INACTIVE: 'Désactivé',
  };
  const color = status === 'ACTIVE'
    ? 'bg-emerald-100 text-emerald-700'
    : status === 'DRAFT'
      ? 'bg-amber-100 text-amber-800'
      : status === 'ARCHIVED' || status === 'INACTIVE'
        ? 'bg-slate-100 text-slate-500'
        : 'bg-slate-100 text-slate-600';
  return <span className={`shrink-0 rounded-full px-2.5 py-1 text-2xs font-semibold ${color}`}>{labels[status] ?? status}</span>;
}

function roleLabel(role: AdminUserDto['role']): string {
  return role === 'ADMIN' ? 'Administrateur' : role === 'COMMERCIAL' ? 'Commercial' : 'Directeur général (lecture seule)';
}

function daypartLabel(daypart: string): string {
  return daypart === 'PRIME' ? 'Prime time' : daypart === 'DAY' ? 'Journée' : daypart === 'NUIT' ? 'Nuit' : 'Week-end';
}

function formatDate(value: string): string {
  const date = new Date(`${value.slice(0, 10)}T00:00:00.000Z`);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeZone: 'UTC' }).format(date);
}

function localDate(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

function nextDate(value: string): string {
  const date = new Date(`${value}T00:00:00.000Z`);
  if (Number.isNaN(date.getTime())) return value;
  date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().slice(0, 10);
}
