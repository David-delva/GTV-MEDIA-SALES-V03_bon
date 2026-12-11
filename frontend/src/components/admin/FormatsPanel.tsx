// =============================================================================
// GTV Media Sales — Administration : formats publicitaires
// GET/POST /admin/formats, PATCH /admin/formats/:id. Un format n'est jamais
// supprimé (des lignes tarifaires y font référence) : on le désactive.
// =============================================================================

import React, { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ExportButtons } from '../ui/TableTools';
import { mediaImageForFormat } from '../../utils/mediaAssets';
import { apiUrl, formatsApi, type AdminFormatDto, type FormatCategory, type FormatPayload } from '../../services/api';

const CATEGORIES: Array<{ value: FormatCategory; label: string }> = [
  { value: 'SPOT', label: 'Spot' },
  { value: 'PARRAINAGE', label: 'Parrainage' },
  { value: 'HABILLAGE', label: 'Habillage' },
  { value: 'AUTRE', label: 'Autre' },
];

const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/bmp'];
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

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
  const [image, setImage] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const imageInput = useRef<HTMLInputElement>(null);
  const editing = formats.find((fmt) => fmt.id === editingId);
  const currentImage = preview ?? (editing?.imageUrl ? apiUrl(editing.imageUrl) : null);

  useEffect(() => {
    if (!image) { setPreview(null); return undefined; }
    const url = URL.createObjectURL(image);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [image]);

  const clearImage = () => {
    setImage(null);
    if (imageInput.current) imageInput.current.value = '';
  };

  const chooseImage = (file: File | null) => {
    onError(null);
    if (file && (!IMAGE_TYPES.includes(file.type) || file.size > MAX_IMAGE_BYTES)) {
      clearImage();
      return onError('Choisissez une image JPG, PNG, WEBP, GIF ou BMP de 5 Mo maximum.');
    }
    setImage(file);
  };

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
    if (!editingId && !image) return onError('Ajoutez une image pour le nouveau format.');
    setSaving(true);
    try {
      if (editingId) {
        await formatsApi.update(editingId, payload);
        if (image) await formatsApi.setImage(editingId, image);
        onNotice(`Format ${payload.code} modifié.`);
      } else {
        await formatsApi.create({ ...(payload as FormatPayload), isActive: true }, image as File);
        onNotice(`Format ${payload.code} créé.`);
      }
      setForm(EMPTY);
      setEditingId(null);
      clearImage();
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
    clearImage();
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
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-600">{editingId ? 'Modification' : 'Nouveau format'}</p>
          <h2 className="mt-1 text-lg font-semibold text-slate-900">{editingId ? 'Modifier le format' : 'Créer un format'}</h2>
        </div>
        <label className="block text-xs font-semibold text-slate-600">Code
          <input required maxLength={50} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })} className="form-control mt-1.5 font-mono uppercase" placeholder="SPOT_30S" />
          <span className="mt-1 block font-normal text-slate-400">Majuscules, chiffres et « _ ».</span>
        </label>
        <label className="block text-xs font-semibold text-slate-600">Libellé
          <input required maxLength={100} value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} className="form-control mt-1.5" placeholder="Spot 30 secondes" />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs font-semibold text-slate-600">Catégorie
            <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value as FormatCategory })} className="form-control mt-1.5">
              {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
          </label>
          <label className="block text-xs font-semibold text-slate-600">Durée (s)
            <input type="number" min="1" step="1" value={form.durationSec} onChange={(e) => setForm({ ...form, durationSec: e.target.value })} className="form-control mt-1.5" placeholder="Sans objet" />
          </label>
        </div>
        <label className="block text-xs font-semibold text-slate-600">{editingId ? 'Remplacer l’image (facultatif)' : 'Image du format'}
          <input ref={imageInput} type="file" required={!editingId} accept={IMAGE_TYPES.join(',')} onChange={(e) => chooseImage(e.target.files?.[0] ?? null)} className="form-control mt-1.5" />
          <span className="mt-1 block font-normal text-slate-400">JPG, PNG, WEBP, GIF ou BMP, 5 Mo maximum. Affichée sur la page d’accueil.</span>
        </label>
        {currentImage && <img src={currentImage} alt="Aperçu de l’image du format" className="h-36 w-full rounded-lg border border-slate-200 object-cover" />}
        <div className="flex gap-2">
          <button type="submit" disabled={saving} className="h-11 flex-1 rounded-lg bg-brand-600 px-4 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
            {saving ? 'Enregistrement…' : editingId ? 'Enregistrer' : 'Créer le format'}
          </button>
          {editingId && (
            <button type="button" onClick={() => { setEditingId(null); setForm(EMPTY); clearImage(); }} className="h-11 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50">
              Annuler
            </button>
          )}
        </div>
      </form>

      <section className="surface-card min-w-0 p-5 sm:p-6">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Catalogue</p>
        <h2 className="mt-1 text-lg font-semibold text-slate-900">{formats.length} format(s)</h2>
        <div className="mt-3 flex flex-col items-end gap-2">
          <ExportButtons title="Formats" rows={formats} columns={[
            ['Code', (f) => f.code], ['Libellé', (f) => f.label], ['Catégorie', (f) => f.category],
            ['Durée (s)', (f) => f.durationSec], ['Lignes tarifaires', (f) => f.lineCount], ['Statut', (f) => (f.isActive ? 'Actif' : 'Inactif')],
          ]} importer={{ onImport: formatsApi.importExcel, onDone: () => { void load(); onChanged(); },
            template: { title: 'Modèle formats', columns: ['Code', 'Libellé', 'Catégorie', 'Durée (s)'] } }} />
        </div>
        {loading ? (
          <p className="mt-5 text-sm text-slate-500">Chargement…</p>
        ) : formats.length === 0 ? (
          <p className="mt-5 text-sm text-slate-500">Aucun format : créez-en un pour pouvoir saisir des tarifs.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-100">
            {formats.map((fmt) => (
              <li key={fmt.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <img src={mediaImageForFormat({ ...fmt, formatLabel: fmt.label }).src} alt="" className="h-12 w-16 shrink-0 rounded-md object-cover" />
                <div className="min-w-0 flex-1">
                  <p className={`break-words text-sm font-semibold ${fmt.isActive ? 'text-slate-800' : 'text-slate-400'}`}>{fmt.label}</p>
                  <p className="text-xs text-slate-500">
                    <span className="font-mono">{fmt.code}</span> · {CATEGORIES.find((c) => c.value === fmt.category)?.label ?? fmt.category}
                    {fmt.durationSec ? ` · ${fmt.durationSec} s` : ''} · {fmt.lineCount} ligne(s) tarifaire(s)
                    {fmt.imageUrl ? '' : ' · image par défaut'}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`rounded-full px-2.5 py-1 text-2xs font-semibold ${fmt.isActive ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>
                    {fmt.isActive ? 'Actif' : 'Inactif'}
                  </span>
                  <button type="button" onClick={() => edit(fmt)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-brand-600 hover:bg-brand-50">
                    Modifier
                  </button>
                  <button type="button" disabled={busyId === fmt.id} onClick={() => void toggle(fmt)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-40">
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
