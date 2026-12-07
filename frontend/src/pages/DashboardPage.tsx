import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { HBarList, KpiTile, SERIES } from '../components/charts/Charts';
import { DonutChart, FunnelChart, TrendChart } from '../components/charts/InteractiveCharts';
import { Alert, Loading, SectionTitle } from '../components/sales/SalesUi';
import { useAuthStore } from '../store/authStore';
import { dashboardApi } from '../services/salesApi';
import type { DashboardDto, DashboardPeriod, SalesGroup, SalesPoint } from '../services/salesApi';
import { errorMessage, fcfa, fdate, fdatetime, pct } from '../utils/salesFormat';

const PERIODS: Array<[DashboardPeriod, string]> = [['30d', '30 jours'], ['90d', '90 jours'], ['ytd', 'Depuis janvier'], ['12m', '12 mois']];
const MONTHS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];

const GROUPS: Array<[SalesGroup, string, string]> = [
  ['day', 'Jour', '30 derniers jours'],
  ['week', 'Semaine', '12 dernières semaines'],
  ['month', 'Mois', '12 derniers mois'],
  ['year', 'Année', '5 dernières années'],
];

function pointLabel(group: SalesGroup, start: string): string {
  const [year, month, day] = start.split('-').map(Number);
  if (group === 'year') return String(year);
  if (group === 'month') return `${MONTHS[month - 1]}${month === 1 ? ` ${String(year).slice(2)}` : ''}`;
  return `${day} ${MONTHS[month - 1]}`;
}

function Card({ title, children, action, className = '' }: { title: string; children: React.ReactNode; action?: React.ReactNode; className?: string }) {
  return (
    <section className={`surface-card p-5 ${className}`}>
      <SectionTitle action={action}>{title}</SectionTitle>
      {children}
    </section>
  );
}

export function DashboardPage() {
  const role = useAuthStore((s) => s.user?.role);
  const [period, setPeriod] = useState<DashboardPeriod>('12m');
  const [group, setGroup] = useState<SalesGroup>('month');
  const [ownerId, setOwnerId] = useState('');
  const [data, setData] = useState<DashboardDto | null>(null);
  const [sellers, setSellers] = useState<Array<{ userId: string; name: string }>>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    dashboardApi.get(period, ownerId || undefined, group)
      .then(({ data: d }) => {
        if (!alive) return;
        setData(d);
        if (!ownerId && d.byCommercial.length) setSellers(d.byCommercial.map(({ userId, name }) => ({ userId, name })));
      })
      .catch((err) => alive && setError(errorMessage(err, 'Tableau de bord indisponible.')))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [period, ownerId, group]);

  const [detail, setDetail] = useState(false);
  const k = data?.kpis;
  const overdue = useShowMore(data?.overdueInvoices ?? [], 5);
  const todo = useShowMore([
    ...(data?.expiringQuotes ?? []).map((row) => ({ kind: 'quote' as const, row })),
    ...(data?.upcomingFollowUps ?? []).map((row) => ({ kind: 'followUp' as const, row })),
  ], 5);
  const sellersMore = useShowMore(data?.byCommercial ?? []);
  const activity = useShowMore(data?.recentActivity ?? [], 5);
  const periodLabel = PERIODS.find(([key]) => key === period)?.[1] ?? '';

  return (
    <AppShell eyebrow={data?.scope.isPersonal ? 'Mes ventes' : 'Vue d’ensemble'} title="Tableau de bord">
      <main className="mx-auto max-w-7xl space-y-5 px-5 py-7 lg:px-8">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-lg bg-white p-1 ring-1 ring-slate-200" role="group" aria-label="Période">
            {PERIODS.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={period === key} onClick={() => setPeriod(key)}
                className={`rounded-md px-3 py-1.5 text-xs font-bold ${period === key ? 'bg-[#0055B8] text-white' : 'text-slate-600 hover:bg-slate-50'}`}>
                {label}
              </button>
            ))}
          </div>
          {role !== 'COMMERCIAL' && sellers.length > 0 && (
            <select value={ownerId} onChange={(e) => setOwnerId(e.target.value)} aria-label="Commercial" className="form-control !min-h-[38px] !w-auto !py-1.5 text-xs font-semibold">
              <option value="">Tous les commerciaux</option>
              {sellers.map((s) => <option key={s.userId} value={s.userId}>{s.name}</option>)}
            </select>
          )}
          {data && <span className="ml-auto text-xs text-slate-500">Du {fdate(data.period.start)} au {fdate(data.period.end)} · montants TTC</span>}
        </div>

        {error && <Alert>{error}</Alert>}
        {!data || !k ? (loading ? <Loading label="Calcul des indicateurs…" /> : null) : (
          <div className={`space-y-5 transition-opacity ${loading ? 'opacity-60' : ''}`}>
            {/* L'essentiel : 4 chiffres, ce qui demande une action, l'évolution et les meilleurs clients. */}
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <KpiTile label="Facturé net" value={fcfa(k.invoiced)} delta={k.invoicedDeltaPct} hint={`vs période précédente · HT ${fcfa(k.invoicedHt)}`} />
              <KpiTile label="Encaissé" value={fcfa(k.collected)} delta={k.collectedDeltaPct} hint={`reste à encaisser ${fcfa(k.outstanding)}`} />
              <KpiTile label="Impayés en retard" value={fcfa(k.overdueAmount)} hint={`${k.overdueCount} facture(s)`} tone={k.overdueCount > 0 ? 'alert' : 'default'} />
              <KpiTile label="Devis en attente" value={fcfa(k.pipelineValue)} hint={`${k.pipelineCount} devis · conversion ${pct(k.conversionRate)}`} />
            </div>

            {k.visitorRequestsPending > 0 && (
              <Alert kind="info">
                {k.visitorRequestsPending} demande(s) de visiteurs attendent d’être traitées. <Link to="/demandes-visiteurs" className="font-bold underline">Voir les demandes</Link>
              </Alert>
            )}

            <div className="grid gap-5 lg:grid-cols-3">
              <Card
                title="Évolution des ventes"
                className="lg:col-span-2"
                action={(
                  <div className="flex rounded-lg bg-slate-100 p-0.5" role="group" aria-label="Regrouper les ventes par">
                    {GROUPS.map(([key, label]) => (
                      <button key={key} type="button" aria-pressed={group === key} onClick={() => setGroup(key)}
                        className={`rounded-md px-2.5 py-1 text-xs font-bold ${group === key ? 'bg-white text-[#0055B8] shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>
                        {label}
                      </button>
                    ))}
                  </div>
                )}
              >
                <p className="-mt-2 mb-3 text-xs text-slate-500">
                  {GROUPS.find(([key]) => key === data.salesSeries.group)?.[2]} · cliquez sur la légende pour masquer une série, survolez pour le détail
                </p>
                <TrendChart
                  data={data.salesSeries.points.map((p: SalesPoint) => ({ ...p, key: p.start }))}
                  label={(p) => pointLabel(data.salesSeries.group, p.start)}
                  ariaLabel={`Ventes regroupées par ${GROUPS.find(([key]) => key === data.salesSeries.group)?.[1].toLowerCase()}`}
                  series={[
                    { key: 'invoiced', label: 'Facturé net', color: SERIES[0] },
                    { key: 'collected', label: 'Encaissé', color: SERIES[1] },
                    { key: 'won', label: 'Devis gagnés', color: SERIES[2] },
                  ]}
                />
              </Card>
              <Card title={`Meilleurs clients · ${periodLabel}`}>
                <HBarList items={data.topClients.slice(0, 5).map((c) => ({ label: c.name, value: c.amount }))} sub={(i) => `${data.topClients[i].count} fact.`} />
              </Card>
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <Card title="Factures en retard" action={<Link to="/factures?filter=overdue" className="text-xs font-bold text-[#0055B8] hover:underline">Toutes</Link>}>
                {data.overdueInvoices.length === 0 ? <p className="text-sm text-slate-500">Aucune facture en retard.</p> : (
                  <ul className="divide-y divide-slate-100">
                    {overdue.visible.map((i) => (
                      <li key={i.id} className="flex items-center gap-3 py-2 text-sm">
                        <Link to={`/factures/${i.id}`} className="font-mono text-xs font-bold text-[#0055B8] hover:underline">{i.reference}</Link>
                        <span className="min-w-0 flex-1 truncate text-slate-600">{i.clientName}</span>
                        <span className="text-xs font-bold text-red-700">{i.daysOverdue} j</span>
                        <span className="w-28 text-right font-semibold tabular-nums">{fcfa(i.balanceDue)}</span>
                      </li>
                    ))}
                  </ul>
                )}
                <ShowMore more={overdue} />
              </Card>
              <Card title="À faire cette semaine">
                {data.expiringQuotes.length === 0 && data.upcomingFollowUps.length === 0 ? (
                  <p className="text-sm text-slate-500">Rien d’urgent : aucun devis n’expire et aucune relance n’est due sous 7 jours.</p>
                ) : (
                  <ul className="divide-y divide-slate-100 text-sm">
                    {todo.visible.map((t) => t.kind === 'quote' ? (
                      <li key={`q-${t.row.id}`} className="flex items-center gap-3 py-2">
                        <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-800">Devis</span>
                        <Link to={`/devis/${t.row.id}`} className="min-w-0 flex-1 truncate hover:underline">{t.row.reference} · {t.row.clientName}</Link>
                        <span className="text-xs text-slate-500">expire le {fdate(t.row.validUntil)}</span>
                      </li>
                    ) : (
                      <li key={`f-${t.row.id}`} className="flex items-center gap-3 py-2">
                        <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${t.row.late ? 'bg-red-50 text-red-800' : 'bg-blue-50 text-blue-800'}`}>Relance</span>
                        <Link to={`/projects/${t.row.projectId}`} className="min-w-0 flex-1 truncate hover:underline">{t.row.note}</Link>
                        <span className={`text-xs ${t.row.late ? 'font-bold text-red-700' : 'text-slate-500'}`}>{t.row.late ? 'en retard · ' : ''}{fdate(t.row.dueDate)}</span>
                      </li>
                    ))}
                  </ul>
                )}
                <ShowMore more={todo} />
              </Card>
            </div>

            {data.byCommercial.length > 0 && (
              <Card title={`Performance par commercial · ${periodLabel}`}>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[620px] text-sm">
                    <thead className="text-left text-[11px] font-bold uppercase tracking-wide text-slate-400">
                      <tr><th className="py-2 pr-3">Commercial</th><th className="py-2 pr-3 text-right">Facturé</th><th className="py-2 pr-3 text-right">Encaissé</th><th className="py-2 pr-3 text-right">Devis gagnés</th><th className="py-2 pr-3 text-right">Conversion</th><th className="py-2 text-right">Commandes en cours</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {sellersMore.visible.map((c) => (
                        <tr key={c.userId}>
                          <td className="py-2 pr-3 font-semibold text-slate-800">{c.name}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{fcfa(c.invoiced)}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{fcfa(c.collected)}</td>
                          <td className="py-2 pr-3 text-right">{c.won}</td>
                          <td className="py-2 pr-3 text-right">{pct(c.conversionRate)}</td>
                          <td className="py-2 text-right">{c.openProjects}</td>
                        </tr>
                      ))}
                      <ShowMore more={sellersMore} colSpan={6} />
                    </tbody>
                  </table>
                </div>
              </Card>
            )}

            {/* Le reste des analyses est replié : disponible, mais hors du chemin. */}
            <div className="text-center">
              <button type="button" aria-expanded={detail} onClick={() => setDetail(!detail)}
                className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs font-bold text-slate-600 hover:border-[#0055B8] hover:text-[#0055B8]">
                {detail ? 'Masquer les analyses détaillées' : 'Voir les analyses détaillées'}
              </button>
            </div>

            {detail && (
              <div className="space-y-5">
                <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                  <KpiTile label="Reste à encaisser" value={fcfa(k.outstanding)} hint={k.avgCollectionDays !== null ? `délai moyen ${k.avgCollectionDays} j` : 'toutes factures ouvertes'} />
                  <KpiTile label="Taux d’encaissement" value={k.collectionRate !== null ? pct(k.collectionRate) : '—'} />
                  <KpiTile label="Devis envoyés" value={String(k.quotesSent)} hint={`${k.quotesAccepted} accepté(s) sur la période`} />
                  <KpiTile label="Panier moyen" value={fcfa(k.averageDeal)} hint={`${k.openProjects} commande(s) en cours`} />
                </div>
                <div className="grid gap-5 lg:grid-cols-3">
                  <Card title={`Tunnel de vente · ${periodLabel}`}><FunnelChart steps={data.pipelineFunnel} /></Card>
                  <Card title="Devis par statut">
                    <DonutChart items={data.quotesByStatus.map((q) => ({ label: q.label, value: q.count }))} format={(v) => String(v)} centerLabel="Devis" empty="Aucun devis sur la période." />
                  </Card>
                  <Card title="Modes de paiement">
                    <DonutChart items={data.paymentMethods.map((m) => ({ label: m.label, value: m.amount }))} centerLabel="Encaissé" empty="Aucun encaissement sur la période." />
                  </Card>
                </div>
                <div className="grid gap-5 lg:grid-cols-2">
                  <Card title="Ancienneté des créances">
                    <HBarList items={data.aging.map((a) => ({ label: a.label, value: a.amount }))} empty="Aucune facture à encaisser." />
                  </Card>
                  <Card title="Ventes par format (HT)">
                    <HBarList items={data.byFormat.map((f) => ({ label: f.label, value: f.amount }))} sub={(i) => `${data.byFormat[i].spots} passages`} />
                  </Card>
                </div>
                <div className="grid gap-5 lg:grid-cols-3">
                  <Card title="Commandes par étape">
                    <HBarList items={data.funnel.map((f) => ({ label: f.label, value: f.count }))} format={(v) => String(v)} empty="Aucune commande." />
                  </Card>
                  <Card title="Ventes par chaîne (HT)"><DonutChart items={data.byChannel.map((c) => ({ label: c.label, value: c.amount }))} centerLabel="HT" /></Card>
                  <Card title="Ventes par tranche horaire (HT)"><DonutChart items={data.byDaypart.map((c) => ({ label: c.label, value: c.amount }))} centerLabel="HT" /></Card>
                </div>
                <Card title="Activité récente">
                  {data.recentActivity.length === 0 ? <p className="text-sm text-slate-500">Aucune activité.</p> : (
                    <ul className="divide-y divide-slate-100 text-sm">
                      {activity.visible.map((a) => (
                        <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2">
                          <span className="font-semibold text-slate-800">{a.label}</span>
                          {a.reference && <span className="font-mono text-xs text-slate-500">{a.reference}</span>}
                          <span className="text-xs text-slate-500">par {a.userName}</span>
                          <span className="ml-auto text-xs text-slate-400">{fdatetime(a.occurredAt)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                  <ShowMore more={activity} />
                </Card>
              </div>
            )}
          </div>
        )}
      </main>
    </AppShell>
  );
}
