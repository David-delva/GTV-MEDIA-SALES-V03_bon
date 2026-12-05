// =============================================================================
// GTV Media Sales — Composant : FollowUpsPanel
// Relances commerciales d'un projet : liste, ajout, complétion, suppression.
// API : /projects/:id/follow-ups (lecture tous rôles, écriture propriétaire/ADMIN).
// =============================================================================

import React, { useCallback, useEffect, useState, type FormEvent } from 'react';
import { projectsApi, type FollowUpDto } from '../../services/api';
import { confirmAction } from '../ui/ConfirmDialog';
import { fdatetime } from '../../utils/salesFormat';

export function FollowUpsPanel({ projectId, canWrite }: { projectId: string; canWrite: boolean }) {
  const [items, setItems] = useState<FollowUpDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState('');
  const [dueDate, setDueDate] = useState(today());
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await projectsApi.listFollowUps(projectId);
      setItems(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de charger les relances.');
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { void load(); }, [load]);

  const add = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = note.trim();
    if (!trimmed) return setError('Saisissez le contenu de la relance.');
    setSaving(true);
    setError(null);
    try {
      await projectsApi.createFollowUp(projectId, { note: trimmed, dueDate });
      setNote('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "La relance n'a pas pu être ajoutée.");
    } finally {
      setSaving(false);
    }
  };

  const toggle = async (item: FollowUpDto) => {
    setBusyId(item.id);
    setError(null);
    try {
      await projectsApi.updateFollowUp(projectId, item.id, { completed: !item.completedAt });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Mise à jour impossible.');
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (item: FollowUpDto) => {
    if (!(await confirmAction({ message: 'Voulez-vous vraiment supprimer cette relance ? Vous pourrez la restaurer depuis la corbeille.' }))) return;
    setBusyId(item.id);
    setError(null);
    try {
      await projectsApi.deleteFollowUp(projectId, item.id);
      setItems((current) => current.filter((f) => f.id !== item.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Suppression impossible.');
    } finally {
      setBusyId(null);
    }
  };

  const open = items.filter((f) => !f.completedAt).length;

  return (
    <section aria-labelledby="follow-ups-title" className="surface-card p-4 sm:p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 id="follow-ups-title" className="text-[11px] font-bold uppercase tracking-[0.14em] text-slate-500">
          Relances
        </h2>
        <span className="text-xs text-slate-400">{open} à faire · {items.length - open} faite(s)</span>
      </div>

      {canWrite && (
        <form onSubmit={(event) => void add(event)} className="mt-3 grid gap-2 sm:grid-cols-[1fr_150px_auto]">
          <label className="sr-only" htmlFor="follow-up-note">Note de relance</label>
          <input
            id="follow-up-note"
            value={note}
            maxLength={2000}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Ex. Rappeler le client pour valider le plan"
            className="form-control !min-h-[38px] !py-1.5"
          />
          <label className="sr-only" htmlFor="follow-up-date">Échéance</label>
          <input
            id="follow-up-date"
            type="date"
            required
            value={dueDate}
            onChange={(event) => setDueDate(event.target.value)}
            className="form-control !min-h-[38px] !py-1.5"
          />
          <button
            type="submit"
            disabled={saving}
            className="h-[38px] rounded-lg bg-slate-900 px-4 text-xs font-bold text-white hover:bg-slate-700 disabled:opacity-50"
          >
            {saving ? 'Ajout…' : 'Ajouter'}
          </button>
        </form>
      )}

      {error && <p role="alert" className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</p>}

      {loading ? (
        <p className="mt-4 text-xs text-slate-400">Chargement…</p>
      ) : items.length === 0 ? (
        <p className="mt-4 text-xs text-slate-400">Aucune relance planifiée.</p>
      ) : (
        <ul className="mt-3 divide-y divide-slate-100">
          {items.map((item) => {
            const late = !item.completedAt && item.dueDate < today();
            return (
              <li key={item.id} className="flex items-start gap-3 py-2.5">
                <input
                  type="checkbox"
                  checked={Boolean(item.completedAt)}
                  disabled={!canWrite || busyId === item.id}
                  onChange={() => void toggle(item)}
                  aria-label={item.completedAt ? 'Rouvrir la relance' : 'Marquer comme faite'}
                  className="mt-0.5 h-4 w-4 accent-[#0055B8]"
                />
                <div className="min-w-0 flex-1">
                  <p className={`break-words text-sm ${item.completedAt ? 'text-slate-400 line-through' : 'text-slate-800'}`}>
                    {item.note}
                  </p>
                  <p className={`mt-0.5 text-[11px] ${late ? 'font-semibold text-red-600' : 'text-slate-400'}`}>
                    Échéance {formatDate(item.dueDate)}{late ? ' · en retard' : ''} · {item.authorName}
                  </p>
                  <p className="text-[11px] text-slate-400">
                    Ajoutée le {fdatetime(item.createdAt)}{item.completedAt ? ` · faite le ${fdatetime(item.completedAt)}` : ''}
                  </p>
                </div>
                {canWrite && (
                  <button
                    type="button"
                    disabled={busyId === item.id}
                    onClick={() => void remove(item)}
                    className="shrink-0 rounded px-1.5 text-sm text-slate-300 hover:bg-red-50 hover:text-red-600"
                    aria-label="Supprimer la relance"
                  >
                    ×
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function today(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

function formatDate(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' }).format(date);
}
