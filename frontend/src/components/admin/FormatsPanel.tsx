// =============================================================================
// GTV Media Sales — Administration : formats publicitaires
// GET/POST /admin/formats, PATCH /admin/formats/:id. Un format n'est jamais
// supprimé (des lignes tarifaires y font référence) : on le désactive.
// =============================================================================

import React, { useCallback, useEffect, useState, type FormEvent } from 'react';
import { formatsApi, type AdminFormatDto, type FormatCategory, type FormatPayload } from '../../services/api';

const CATEGORIES: Array<{ value: FormatCategory; label: string }> = [
  { value: 'SPOT', label: 'Spot' },
  { value: 'PARRAINAGE', label: 'Parrainage' },
  { value: 'HABILLAGE', label: 'Habillage' },
  { value: 'AUTRE', label: 'Autre' },
];

const EMPTY = { code: '', label: '', category: 'SPOT' as FormatCategory, durationSec: '' };

export function FormatsPanel({
  onNotice,
  onError,
  onChanged,
}: {
  onNotice: (message: string) => void;
  onError: (message: string | null) => void;
  /** Les formats actifs ont changé (liste de saisie des grilles à recharger). */
  onChanged: () => void;
}) {
  const [formats, setFormats] = useState<AdminFormatDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(EMPTY);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await formatsApi.listAdmin();
      setFormats(data);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Impossible de charger les formats.');
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { void load(); }, [load]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onError(null);
    const duration = form.durationSec === '' ? null : Number(form.durationSec);
    if (duration !== null && (!Number.isInteger(duration) || duration <= 0)) {
      return onError('La durée doit être un nombre entier de secondes, ou vide.');
    }
    const payload: Partial<FormatPayload> = {
      code: form.code.trim().toUpperCase(),
      label: form.label.trim(),
      category: form.category,
      durationSec: duration,
    };
    setSaving(true);
    try {
      if (editingId) {
        await formatsApi.update(editingId, payload);
        onNotice(`Format ${payload.code} modifié.`);
      } else {
        await formatsApi.create({ ...(payload as FormatPayload), isActive: true });
        onNotice(`Format ${payload.code} créé.`);
      }
      setForm(EMPTY);
      setEditingId(null);
      await load();
      onChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Le format n'a pas pu être enregistré.");
    } finally {
      setSaving(false);
    }
  };

  const edit = (fmt: AdminFormatDto) => {
    setEditingId(fmt.id);
    setForm({
      code: fmt.code,
      label: fmt.label,
      category: fmt.category as FormatCategory,
      durationSec: fmt.durationSec == null ? '' : String(fmt.durationSec),
    });
  };

  const toggle = async (fmt: AdminFormatDto) => {
    onError(null);
    setBusyId(fmt.id);
    try {
      await formatsApi.update(fmt.id, { isActive: !fmt.isActive });
      onNotice(fmt.isActive ? `Format ${fmt.code} désactivé.` : `Format ${fmt.code} réactivé.`);
      await load();
      onChanged();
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
          <p className="text-xs font-bold uppercase tracking-wide text-[#0055B8]">{editingId ? 'Modification' : 'Nouveau format'}</p>
          <h2 className="mt-1 text-lg font-bold text-slate-900">{editingId ? 'Modifier le format' : 'Créer un format'}</h2>
        </div>
        <label className="block text-xs font-bold text-slate-600">Code
          <input required maxLength={50} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })} className="form-control mt-1.5 font-mono uppercase" placeholder="SPOT_30S" />
          <span className="mt-1 block font-normal text-slate-400">Majuscules, chiffres et « _ ».</span>
        </label>
        <label className="block text-xs font-bold text-slate-600">Libellé
          <input required maxLength={100} value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} className="form-control mt-1.5" placeholder="Spot 30 secondes" />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs font-bold text-slate-600">Catégorie
            <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value as FormatCategory })} className="form-control mt-1.5">
              {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
          </label>
          <label className="block text-xs font-bold text-slate-600">Durée (s)
            <input type="number" min="1" step="1" value={form.durationSec} onChange={(e) => setForm({ ...form, durationSec: e.target.value })} className="form-control mt-1.5" placeholder="Sans objet" />
          </label>
        </div>
        <div className="flex gap-2">
          <button type="submit" disabled={saving} className="h-11 flex-1 rounded-lg bg-[#0055B8] px-4 text-sm font-bold text-white hover:bg-[#00338D] disabled:opacity-50">
            {saving ? 'Enregistrement…' : editingId ? 'Enregistrer' : 'Créer le format'}
          </button>
          {editingId && (
            <button type="button" onClick={() => { setEditingId(null); setForm(EMPTY); }} className="h-11 rounded-lg border border-slate-200 px-4 text-sm font-bold text-slate-600 hover:bg-slate-50">
              Annuler
            </button>
          )}
        </div>
      </form>

      <section className="surface-card min-w-0 p-5 sm:p-6">
        <p className="text-xs font-bold uppercase tracking-wide text-slate-400">Catalogue</p>
        <h2 className="mt-1 text-lg font-bold text-slate-900">{formats.length} format(s)</h2>
        {loading ? (
          <p className="mt-5 text-sm text-slate-500">Chargement…</p>
        ) : formats.length === 0 ? (
          <p className="mt-5 text-sm text-slate-500">Aucun format : créez-en un pour pouvoir saisir des tarifs.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-100">
            {formats.map((fmt) => (
              <li key={fmt.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0">
                  <p className={`break-words text-sm font-bold ${fmt.isActive ? 'text-slate-800' : 'text-slate-400'}`}>{fmt.label}</p>
                  <p className="text-xs text-slate-500">
                    <span className="font-mono">{fmt.code}</span> · {CATEGORIES.find((c) => c.value === fmt.category)?.label ?? fmt.category}
                    {fmt.durationSec ? ` · ${fmt.durationSec} s` : ''} · {fmt.lineCount} ligne(s) tarifaire(s)
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${fmt.isActive ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>
                    {fmt.isActive ? 'Actif' : 'Inactif'}
                  </span>
                  <button type="button" onClick={() => edit(fmt)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-bold text-[#0055B8] hover:bg-[#eef3fb]">
                    Modifier
                  </button>
                  <button type="button" disabled={busyId === fmt.id} onClick={() => void toggle(fmt)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-bold text-slate-600 hover:bg-slate-50 disabled:opacity-40">
                    {busyId === fmt.id ? '…' : fmt.isActive ? 'Désactiver' : 'Réactiver'}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
