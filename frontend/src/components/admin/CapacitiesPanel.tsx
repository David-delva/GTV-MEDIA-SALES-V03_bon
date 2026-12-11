import React, { useEffect, useState, type FormEvent } from 'react';
import { availabilityApi, type CapacityDto } from '../../services/salesApi';
import { errorMessage } from '../../utils/salesFormat';
import { confirmAction } from '../ui/ConfirmDialog';
import { Loading } from '../sales/SalesUi';

const keyOf = (row: CapacityDto) => `${row.channel}|${row.daypart}`;
const toDrafts = (rows: CapacityDto[]) => Object.fromEntries(rows.map((r) => [keyOf(r), r.spotsPerDay === null ? '' : String(r.spotsPerDay)]));

/** Nombre de passages vendables par jour sur chaque chaîne et tranche. Vide : illimité. */
export function CapacitiesPanel({ onNotice, onError }: {
  onNotice: (message: string) => void;
  onError: (message: string | null) => void;
}) {
  const [rows, setRows] = useState<CapacityDto[] | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    availabilityApi.capacities()
      .then(({ data }) => { setRows(data); setDrafts(toDrafts(data)); })
      .catch((err) => { setRows([]); onError(errorMessage(err, 'Capacités indisponibles.')); });
  }, [onError]);

  const save = async (event: FormEvent, row: CapacityDto) => {
    event.preventDefault();
    const text = drafts[keyOf(row)].trim();
    const spots = text === '' ? null : Number(text);
    const name = `${row.channel} · ${row.daypartLabel}`;
    if (spots === null && !(await confirmAction({ title: 'Retirer la limite', message: `Voulez-vous vraiment retirer la capacité de ${name} ? Ce créneau deviendra illimité.`, confirmLabel: 'Retirer' }))) return;
    setBusy(keyOf(row));
    onError(null);
    try {
      const { data } = await availabilityApi.setCapacity(row.channel, row.daypart, spots);
      setRows(data);
      setDrafts((current) => ({ ...current, [keyOf(row)]: text }));
      onNotice(spots === null ? `${name} : illimité.` : `${name} : ${spots} passage(s) par jour.`);
    } catch (err) {
      onError(errorMessage(err, 'Enregistrement impossible.'));
    } finally {
      setBusy(null);
    }
  };

  if (!rows) return <Loading />;
  return (
    <section className="surface-card p-5">
      <h2 className="text-lg font-semibold text-slate-900">Capacités des créneaux</h2>
      <p className="mt-1 text-sm text-slate-500">
        Passages vendables par jour. Laissez vide pour un créneau illimité (digital, par exemple). Quand une capacité est fixée,
        les lignes de devis de ce créneau doivent avoir une période de diffusion.
      </p>
      <ul className="mt-4 divide-y divide-slate-100">
        {rows.map((row) => {
          const value = drafts[keyOf(row)] ?? '';
          const changed = value !== (row.spotsPerDay === null ? '' : String(row.spotsPerDay));
          return (
            <li key={keyOf(row)}>
              <form onSubmit={(event) => void save(event, row)} className="flex flex-wrap items-center gap-3 py-2.5">
                <span className="min-w-[220px] flex-1 text-sm">
                  <span className="font-semibold text-slate-800">{row.channel}</span>
                  <span className="ml-2 text-slate-500">{row.daypartLabel}</span>
                </span>
                <input type="number" min={1} max={10000} step={1} value={value} placeholder="Illimité"
                  aria-label={`Capacité ${row.channel} ${row.daypartLabel}`}
                  onChange={(e) => setDrafts({ ...drafts, [keyOf(row)]: e.target.value })} className="form-control !w-32 text-right" />
                <span className="text-xs text-slate-500">passages / jour</span>
                <button type="submit" className="btn-primary !py-1.5 text-xs" disabled={!changed || busy !== null}>
                  {busy === keyOf(row) ? 'Enregistrement…' : 'Enregistrer'}
                </button>
              </form>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
