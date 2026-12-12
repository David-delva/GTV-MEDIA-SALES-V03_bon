import { useCallback, useEffect, useMemo, useState } from 'react';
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
import { Avatar, FilterTabs, Kpi, KpiGrid, ListCard, SearchField, TABLE_HEAD } from '../components/ui/ListKit';

type Filter = 'all' | 'unpaid' | 'overdue' | 'paid' | 'credit';
type PaymentFilter = 'all' | 'PENDING' | 'CONFIRMED' | 'CANCELLED';

const isInvoice = (i: InvoiceDto) => i.kind === 'INVOICE';
const isUnpaid = (i: InvoiceDto) => isInvoice(i) && (i.status === 'ISSUED' || i.status === 'PARTIALLY_PAID');
// Mêmes règles que les filtres du serveur (billing/views.py).
const MATCH: Record<Filter, (i: InvoiceDto) => boolean> = {
  all: () => true,
  unpaid: isUnpaid,
  overdue: (i) => isUnpaid(i) && i.daysOverdue > 0,
  paid: (i) => isInvoice(i) && i.status === 'PAID',
  credit: (i) => i.kind === 'CREDIT_NOTE',
};
const paymentState = (p: PaymentDto): Exclude<PaymentFilter, 'all'> => (p.cancelledAt ? 'CANCELLED' : p.status);

export function InvoicesPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') === 'payments' ? 'payments' : 'invoices';
  const rawFilter = params.get('filter');
  const filter: Filter = rawFilter && rawFilter in MATCH ? (rawFilter as Filter) : 'all';
  const [paymentFilter, setPaymentFilter] = useState<PaymentFilter>('all');
  const [invoices, setInvoices] = useState<InvoiceDto[]>([]);
  const [payments, setPayments] = useState<PaymentDto[]>([]);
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
      const [inv, pay] = await Promise.all([invoicesApi.list({ q: search.trim() || undefined }), paymentsApi.list()]);
      setInvoices(inv.data);
      setPayments(pay.data);
    } catch (err) {
      setError(errorMessage(err, 'Chargement impossible.'));
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 250);
    return () => window.clearTimeout(timer);
  }, [load]);
  useAutoRefresh(() => void load(true), 3000);

  const q = search.trim().toLowerCase();
  const shownPayments = useMemo(() => payments.filter((p) =>
    (paymentFilter === 'all' || paymentState(p) === paymentFilter)
    && (!q || `${p.reference} ${p.clientName} ${p.invoiceReference} ${p.transactionRef ?? ''}`.toLowerCase().includes(q))), [payments, paymentFilter, q]);
  const shownInvoices = useMemo(() => invoices.filter(MATCH[filter]), [invoices, filter]);
  const moreInvoices = useShowMore(shownInvoices, 15);
  const morePayments = useShowMore(shownPayments, 15);

  const sum = (rows: InvoiceDto[], pick: (i: InvoiceDto) => number) => rows.reduce((total, i) => total + pick(i), 0);
  const unpaid = invoices.filter(MATCH.unpaid);
  const overdue = invoices.filter(MATCH.overdue);
  const pending = payments.filter((p) => paymentState(p) === 'PENDING');
  const invoiceCount = (f: Filter) => invoices.filter(MATCH[f]).length;
  const paymentCount = (f: PaymentFilter) => (f === 'all' ? payments.length : payments.filter((p) => paymentState(p) === f).length);

  const setTab = (value: string) => setParams(value === 'payments' ? { tab: 'payments' } : {});
  const setFilter = (value: Filter) => setParams(value === 'all' ? {} : { filter: value });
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
      <main className="mx-auto max-w-[1440px] space-y-5 px-5 py-7 lg:px-8">
        <KpiGrid>
          <Kpi label="Facturé TTC" value={fcfa(sum(invoices.filter(isInvoice), (i) => i.totalTtc))} hint={`${invoiceCount('all') - invoiceCount('credit')} facture(s)`}
            onClick={() => setFilter('all')} active={tab === 'invoices' && filter === 'all'} />
          <Kpi label="Reste à encaisser" value={fcfa(sum(unpaid, (i) => i.balanceDue))} hint={`${unpaid.length} facture(s) ouverte(s)`}
            onClick={() => setFilter('unpaid')} active={tab === 'invoices' && filter === 'unpaid'} />
          <Kpi label="En retard" value={fcfa(sum(overdue, (i) => i.balanceDue))} hint={`${overdue.length} facture(s) échue(s)`} tone={overdue.length ? 'danger' : 'default'}
            onClick={() => setFilter('overdue')} active={tab === 'invoices' && filter === 'overdue'} />
          <Kpi label="Paiements à valider" value={pending.length} hint={fcfa(pending.reduce((t, p) => t + p.amount, 0))} tone={pending.length ? 'warning' : 'default'}
            onClick={() => { setParams({ tab: 'payments' }); setPaymentFilter('PENDING'); }} active={tab === 'payments' && paymentFilter === 'PENDING'} />
        </KpiGrid>

        {error && <Alert>{error}</Alert>}

        <ListCard
          toolbar={<>
            <SearchField label="Rechercher" value={search} onChange={setSearch} placeholder={tab === 'payments' ? 'Reçu, client, facture…' : 'Référence, client, devis…'} />
            <span className="hidden flex-1 lg:block" />
            {tab === 'payments'
              ? <ExportButtons title="Paiements reçus" columns={PAYMENT_COLUMNS} rows={shownPayments} />
              : <ExportButtons title="Factures et avoirs" columns={INVOICE_COLUMNS} rows={shownInvoices} />}
            {isAdmin && tab === 'invoices' && <button type="button" className="btn-secondary" onClick={() => setCreditOpen(true)}>+ Nouvel avoir</button>}
          </>}
          filters={<>
            {tab === 'invoices' ? (
              <FilterTabs label="Filtrer les factures" value={filter} onChange={setFilter} options={[
                { id: 'all', label: 'Toutes', count: invoiceCount('all') }, { id: 'unpaid', label: 'À encaisser', count: invoiceCount('unpaid') },
                { id: 'overdue', label: 'En retard', count: invoiceCount('overdue') }, { id: 'paid', label: 'Payées', count: invoiceCount('paid') },
                { id: 'credit', label: 'Avoirs', count: invoiceCount('credit') },
              ]} />
            ) : (
              <FilterTabs label="Filtrer les paiements" value={paymentFilter} onChange={setPaymentFilter} options={[
                { id: 'all', label: 'Tous', count: paymentCount('all') }, { id: 'PENDING', label: 'À valider', count: paymentCount('PENDING') },
                { id: 'CONFIRMED', label: 'Confirmés', count: paymentCount('CONFIRMED') }, { id: 'CANCELLED', label: 'Annulés', count: paymentCount('CANCELLED') },
              ]} />
            )}
            <div className="segmented" role="tablist" aria-label="Vue">
              <button type="button" role="tab" aria-selected={tab === 'invoices'} aria-pressed={tab === 'invoices'} onClick={() => setTab('invoices')}>Factures et avoirs</button>
              <button type="button" role="tab" aria-selected={tab === 'payments'} aria-pressed={tab === 'payments'} onClick={() => setTab('payments')}>Paiements</button>
            </div>
          </>}
          footer={!loading && (tab === 'invoices' ? shownInvoices.length > 0 : shownPayments.length > 0) && <>
            <span>
              {tab === 'invoices'
                ? `${moreInvoices.visible.length} sur ${shownInvoices.length} pièce(s)${filter === 'unpaid' || filter === 'overdue' ? ` · reste dû ${fcfa(sum(shownInvoices, (i) => i.balanceDue))}` : ''}`
                : `${morePayments.visible.length} sur ${shownPayments.length} paiement(s)`}
            </span>
            <ShowMore more={tab === 'invoices' ? moreInvoices : morePayments} className="!py-0" />
          </>}
        >
          {tab === 'invoices' && filter === 'credit' && (
            <p className="border-t border-slate-100 bg-slate-50/60 px-4 py-2.5 text-xs text-slate-600">
              Un avoir annule tout ou partie d’une facture émise. Il est définitif et envoyé au client.{isAdmin ? '' : ' Seul un administrateur peut en émettre.'}
            </p>
          )}
          {loading ? <div className="p-4"><Loading /></div> : tab === 'invoices' ? (
            shownInvoices.length === 0 ? (
              <div className="p-4">{filter === 'credit'
                ? <Empty title="Aucun avoir émis" hint="Les avoirs apparaîtront ici avec la facture concernée et le motif." />
                : <Empty title="Aucune facture dans ce filtre" hint="Une facture s’émet depuis une commande (devis accepté)." />}</div>
            ) : (
              <div className="overflow-x-auto border-t border-slate-100">
                <table className="w-full min-w-[960px] text-sm">
                  <thead className={TABLE_HEAD}>
                    <tr>
                      <th className="px-4 py-2.5">Pièce</th>
                      <th className="px-3 py-2.5">Client</th>
                      <th className="px-3 py-2.5">Émise le</th>
                      <th className="px-3 py-2.5">Échéance</th>
                      <th className="px-3 py-2.5 text-right">Total TTC</th>
                      <th className="px-3 py-2.5 text-right">Reste dû</th>
                      <th className="px-3 py-2.5">Statut</th>
                      <th className="px-4 py-2.5"><span className="sr-only">PDF</span></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {moreInvoices.visible.map((inv) => (
                      <tr key={inv.id}>
                        <td className="px-4 py-3">
                          <Link to={`/factures/${inv.id}`} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{inv.reference}</Link>
                          {inv.kind === 'CREDIT_NOTE' && (
                            <div className="max-w-[240px] text-2xs text-slate-400">Avoir sur {inv.originalInvoiceReference}{inv.notes ? <span className="block truncate" title={inv.notes}>{inv.notes}</span> : null}</div>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center gap-2.5">
                            <Avatar name={inv.clientName} size="sm" />
                            <span className="truncate font-semibold text-slate-900">{inv.clientName}</span>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-xs text-slate-500">{fdateAt(inv.issueDate, inv.createdAt)}</td>
                        <td className="whitespace-nowrap px-3 py-3 text-xs">
                          {isInvoice(inv) ? (
                            <>
                              <span className={inv.daysOverdue > 0 && isUnpaid(inv) ? 'font-semibold text-danger-700' : 'text-slate-600'}>{fdate(inv.dueDate)}</span>
                              {inv.daysOverdue > 0 && isUnpaid(inv) && <div className="text-2xs text-danger-700">{inv.daysOverdue} j de retard</div>}
                            </>
                          ) : <span className="text-slate-400">—</span>}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          <span className="block font-mono tabular-nums text-slate-800">{fcfa(inv.totalTtc, inv.currency)}</span>
                          <span className="block text-2xs tabular-nums text-slate-400">HT {fcfa(inv.totalHt, inv.currency)}</span>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right font-mono font-semibold tabular-nums">
                          {isInvoice(inv) ? <span className={inv.balanceDue > 0 ? 'text-slate-900' : 'text-slate-400'}>{fcfa(inv.balanceDue, inv.currency)}</span> : <span className="text-slate-400">—</span>}
                        </td>
                        <td className="px-3 py-3">
                          {inv.kind === 'CREDIT_NOTE' ? <Badge label="Avoir" tone="violet" /> : <InvoiceStatusBadge status={inv.status} overdueDays={inv.daysOverdue} />}
                        </td>
                        <td className="px-4 py-3 text-right"><PdfLink href={invoicesApi.pdfUrl(inv.id)} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          ) : shownPayments.length === 0 ? (
            <div className="p-4"><Empty title="Aucun paiement dans ce filtre" hint="Les paiements déclarés par les clients ou saisis sur une facture apparaissent ici." /></div>
          ) : (
            <div className="overflow-x-auto border-t border-slate-100">
              <table className="w-full min-w-[860px] text-sm">
                <thead className={TABLE_HEAD}>
                  <tr>
                    <th className="px-4 py-2.5">Reçu</th>
                    <th className="px-3 py-2.5">Client · facture</th>
                    <th className="px-3 py-2.5">Payé le</th>
                    <th className="px-3 py-2.5">Mode</th>
                    <th className="px-3 py-2.5 text-right">Montant</th>
                    <th className="px-3 py-2.5">Statut</th>
                    <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {morePayments.visible.map((p) => (
                    <tr key={p.id} className={p.cancelledAt ? 'text-slate-400' : ''}>
                      <td className="px-4 py-3 font-mono text-xs font-semibold">{p.reference}</td>
                      <td className="px-3 py-3">
                        <div className="flex items-center gap-2.5">
                          <Avatar name={p.clientName} size="sm" />
                          <div className="min-w-0">
                            <span className="block truncate font-semibold text-slate-900">{p.clientName}</span>
                            <Link to={`/factures/${p.invoiceId}`} className="font-mono text-2xs text-brand-600 hover:underline">{p.invoiceReference}</Link>
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-xs">
                        <span className="text-slate-700">{fdate(p.paidOn)}</span>
                        <div className="text-2xs text-slate-400">
                          {p.cancelledAt ? `Annulé le ${fdatetime(p.cancelledAt)}` : p.validatedAt ? `Validé le ${fdatetime(p.validatedAt)}` : `Déclaré le ${fdatetime(p.createdAt)}`}
                        </div>
                      </td>
                      <td className="px-3 py-3 text-xs text-slate-600">{p.methodLabel}{p.transactionRef ? <div className="font-mono text-2xs text-slate-400">{p.transactionRef}</div> : null}</td>
                      <td className={`whitespace-nowrap px-3 py-3 text-right font-mono font-semibold tabular-nums ${p.cancelledAt ? 'line-through' : ''}`}>{fcfa(p.amount)}</td>
                      <td className="px-3 py-3"><PaymentStatusBadge status={p.status} cancelledAt={p.cancelledAt} /></td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-2">
                          {isAdmin && p.status === 'PENDING' && !p.cancelledAt && (
                            <button type="button" className="btn-primary !py-1.5 text-xs" onClick={() => void confirmPayment(p)}>Valider</button>
                          )}
                          {p.status === 'CONFIRMED' && !p.cancelledAt ? <PdfLink href={paymentsApi.receiptUrl(p.id)} label="Reçu" /> : null}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </ListCard>
        {creditOpen && <NewCreditNoteDialog onClose={() => setCreditOpen(false)} onCreated={(id) => navigate(`/factures/${id}`)} />}
      </main>
    </AppShell>
  );
}
