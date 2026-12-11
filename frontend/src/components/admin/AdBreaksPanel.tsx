import React, { useCallback, useEffect, useState, type FormEvent } from 'react';
import { adBreakApi, availabilityApi, type AdBreakDto, type CapacityDto } from '../../services/salesApi';
import { errorMessage } from '../../utils/salesFormat';
import { confirmAction } from '../ui/ConfirmDialog';
import { Badge, Field, Loading } from '../sales/SalesUi';

const WEEKDAYS = ['Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim'];
const EMPTY = { slot: '', label: '', airTime: '', durationS: '180', days: [] as number[] };

function daysText({ days, daypart }: AdBreakDto) {
  const weekend = daypart === 'WEEKEND';
  const kept = weekend ? days.filter((d) => d >= 5) : days;
  if (kept.length === 0) return weekend ? 'samedi et dimanche' : 'tous les jours';
  return kept.length === 7 ? 'tous les jours' : kept.map((d) => WEEKDAYS[d]).join(', ');
}

/** Écrans publicitaires : coupures à heure prévue, avec une durée vendable en secondes. */
export function AdBreaksPanel({ onNotice, onError }: {
  onNotice: (message: string) => void;
  onError: (message: string | null) => void;
}) {
  const [rows, setRows] = useState<AdBreakDto[] | null>(null);
  const [slots, setSlots] = useState<CapacityDto[]>([]);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [breaks, all] = await Promise.all([adBreakApi.list(), availabilityApi.capacities()]);
      setRows(breaks.data);
      setSlots(all.data);
    } catch (err) {
      setRows([]);
      onError(errorMessage(err, 'Écrans indisponibles.'));
    }
  }, [onError]);

  useEffect(() => { void load(); }, [load]);

  const act = async (action: () => Promise<unknown>, message: string) => {
    setBusy(true);
    onError(null);
    try {
      await action();
      onNotice(message);
      await load();
      return true;
    } catch (err) {
      onError(errorMessage(err, 'Action impossible.'));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const reset = () => { setForm(EMPTY); setEditing(null); };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const [channel, daypart] = form.slot.split('|');
    const payload = { channel, daypart, label: form.label.trim(), airTime: form.airTime, durationS: Number(form.durationS), days: form.days };
    const done = await act(
      () => (editing ? adBreakApi.update(editing, payload) : adBreakApi.create(payload)),
      editing ? 'Écran modifié.' : 'Écran ajouté.'
    );
    if (done) reset();
  };

  const edit = (row: AdBreakDto) => {
    setEditing(row.id);
    setForm({ slot: `${row.channel}|${row.daypart}`, label: row.label, airTime: row.airTime, durationS: String(row.durationS), days: row.days });
  };

  const remove = async (row: AdBreakDto) => {
    if (!(await confirmAction({ message: `Voulez-vous vraiment supprimer l’écran de ${row.airTime} « ${row.label} » (${row.channel}) ? Vous pourrez le restaurer depuis la corbeille.` }))) return;
    if (await act(() => adBreakApi.remove(row.id), 'Écran placé dans la corbeille.') && editing === row.id) reset();
  };

  if (!rows) return <Loading />;
  const daypartLabel = (row: AdBreakDto) => slots.find((s) => s.daypart === row.daypart)?.daypartLabel ?? row.daypart;

  return (
    <div className="space-y-5">
      <form onSubmit={(event) => void submit(event)} className="surface-card space-y-4 p-5">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">{editing ? 'Modifier l’écran' : 'Nouvel écran publicitaire'}</h2>
          <p className="mt-1 text-sm text-slate-500">Une coupure publicitaire à une heure prévue. Seuls les formats ayant une durée (spots) peuvent s’y placer.</p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Chaîne · tranche">
            <select required value={form.slot} onChange={(e) => setForm({ ...form, slot: e.target.value })} className="form-control">
              <option value="">— Choisir —</option>
              {slots.map((s) => <option key={`${s.channel}|${s.daypart}`} value={`${s.channel}|${s.daypart}`}>{s.channel} · {s.daypartLabel}</option>)}
            </select>
          </Field>
          <Field label="Nom de l’écran">
            <input required maxLength={100} value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} className="form-control" placeholder="Avant le journal du soir" />
          </Field>
          <Field label="Heure prévue">
            <input required type="time" value={form.airTime} onChange={(e) => setForm({ ...form, airTime: e.target.value })} className="form-control" />
          </Field>
          <Field label="Durée vendable (secondes)">
            <input required type="number" min={1} max={3600} step={1} value={form.durationS} onChange={(e) => setForm({ ...form, durationS: e.target.value })} className="form-control" />
          </Field>
        </div>
        <fieldset>
          <legend className="text-xs font-semibold text-slate-600">Jours de passage <span className="font-normal text-slate-400">(aucun coché : tous les jours de la tranche)</span></legend>
          <div className="mt-2 flex flex-wrap gap-3 text-sm">
            {WEEKDAYS.map((name, day) => (
              <label key={name} className="flex items-center gap-1.5">
                <input type="checkbox" checked={form.days.includes(day)}
                  onChange={(e) => setForm({ ...form, days: e.target.checked ? [...form.days, day] : form.days.filter((d) => d !== day) })} />
                {name}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="flex justify-end gap-2">
          {editing && <button type="button" className="btn-secondary" onClick={reset} disabled={busy}>Annuler</button>}
          <button type="submit" className="btn-primary" disabled={busy}>{editing ? 'Enregistrer' : 'Ajouter l’écran'}</button>
        </div>
      </form>

      <section className="surface-card divide-y divide-slate-100">
        {rows.length === 0 && <p className="p-5 text-sm text-slate-500">Aucun écran pour l’instant.</p>}
        {rows.map((row) => (
          <div key={row.id} className={`flex flex-wrap items-center gap-3 px-5 py-3 ${row.isActive ? '' : 'opacity-60'}`}>
            <span className="font-mono text-base font-semibold text-brand-600">{row.airTime}</span>
            <span className="min-w-[200px] flex-1">
              <span className="block text-sm font-semibold text-slate-800">{row.label}</span>
              <span className="text-xs text-slate-500">{row.channel} · {daypartLabel(row)} · {row.durationS} s · {daysText(row)}</span>
            </span>
            {!row.isActive && <Badge label="Désactivé" tone="slate" />}
            <button type="button" className="text-xs font-semibold text-brand-600 hover:underline" onClick={() => edit(row)}>Modifier</button>
            <button type="button" className="text-xs font-semibold text-slate-600 hover:underline" disabled={busy}
              onClick={() => void act(() => adBreakApi.update(row.id, { isActive: !row.isActive }), row.isActive ? 'Écran désactivé.' : 'Écran réactivé.')}>
              {row.isActive ? 'Désactiver' : 'Réactiver'}
            </button>
            <button type="button" className="text-xs font-semibold text-red-600 hover:underline" disabled={busy} onClick={() => void remove(row)}>Supprimer</button>
          </div>
        ))}
      </section>
    </div>
  );
}
