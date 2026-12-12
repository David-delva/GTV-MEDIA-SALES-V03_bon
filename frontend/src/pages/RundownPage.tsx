import React, { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { PlanningSwitch, availabilityHref, dateParam } from '../components/planning/PlanningLinks';
import { Alert, Badge, Empty, Loading } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { rundownApi } from '../services/salesApi';
import type { RundownDto, RundownSpotDto } from '../services/salesApi';
import { errorMessage, fdate, todayIso } from '../utils/salesFormat';

function shift(iso: string, days: number): string {
  const date = new Date(`${iso}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

interface Row { channel: string; time: string; slot: string; spot: RundownSpotDto }

const who = (spot: RundownSpotDto) => spot.clientName ?? 'Réservé (autre commercial)';

function Spot({ spot }: { spot: RundownSpotDto }) {
  const [open, setOpen] = useState(false);
  const period = spot.startDate ? `${fdate(spot.startDate)}${spot.endDate && spot.endDate !== spot.startDate ? ` → ${fdate(spot.endDate)}` : ''}` : null;
  return (
    <li className="py-2 text-sm">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="min-w-[180px] flex-1">
          <span className="block font-semibold text-slate-800">{who(spot)}</span>
          <span className="block text-xs text-slate-600">
            {spot.subject ? <>Parle de : <strong className="font-semibold text-slate-700">{spot.subject}</strong></> : 'Sujet non communiqué'}
          </span>
        </span>
        <span className="text-xs font-semibold tabular-nums text-slate-600">
          {spot.spots} passage(s){spot.durationS ? ` × ${spot.durationS} s` : ''}
        </span>
        {!spot.firm && <Badge label="Option" tone="amber" />}
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
          className="text-xs font-semibold text-brand-600 hover:underline">{open ? 'Masquer' : 'Détails'}</button>
      </div>
      {open && (
        <dl className="mt-2 grid gap-x-6 gap-y-1 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600 sm:grid-cols-2">
          <div><dt className="inline font-semibold">Client : </dt><dd className="inline">{who(spot)}</dd></div>
          <div><dt className="inline font-semibold">Sujet : </dt><dd className="inline">{spot.subject ?? '—'}</dd></div>
          {spot.objective && <div className="sm:col-span-2"><dt className="inline font-semibold">Objectif de la campagne : </dt><dd className="inline">{spot.objective}</dd></div>}
          <div><dt className="inline font-semibold">Spot : </dt><dd className="inline">{spot.formatLabel}</dd></div>
          {period && <div><dt className="inline font-semibold">Période de diffusion : </dt><dd className="inline">{period}</dd></div>}
          <div><dt className="inline font-semibold">Commande : </dt><dd className="inline">
            {spot.quoteId ? <Link to={`/devis/${spot.quoteId}`} className="text-brand-600 hover:underline">{spot.reference}</Link> : '—'}
          </dd></div>
          <div><dt className="inline font-semibold">Statut : </dt><dd className="inline">{spot.firm ? 'Ferme (accepté)' : 'Option (non confirmé)'}</dd></div>
        </dl>
      )}
    </li>
  );
}

function Spots({ spots }: { spots: RundownSpotDto[] }) {
  const more = useShowMore(spots);
  return (
    <>
      <ul className="divide-y divide-slate-100">
        {more.visible.map((spot, index) => <Spot key={index} spot={spot} />)}
      </ul>
      <ShowMore more={more} />
    </>
  );
}

/** Conducteur de diffusion : ce que la régie doit passer un jour donné. */
export function RundownPage() {
  const [params, setParams] = useSearchParams();
  const [day, setDay] = useState(() => dateParam(params.get('jour')));
  const [options, setOptions] = useState(false);
  const [hideEmpty, setHideEmpty] = useState(false);
  const [channel, setChannel] = useState(() => params.get('chaine') ?? '');
  const [allUnscheduled, setAllUnscheduled] = useState(false);
  const [data, setData] = useState<RundownDto | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    setData(null);
    try {
      setData((await rundownApi.day(day, options)).data);
    } catch (err) {
      setError(errorMessage(err, 'Conducteur indisponible.'));
    }
  }, [day, options]);

  useEffect(() => { void load(); }, [load]);
  // Date et chaîne gardées dans l'URL : retour direct vers les disponibilités du même jour.
  useEffect(() => {
    setParams({ jour: day, ...(channel ? { chaine: channel } : {}) }, { replace: true });
  }, [day, channel, setParams]);

  const all = data?.channels ?? [];
  const channels = all
    .filter((c) => !channel || c.channel === channel)
    .map((c) => ({ ...c, breaks: c.breaks.filter((b) => !hideEmpty || b.spots.length > 0) }))
    .filter((c) => c.breaks.length > 0 || c.unslotted.length > 0);
  const rows: Row[] = channels.flatMap((c) => [
    ...c.breaks.flatMap((b) => b.spots.map((spot) => ({ channel: c.channel, time: b.airTime, slot: b.label, spot }))),
    ...c.unslotted.flatMap((g) => g.spots.map((spot) => ({ channel: c.channel, time: '', slot: `${g.daypartLabel} (à placer)`, spot }))),
  ]);

  return (
    <AppShell eyebrow="Régie" title="Conducteur de diffusion">
      <main className="mx-auto max-w-5xl space-y-5 px-5 py-7 lg:px-8">
        <p className="text-sm text-slate-500">
          Les spots à passer le <strong>{fdate(day)}</strong>, écran par écran. Seules les commandes acceptées y figurent, sauf si vous incluez les options.
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary" onClick={() => setDay(shift(day, -1))}>← Veille</button>
          <input type="date" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} className="form-control !w-44" aria-label="Jour du conducteur" />
          <button type="button" className="btn-secondary" onClick={() => setDay(shift(day, 1))}>Lendemain →</button>
          <button type="button" className="text-sm font-semibold text-brand-600 hover:underline" onClick={() => setDay(todayIso())}>Aujourd’hui</button>
          <span className="ml-auto" />
          <PlanningSwitch current="rundown" day={day} channel={channel} />
          <ExportButtons title={`Conducteur du ${fdate(day).replace(/\//g, '-')}`} rows={rows} columns={[
            ['Date', () => fdate(day)], ['Chaîne', (r) => r.channel], ['Heure', (r) => r.time], ['Écran / tranche', (r) => r.slot],
            ['Client', (r) => who(r.spot)], ['Sujet', (r) => r.spot.subject ?? ''], ['Spot', (r) => r.spot.formatLabel], ['Durée (s)', (r) => r.spot.durationS ?? ''],
            ['Passages', (r) => r.spot.spots], ['Devis', (r) => r.spot.reference ?? ''], ['Statut', (r) => (r.spot.firm ? 'Ferme' : 'Option')],
          ]} />
        </div>

        <div className="flex flex-wrap items-center gap-4 text-sm font-semibold text-slate-600">
          <select value={channel} onChange={(e) => setChannel(e.target.value)} className="form-control !w-52" aria-label="Chaîne">
            <option value="">Toutes les chaînes</option>
            {all.map((c) => <option key={c.channel} value={c.channel}>{c.channel}</option>)}
          </select>
          <label className="flex items-center gap-2"><input type="checkbox" checked={options} onChange={(e) => setOptions(e.target.checked)} />Inclure les options</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={hideEmpty} onChange={(e) => setHideEmpty(e.target.checked)} />Masquer les écrans vides</label>
        </div>

        {error && <Alert>{error}</Alert>}

        {data && data.unscheduled.length > 0 && (
          <Alert kind="info">
            {data.unscheduled.length} commande(s) sans dates de diffusion, absente(s) du conducteur. Ouvrez-les pour les programmer :{' '}
            {data.unscheduled.slice(0, allUnscheduled ? undefined : 5).map((u, index) => (
              <React.Fragment key={u.quoteId}>
                {index > 0 && ', '}
                <Link to={`/devis/${u.quoteId}`} className="font-semibold underline">{u.reference}{u.clientName ? ` (${u.clientName})` : ''}</Link>
              </React.Fragment>
            ))}
            {data.unscheduled.length > 5 && (
              <button type="button" className="ml-2 font-semibold underline" onClick={() => setAllUnscheduled(!allUnscheduled)}>
                {allUnscheduled ? 'Réduire' : `et ${data.unscheduled.length - 5} autre(s)`}
              </button>
            )}
          </Alert>
        )}

        {!data ? (!error && <Loading />) : channels.length === 0 ? (
          <Empty title="Rien à diffuser ce jour-là." />
        ) : channels.map((c) => (
          <section key={c.channel} className="surface-card p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-lg font-semibold text-slate-900">{c.channel}</h2>
              <Link to={availabilityHref(day, c.channel)} className="text-xs font-semibold text-brand-600 hover:underline">
                Places libres de cette chaîne →
              </Link>
            </div>
            <div className="mt-3 space-y-3">
              {c.breaks.map((b) => (
                <div key={b.id} className="rounded-xl border border-slate-200 px-4 py-3">
                  <div className="flex flex-wrap items-baseline gap-3">
                    <span className="font-mono text-base font-semibold text-brand-600">{b.airTime}</span>
                    <span className="flex-1 text-sm font-semibold text-slate-800">{b.label}</span>
                    <span className={`text-xs font-semibold tabular-nums ${b.usedS > b.durationS ? 'text-red-600' : 'text-slate-500'}`}>{b.usedS} s sur {b.durationS} s</span>
                  </div>
                  {b.spots.length > 0 ? <Spots spots={b.spots} /> : <p className="mt-1 text-xs text-slate-400">Aucun spot.</p>}
                </div>
              ))}
              {c.unslotted.map((group) => (
                <div key={group.daypart ?? 'none'} className="rounded-xl border border-dashed border-slate-300 px-4 py-3">
                  <p className="text-sm font-semibold text-slate-800">{group.daypartLabel} · sans horaire précis <span className="font-normal text-slate-500">(à placer par la régie)</span></p>
                  <Spots spots={group.spots} />
                </div>
              ))}
            </div>
          </section>
        ))}
      </main>
    </AppShell>
  );
}
