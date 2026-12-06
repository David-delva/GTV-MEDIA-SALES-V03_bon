import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { Modal } from '../components/ui/Modal';
import { Alert, Badge, Empty, Loading } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { availabilityApi } from '../services/salesApi';
import type { AvailabilityDto, SlotCellDto, SlotDetailDto, SlotRowDto } from '../services/salesApi';
import { useAuthStore } from '../store/authStore';
import { errorMessage, fdate, todayIso } from '../utils/salesFormat';

const SPAN = 14;
const DAYPART_ORDER = ['DAY', 'PRIME', 'NUIT', 'WEEKEND'];
const rank = (daypart: string) => (DAYPART_ORDER.indexOf(daypart) + 1) || DAYPART_ORDER.length + 1;

function shift(iso: string, days: number): string {
  const date = new Date(`${iso}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

const dayHeader = (iso: string) =>
  new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(`${iso}T12:00:00Z`));

type Status = 'free' | 'almost' | 'full' | 'closed';

const STATUSES: Array<{ id: Status; label: string; chip: string; cell: string }> = [
  { id: 'free', label: 'Des places libres', chip: 'bg-emerald-50 text-emerald-800', cell: 'bg-emerald-50 text-emerald-800 hover:bg-emerald-100' },
  { id: 'almost', label: 'Presque complet (80 % ou plus)', chip: 'bg-amber-100 text-amber-800', cell: 'bg-amber-100 text-amber-800 hover:bg-amber-200' },
  { id: 'full', label: 'Complet', chip: 'bg-red-100 text-red-800', cell: 'bg-red-100 text-red-800 hover:bg-red-200' },
  { id: 'closed', label: 'Pas de diffusion', chip: 'bg-slate-100 text-slate-500', cell: 'bg-slate-100 text-slate-400' },
];

function statusOf(slot: SlotRowDto, cell: SlotCellDto): Status {
  if (cell.closed) return 'closed';
  const used = cell.optioned + cell.booked;
  if (used >= slot.capacity) return 'full';
  return used >= slot.capacity * 0.8 ? 'almost' : 'free';
}

const look = (status: Status) => STATUSES.find((s) => s.id === status)!;

/** Occupation des créneaux, jour par jour. */
export function AvailabilityPage() {
  const isAdmin = useAuthStore((s) => s.user?.role) === 'ADMIN';
  const [start, setStart] = useState(todayIso());
  const [data, setData] = useState<AvailabilityDto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<{ slot: SlotRowDto; cell: SlotCellDto } | null>(null);
  const [detail, setDetail] = useState<SlotDetailDto[] | null>(null);
  const [daypart, setDaypart] = useState('');
  const [channel, setChannel] = useState('');
  const [status, setStatus] = useState<Status | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setData((await availabilityApi.calendar(start, SPAN)).data);
    } catch (err) {
      setError(errorMessage(err, 'Disponibilités indisponibles.'));
    }
  }, [start]);

  useEffect(() => { void load(); }, [load]);

  const show = async (slot: SlotRowDto, cell: SlotCellDto) => {
    setOpen({ slot, cell });
    setDetail(null);
    try {
      setDetail((await availabilityApi.detail(slot.channel, slot.daypart, cell.date)).data);
    } catch (err) {
      setOpen(null);
      setError(errorMessage(err, 'Détail indisponible.'));
    }
  };

  const all = data?.slots ?? [];
  const channels = [...new Set(all.map((s) => s.channel))];
  const dayparts = [...new Map(all.map((s) => [s.daypart, s.daypartLabel]))].sort(([a], [b]) => rank(a) - rank(b));
  const chosen = all
    .filter((s) => (!daypart || s.daypart === daypart) && (!channel || s.channel === channel))
    .sort((a, b) => a.channel.localeCompare(b.channel, 'fr') || rank(a.daypart) - rank(b.daypart));
  const cells = chosen.flatMap((slot) => slot.cells.map((cell) => ({ slot, cell, status: statusOf(slot, cell) })));
  const matches = cells.filter((c) => (status ? c.status === status : c.status !== 'closed'));
  // Recherche par état : seules restent les lignes et les journées qui contiennent cet état.
  const slots = status ? chosen.filter((slot) => matches.some((m) => m.slot === slot)) : chosen;
  const dates = (data?.dates ?? []).filter((d) => !status || matches.some((m) => m.cell.date === d));
  const rows = matches.map(({ slot, cell }) => ({ slot, cell }));

  return (
    <AppShell eyebrow="Réservation des créneaux" title="Disponibilités">
      <main className="mx-auto max-w-[1440px] space-y-4 px-5 py-7 lg:px-8">
        <p className="text-sm text-slate-500">
          Chaque case indique les <strong>passages encore libres</strong>. Un devis envoyé retient ses places (option) jusqu’à sa date de validité ;
          accepté, il les réserve fermement. Refusé, expiré ou supprimé, il les rend.
          {isAdmin && <> Les capacités se règlent dans <Link to="/admin" className="font-bold text-[#0055B8] hover:underline">Administration › Capacités</Link>.</>}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary" onClick={() => setStart(shift(start, -SPAN))}>← Précédent</button>
          <input type="date" aria-label="Premier jour affiché" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} className="form-control !w-44" />
          <button type="button" className="btn-secondary" onClick={() => setStart(shift(start, SPAN))}>Suivant →</button>
          <button type="button" className="text-sm font-bold text-[#0055B8] hover:underline" onClick={() => setStart(todayIso())}>Aujourd’hui</button>
          <span className="ml-auto" />
          <ExportButtons title="Disponibilités" rows={rows} columns={[
            ['Date', (r) => fdate(r.cell.date)], ['Chaîne', (r) => r.slot.channel], ['Tranche', (r) => r.slot.daypartLabel],
            ['Capacité', (r) => r.slot.capacity], ['En option', (r) => r.cell.optioned], ['Réservés', (r) => r.cell.booked],
            ['Libres', (r) => Math.max(0, r.slot.capacity - r.cell.optioned - r.cell.booked)],
          ]} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold text-slate-600">Tranche horaire</span>
          <div role="group" aria-label="Tranche horaire" className="flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1 text-sm font-semibold">
            {[['', 'Toutes'] as const, ...dayparts].map(([key, label]) => (
              <button key={key} type="button" aria-pressed={daypart === key} onClick={() => setDaypart(key)}
                className={`rounded-md px-3 py-1.5 transition ${daypart === key ? 'bg-white text-[#0055B8] shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>
                {label}
              </button>
            ))}
          </div>
          <select aria-label="Chaîne" value={channel} onChange={(e) => setChannel(e.target.value)} className="form-control !w-52">
            <option value="">Toutes les chaînes</option>
            {channels.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
        <div role="group" aria-label="Rechercher par état" className="flex flex-wrap items-center gap-2 text-xs">
          {STATUSES.map((item) => (
            <button key={item.id} type="button" aria-pressed={status === item.id}
              onClick={() => setStatus(status === item.id ? null : item.id)}
              className={`rounded px-2.5 py-1.5 font-semibold transition ${item.chip} ${status === item.id ? 'ring-2 ring-[#0055B8]' : status ? 'opacity-50 hover:opacity-100' : 'hover:ring-1 hover:ring-slate-300'}`}>
              {item.label} · {cells.filter((c) => c.status === item.id).length}
            </button>
          ))}
          {status && <button type="button" className="font-bold text-[#0055B8] hover:underline" onClick={() => setStatus(null)}>Tout afficher</button>}
        </div>
        {error && <Alert>{error}</Alert>}
        {!data ? (!error && <Loading />) : data.slots.length === 0 ? (
          <Empty title="Aucune capacité définie" hint="Sans capacité, tous les créneaux sont illimités. Un administrateur les fixe dans Administration › Capacités." />
        ) : slots.length === 0 ? (
          <Empty title="Aucun créneau pour ce choix" hint="Cette chaîne n’a pas de capacité sur cette tranche : elle y est illimitée ou n’y diffuse pas." />
        ) : status && matches.length === 0 ? (
          <Empty title={`Aucun résultat : « ${look(status).label} »`} hint="Aucune case de cette période n’est dans cet état. Changez de dates ou cliquez sur « Tout afficher »." />
        ) : (
          <div className="surface-card overflow-x-auto">
            <table className={`border-collapse text-sm ${status ? 'w-auto' : 'w-full min-w-[1000px]'}`}>
              <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
                <tr>
                  <th className="sticky left-0 bg-slate-50 px-4 py-3 text-left">Chaîne · tranche</th>
                  {dates.map((d) => <th key={d} className="min-w-[72px] px-1 py-3 text-center">{dayHeader(d)}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {slots.map((slot) => (
                  <tr key={`${slot.channel}|${slot.daypart}`}>
                    <th className="sticky left-0 whitespace-nowrap bg-white px-4 py-2 text-left">
                      <span className="block font-bold text-slate-800">{slot.channel}</span>
                      <span className="text-xs font-normal text-slate-500">{slot.daypartLabel} · {slot.capacity} / jour</span>
                    </th>
                    {slot.cells.filter((cell) => dates.includes(cell.date)).map((cell) => {
                      const state = statusOf(slot, cell);
                      const free = Math.max(0, slot.capacity - cell.optioned - cell.booked);
                      return (
                        <td key={cell.date} className="p-1 text-center">
                          {status && state !== status ? <span className="block py-2 text-slate-300">·</span>
                            : cell.closed ? <span className={`block rounded py-2 ${look(state).cell}`}>—</span> : (
                              <button type="button" onClick={() => void show(slot, cell)}
                                aria-label={`${slot.channel} ${slot.daypartLabel} le ${fdate(cell.date)} : ${free} libre(s)`}
                                className={`block w-full rounded py-2 font-bold tabular-nums ${look(state).cell}`}>
                                {free}
                              </button>
                            )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {open && (
          <Modal title={`${open.slot.channel} · ${open.slot.daypartLabel}`} eyebrow={fdate(open.cell.date)}
            description={`${open.cell.booked} réservé(s), ${open.cell.optioned} en option, sur ${open.slot.capacity} passage(s).`}
            onClose={() => setOpen(null)}>
            {!detail ? <Loading /> : detail.length === 0 ? <p className="text-sm text-slate-500">Aucune réservation ce jour-là.</p> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {detail.map((row, index) => (
                  <li key={row.quoteId ?? `autre-${index}`} className="flex flex-wrap items-center gap-3 py-2.5">
                    {row.quoteId ? (
                      <span>
                        <Link to={`/devis/${row.quoteId}`} className="font-mono text-xs font-bold text-[#0055B8] hover:underline">{row.reference}</Link>
                        <span className="ml-2 font-semibold text-slate-800">{row.clientName}</span>
                      </span>
                    ) : <span className="text-slate-500">Dossier d’un autre commercial</span>}
                    <span className="ml-auto tabular-nums">{row.spots} passage(s)</span>
                    <Badge label={row.firm ? 'Réservé' : 'Option'} tone={row.firm ? 'blue' : 'slate'} />
                  </li>
                ))}
              </ul>
            )}
          </Modal>
        )}
      </main>
    </AppShell>
  );
}
