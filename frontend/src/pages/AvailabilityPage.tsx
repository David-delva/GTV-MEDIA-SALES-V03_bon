import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { PlanningSwitch, dateParam, rundownHref } from '../components/planning/PlanningLinks';
import { Modal } from '../components/ui/Modal';
import { Alert, Badge, Empty, Loading } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { availabilityApi } from '../services/salesApi';
import type { AvailabilityDto, BreakRowDto, SlotCellDto, SlotDetailDto, SlotRowDto } from '../services/salesApi';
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

function statusOf(capacity: number | null, cell: SlotCellDto): Status {
  if (cell.closed) return 'closed';
  const used = cell.optioned + cell.booked;
  if (capacity === null) return 'free';
  if (used >= capacity) return 'full';
  return used >= capacity * 0.8 ? 'almost' : 'free';
}

/** Ligne du tableau : une tranche (en passages) ou un de ses écrans horaires (en secondes). */
interface Row {
  key: string;
  slot: SlotRowDto;
  screen: BreakRowDto | null;
  capacity: number | null;
  cells: SlotCellDto[];
}

function tableRows(slot: SlotRowDto, expanded: boolean): Row[] {
  const key = `${slot.channel}|${slot.daypart}`;
  const own: Row = { key, slot, screen: null, capacity: slot.capacity, cells: slot.cells };
  return [own, ...(expanded ? slot.breaks.map((screen): Row => ({ key: screen.id, slot, screen, capacity: screen.durationS, cells: screen.cells })) : [])];
}

function freeText(row: Row, cell: SlotCellDto): string {
  if (row.capacity === null) {
    // Tranche sans limite : on montre ce qui est vendu (option + ferme) plutôt qu'un « ∞ » muet.
    const sold = cell.optioned + cell.booked;
    return sold > 0 ? `${sold} vendu${sold > 1 ? 's' : ''}` : '∞';
  }
  const free = Math.max(0, row.capacity - cell.optioned - cell.booked);
  return row.screen ? `${free} s` : String(free);
}

const rowName = (row: Row) => `${row.slot.channel} ${row.slot.daypartLabel}${row.screen ? ` ${row.screen.airTime}` : ''}`;

const look = (status: Status) => STATUSES.find((s) => s.id === status)!;

/** Occupation des créneaux, jour par jour. */
export function AvailabilityPage() {
  const isAdmin = useAuthStore((s) => s.user?.role) === 'ADMIN';
  const [params, setParams] = useSearchParams();
  const [start, setStart] = useState(() => dateParam(params.get('debut')));
  const [data, setData] = useState<AvailabilityDto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<{ row: Row; cell: SlotCellDto } | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [allTimes, setAllTimes] = useState(false);
  const [detail, setDetail] = useState<SlotDetailDto[] | null>(null);
  const [daypart, setDaypart] = useState('');
  const [channel, setChannel] = useState(() => params.get('chaine') ?? '');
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
  // Date et chaîne gardées dans l'URL : liens partageables et passage direct vers le conducteur.
  useEffect(() => {
    setParams({ debut: start, ...(channel ? { chaine: channel } : {}) }, { replace: true });
  }, [start, channel, setParams]);

  const show = async (row: Row, cell: SlotCellDto) => {
    setOpen({ row, cell });
    setDetail(null);
    try {
      setDetail((await availabilityApi.detail(row.slot.channel, row.slot.daypart, cell.date, row.screen?.id)).data);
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
  const isOpen = (slot: SlotRowDto) => allTimes || Boolean(expanded[`${slot.channel}|${slot.daypart}`]);
  const visible = chosen.flatMap((slot) => tableRows(slot, isOpen(slot)));
  const cells = visible.flatMap((row) => row.cells.map((cell) => ({ row, cell, status: statusOf(row.capacity, cell) })));
  const matches = cells.filter((c) => (status ? c.status === status : c.status !== 'closed'));
  // Recherche par état : seules restent les lignes et les journées qui contiennent cet état.
  const shown = status ? visible.filter((row) => matches.some((m) => m.row.key === row.key)) : visible;
  const dates = (data?.dates ?? []).filter((d) => !status || matches.some((m) => m.cell.date === d));
  const rows = matches;

  return (
    <AppShell eyebrow="Réservation des créneaux" title="Disponibilités">
      <main className="mx-auto max-w-[1440px] space-y-4 px-5 py-7 lg:px-8">
        <p className="text-sm text-slate-500">
          Chaque case indique ce qui reste <strong>libre</strong> : des passages par tranche, des secondes pour chaque horaire (écran publicitaire). Un devis envoyé retient ses places (option) jusqu’à sa date de validité ;
          accepté, il les réserve fermement. Refusé, expiré ou supprimé, il les rend.
          {isAdmin && <> Les capacités se règlent dans <Link to="/admin" className="font-semibold text-brand-600 hover:underline">Administration › Capacités</Link>.</>}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary" onClick={() => setStart(shift(start, -SPAN))}>← Précédent</button>
          <input type="date" aria-label="Premier jour affiché" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} className="form-control !w-44" />
          <button type="button" className="btn-secondary" onClick={() => setStart(shift(start, SPAN))}>Suivant →</button>
          <button type="button" className="text-sm font-semibold text-brand-600 hover:underline" onClick={() => setStart(todayIso())}>Aujourd’hui</button>
          <span className="ml-auto" />
          <PlanningSwitch current="availability" day={start} channel={channel} />
          <ExportButtons title="Disponibilités" rows={rows} columns={[
            ['Date', (r) => fdate(r.cell.date)], ['Chaîne', (r) => r.row.slot.channel], ['Tranche', (r) => r.row.slot.daypartLabel],
            ['Heure', (r) => r.row.screen?.airTime ?? ''], ['Écran', (r) => r.row.screen?.label ?? ''],
            ['Unité', (r) => (r.row.screen ? 'secondes' : 'passages')], ['Capacité', (r) => r.row.capacity ?? 'illimité'],
            ['En option', (r) => r.cell.optioned], ['Réservés', (r) => r.cell.booked],
            ['Libres', (r) => (r.row.capacity === null ? 'illimité' : Math.max(0, r.row.capacity - r.cell.optioned - r.cell.booked))],
          ]} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-slate-600">Tranche horaire</span>
          <div role="group" aria-label="Tranche horaire" className="flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1 text-sm font-semibold">
            {[['', 'Toutes'] as const, ...dayparts].map(([key, label]) => (
              <button key={key} type="button" aria-pressed={daypart === key} onClick={() => setDaypart(key)}
                className={`rounded-md px-3 py-1.5 transition ${daypart === key ? 'bg-white text-brand-600 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>
                {label}
              </button>
            ))}
          </div>
          <select aria-label="Chaîne" value={channel} onChange={(e) => setChannel(e.target.value)} className="form-control !w-52">
            <option value="">Toutes les chaînes</option>
            {channels.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <label className="flex items-center gap-2 text-sm font-semibold text-slate-600">
            <input type="checkbox" checked={allTimes} onChange={(e) => setAllTimes(e.target.checked)} />
            Afficher les horaires
          </label>
        </div>
        <div role="group" aria-label="Rechercher par état" className="flex flex-wrap items-center gap-2 text-xs">
          {STATUSES.map((item) => (
            <button key={item.id} type="button" aria-pressed={status === item.id}
              onClick={() => setStatus(status === item.id ? null : item.id)}
              className={`rounded px-2.5 py-1.5 font-semibold transition ${item.chip} ${status === item.id ? 'ring-2 ring-brand-600' : status ? 'opacity-50 hover:opacity-100' : 'hover:ring-1 hover:ring-slate-300'}`}>
              {item.label} · {cells.filter((c) => c.status === item.id).length}
            </button>
          ))}
          {status && <button type="button" className="font-semibold text-brand-600 hover:underline" onClick={() => setStatus(null)}>Tout afficher</button>}
        </div>
        {error && <Alert>{error}</Alert>}
        {!data ? (!error && <Loading />) : data.slots.length === 0 ? (
          <Empty title="Aucune capacité définie" hint="Sans capacité, tous les créneaux sont illimités. Un administrateur les fixe dans Administration › Capacités." />
        ) : chosen.length === 0 ? (
          <Empty title="Aucun créneau pour ce choix" hint="Cette chaîne n’a pas de capacité sur cette tranche : elle y est illimitée ou n’y diffuse pas." />
        ) : status && matches.length === 0 ? (
          <Empty title={`Aucun résultat : « ${look(status).label} »`} hint="Aucune case de cette période n’est dans cet état. Changez de dates ou cliquez sur « Tout afficher »." />
        ) : (
          <div className="surface-card overflow-x-auto">
            <table className={`border-collapse text-sm ${status ? 'w-auto' : 'w-full min-w-[1000px]'}`}>
              <thead className="bg-slate-50 text-2xs font-semibold uppercase text-slate-500">
                <tr>
                  <th className="sticky left-0 bg-slate-50 px-4 py-3 text-left">Chaîne · tranche</th>
                  {dates.map((d) => (
                    <th key={d} className="min-w-[72px] px-1 py-3 text-center">
                      <Link to={rundownHref(d, channel)} title={`Conducteur du ${fdate(d)}`} className="rounded px-1 hover:text-brand-600 hover:underline">
                        {dayHeader(d)}
                      </Link>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {shown.map((row) => (
                  <tr key={row.key} className={row.screen ? 'bg-slate-50/60' : ''}>
                    <th className={`sticky left-0 whitespace-nowrap py-2 pr-4 text-left ${row.screen ? 'bg-slate-50 pl-9' : 'bg-white pl-4'}`}>
                      {row.screen ? (
                        <>
                          <span className="block font-mono font-semibold text-brand-600">{row.screen.airTime}</span>
                          <span className="text-xs font-normal text-slate-500">{row.screen.label} · {row.screen.durationS} s{status ? ` · ${row.slot.channel}` : ''}</span>
                        </>
                      ) : (
                        <>
                          <span className="block font-semibold text-slate-800">{row.slot.channel}</span>
                          <span className="text-xs font-normal text-slate-500">{row.slot.daypartLabel} · {row.capacity === null ? 'illimité' : `${row.capacity} / jour`}</span>
                          {row.slot.breaks.length > 0 && !allTimes && (
                            <button type="button" aria-expanded={isOpen(row.slot)} onClick={() => setExpanded((c) => ({ ...c, [row.key]: !c[row.key] }))}
                              className="mt-0.5 block text-xs font-semibold text-brand-600 hover:underline">
                              {isOpen(row.slot) ? '▾ Masquer les horaires' : `▸ ${row.slot.breaks.length} horaire(s)`}
                            </button>
                          )}
                        </>
                      )}
                    </th>
                    {row.cells.filter((cell) => dates.includes(cell.date)).map((cell) => {
                      const state = statusOf(row.capacity, cell);
                      return (
                        <td key={cell.date} className="p-1 text-center">
                          {status && state !== status ? <span className="block py-2 text-slate-300">·</span>
                            : cell.closed ? <span className={`block rounded py-2 ${look(state).cell}`}>—</span> : (
                              <button type="button" onClick={() => void show(row, cell)}
                                aria-label={`${rowName(row)} le ${fdate(cell.date)} : ${row.capacity === null ? freeText(row, cell) : `${freeText(row, cell)} libre(s)`}`}
                                className={`block w-full whitespace-nowrap rounded py-2 font-semibold tabular-nums ${row.capacity === null && cell.optioned + cell.booked > 0 ? 'bg-brand-50 text-xs text-brand-700 hover:bg-brand-100' : look(state).cell}`}>
                                {freeText(row, cell)}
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
          <Modal title={`${open.row.slot.channel} · ${open.row.screen ? `${open.row.screen.airTime} ${open.row.screen.label}` : open.row.slot.daypartLabel}`} eyebrow={fdate(open.cell.date)}
            description={`${open.cell.booked} réservé(s), ${open.cell.optioned} en option${open.row.capacity === null ? '' : `, sur ${open.row.capacity}`} ${open.row.screen ? 'seconde(s)' : 'passage(s)'}.`}
            onClose={() => setOpen(null)}>
            <Link to={rundownHref(open.cell.date, open.row.slot.channel)} className="btn-secondary mb-4 !py-1.5 text-xs">
              Voir le conducteur de ce jour →
            </Link>
            {!detail ? <Loading /> : detail.length === 0 ? <p className="text-sm text-slate-500">Aucune réservation ce jour-là.</p> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {detail.map((row, index) => (
                  <li key={row.quoteId ?? `autre-${index}`} className="flex flex-wrap items-center gap-3 py-2.5">
                    {row.quoteId ? (
                      <span>
                        <Link to={`/devis/${row.quoteId}`} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{row.reference}</Link>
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
