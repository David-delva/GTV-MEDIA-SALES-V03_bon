import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { Alert, Badge, Empty, InvoiceStatusBadge, Loading, PaymentStatusBadge, PdfLink } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { INVOICE_COLUMNS, PAYMENT_COLUMNS } from '../utils/exportColumns';
import { invoicesApi, paymentsApi } from '../services/salesApi';
import type { InvoiceDto, PaymentDto } from '../services/salesApi';
import { errorMessage, fcfa, fdate, fdateAt, fdatetime } from '../utils/salesFormat';
import { NewCreditNoteDialog } from '../components/sales/NewCreditNoteDialog';
import { useAuthStore } from '../store/authStore';

const FILTERS = [
  ['all', 'Toutes'],
  ['unpaid', 'À encaisser'],
  ['overdue', 'En retard'],
  ['paid', 'Payées'],
  ['credit', 'Avoirs'],
] as const;

type Filter = (typeof FILTERS)[number][0];

export function InvoicesPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') === 'payments' ? 'payments' : 'invoices';
  const filter = (params.get('filter') as Filter) || 'all';
  const [invoices, setInvoices] = useState<InvoiceDto[]>([]);
  const [payments, setPayments] = useState<PaymentDto[]>([]);
  const moreInvoices = useShowMore(invoices);
  const morePayments = useShowMore(payments);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [creditOpen, setCreditOpen] = useState(false);
  const navigate = useNavigate();
  const isAdmin = useAuthStore((s) => s.user?.role === 'ADMIN');

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      if (tab === 'payments') {
        setPayments((await paymentsApi.list()).data);
      } else {
        const { data } = await invoicesApi.list({
          q: search.trim() || undefined,
          unpaid: filter === 'unpaid',
          overdue: filter === 'overdue',
          status: filter === 'paid' ? 'PAID' : undefined,
          kind: filter === 'credit' ? 'CREDIT_NOTE' : filter === 'paid' ? 'INVOICE' : undefined,
        });
        setInvoices(data);
      }
    } catch (err) {
      setError(errorMessage(err, 'Chargement impossible.'));
    } finally {
      setLoading(false);
    }
  }, [tab, filter, search]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 250);
    return () => window.clearTimeout(timer);
  }, [load]);
  useAutoRefresh(() => void load(true), 3000);

  const totalDue = invoices.filter((i) => i.kind === 'INVOICE').reduce((s, i) => s + i.balanceDue, 0);
  const setTab = (value: string) => setParams(value === 'payments' ? { tab: 'payments' } : {});
  const confirmPayment = async (payment: PaymentDto) => {
    try {
      const { data } = await paymentsApi.confirm(payment.id);
      setPayments((current) => current.map((p) => (p.id === data.id ? data : p)));
      setError(null);
    } catch (err) {
      setError(errorMessage(err, 'Validation impossible.'));
    }
  };

  return (
    <AppShell eyebrow="Vente" title="Factures et encaissements">
      <main className="mx-auto max-w-6xl px-5 py-7 lg:px-8">
        <div className="mb-5 flex gap-1 border-b border-slate-200" role="tablist">
          {[['invoices', 'Factures et avoirs'], ['payments', 'Paiements']].map(([value, label]) => (
            <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)}
              className={`-mb-px border-b-2 px-4 py-2.5 text-sm font-semibold ${tab === value ? 'border-brand-600 text-brand-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
              {label}
            </button>
          ))}
        </div>

        {tab === 'invoices' && (
          <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center">
            <div className="flex flex-wrap gap-1.5">
              {FILTERS.map(([value, label]) => (
                <button key={value} type="button" onClick={() => setParams(value === 'all' ? {} : { filter: value })}
                  className={`rounded-full px-3 py-1.5 text-xs font-semibold ${filter === value ? 'bg-brand-600 text-white' : 'bg-white text-slate-600 ring-1 ring-slate-200 hover:ring-slate-300'}`}>
                  {label}
                </button>
              ))}
            </div>
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Rechercher une facture"
              placeholder="Référence, client, devis…" className="form-control lg:ml-auto lg:max-w-xs" />
          </div>
        )}

        {tab === 'invoices' && filter === 'credit' && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
            <p className="min-w-0 flex-1 text-sm text-slate-600">Un avoir annule entièrement une facture émise par erreur. Il est définitif et envoyé au client.{isAdmin ? '' : ' Seul un administrateur peut en émettre.'}</p>
            {isAdmin && <button type="button" className="btn-primary" onClick={() => setCreditOpen(true)}>+ Nouvel avoir</button>}
          </div>
        )}

        <div className="mb-3">
          {tab === 'payments'
            ? <ExportButtons title="Paiements reçus" columns={PAYMENT_COLUMNS} rows={payments} />
            : <ExportButtons title="Factures et avoirs" columns={INVOICE_COLUMNS} rows={invoices} />}
        </div>

        {error && <div className="mb-4"><Alert>{error}</Alert></div>}

        {loading ? <Loading /> : tab === 'invoices' ? (
          invoices.length === 0 ? (filter === 'credit'
            ? <Empty title="Aucun avoir émis" hint="Les avoirs apparaîtront ici avec la facture annulée et le motif." />
            : <Empty title="Aucune facture" hint="Une facture s'émet depuis un devis accepté." />) : (
            <>
              {(filter === 'unpaid' || filter === 'overdue') && (
                <p className="mb-3 text-sm text-slate-600">Reste à encaisser sur cette sélection : <strong className="tabular-nums">{fcfa(totalDue)}</strong></p>
              )}
              <div className="surface-card overflow-x-auto">
                <table className="w-full min-w-[1040px] text-sm">
                  <thead className="bg-slate-50 text-left text-2xs font-semibold uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Pièce</th>
                      <th className="px-4 py-3">Client</th>
                      <th className="px-4 py-3">Émise le</th>
                      <th className="px-4 py-3">Échéance</th>
                      <th className="px-4 py-3 text-right">Total HT</th>
                      <th className="px-4 py-3 text-right">TVA</th>
                      <th className="px-4 py-3 text-right">Total TTC</th>
                      <th className="px-4 py-3 text-right">Reste dû</th>
                      <th className="px-4 py-3">Statut</th>
                      <th className="px-4 py-3" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {moreInvoices.visible.map((inv) => (
                      <tr key={inv.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3">
                          <Link to={`/factures/${inv.id}`} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{inv.reference}</Link>
                          {inv.kind === 'CREDIT_NOTE' && (
                            <div className="max-w-[260px] text-2xs text-slate-400">Avoir sur {inv.originalInvoiceReference}{inv.notes ? <span className="block break-words">{inv.notes}</span> : null}</div>
                          )}
                        </td>
                        <td className="px-4 py-3 font-semibold text-slate-700">{inv.clientName}</td>
                        <td className="px-4 py-3 text-slate-500">{fdateAt(inv.issueDate, inv.createdAt)}</td>
                        <td className="px-4 py-3 text-slate-500">{inv.kind === 'INVOICE' ? fdate(inv.dueDate) : '—'}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-slate-600">{fcfa(inv.totalHt, inv.currency)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-slate-600">{fcfa(inv.totalTva, inv.currency)}<div className="text-2xs text-slate-400">{inv.tvaRate} %</div></td>
                        <td className="px-4 py-3 text-right tabular-nums">{fcfa(inv.totalTtc, inv.currency)}</td>
                        <td className="px-4 py-3 text-right font-semibold tabular-nums">{inv.kind === 'INVOICE' ? fcfa(inv.balanceDue, inv.currency) : '—'}</td>
                        <td className="px-4 py-3">
                          {inv.kind === 'CREDIT_NOTE' ? <Badge label="Avoir" tone="violet" /> : <InvoiceStatusBadge status={inv.status} overdueDays={inv.daysOverdue} />}
                        </td>
                        <td className="px-4 py-3 text-right"><PdfLink href={invoicesApi.pdfUrl(inv.id)} /></td>
                      </tr>
                    ))}
                    <ShowMore more={moreInvoices} colSpan={9} />
                  </tbody>
                </table>
              </div>
            </>
          )
        ) : payments.length === 0 ? <Empty title="Aucun paiement enregistré" /> : (
          <div className="surface-card overflow-x-auto">
            <table className="w-full min-w-[760px] text-sm">
              <thead className="bg-slate-50 text-left text-2xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Reçu</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Client</th>
                  <th className="px-4 py-3">Facture</th>
                  <th className="px-4 py-3">Mode</th>
                  <th className="px-4 py-3 text-right">Montant</th>
                  <th className="px-4 py-3">Statut</th>
                  <th className="px-4 py-3" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {morePayments.visible.map((p) => (
                  <tr key={p.id} className={p.status === 'CANCELLED' ? 'text-slate-400 line-through decoration-slate-300' : ''}>
                    <td className="px-4 py-3 font-mono text-xs font-semibold">{p.reference}</td>
                    <td className="px-4 py-3">
                      {fdate(p.paidOn)}
                      <div className="text-2xs text-slate-400">
                        Déclaré le {fdatetime(p.createdAt)}
                        {p.validatedAt ? ` · validé le ${fdatetime(p.validatedAt)}` : ''}
                      </div>
                      {p.cancelledAt && <div className="text-2xs text-slate-400">Annulé le {fdatetime(p.cancelledAt)}</div>}
                    </td>
                    <td className="px-4 py-3 font-semibold">{p.clientName}</td>
                    <td className="px-4 py-3"><Link to={`/factures/${p.invoiceId}`} className="text-brand-600 hover:underline">{p.invoiceReference}</Link></td>
                    <td className="px-4 py-3">{p.methodLabel}{p.transactionRef ? ` · ${p.transactionRef}` : ''}</td>
                    <td className="px-4 py-3 text-right font-semibold tabular-nums">{fcfa(p.amount)}</td>
                    <td className="px-4 py-3"><PaymentStatusBadge status={p.status} cancelledAt={p.cancelledAt} /></td>
                    <td className="px-4 py-3 text-right no-underline">
                      <div className="flex items-center justify-end gap-2">
                        {isAdmin && p.status === 'PENDING' && (
                          <button type="button" className="btn-primary !py-1.5 text-xs" onClick={() => void confirmPayment(p)}>Valider</button>
                        )}
                        {p.status === 'CONFIRMED' ? <PdfLink href={paymentsApi.receiptUrl(p.id)} label="Reçu" /> : null}
                      </div>
                    </td>
                  </tr>
                ))}
                <ShowMore more={morePayments} colSpan={8} />
              </tbody>
            </table>
          </div>
        )}
        {creditOpen && <NewCreditNoteDialog onClose={() => setCreditOpen(false)} onCreated={(id) => navigate(`/factures/${id}`)} />}
      </main>
    </AppShell>
  );
}
