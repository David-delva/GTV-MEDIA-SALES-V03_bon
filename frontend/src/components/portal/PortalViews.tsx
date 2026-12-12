// Espace client : rendu des onglets (accueil, devis, factures, paiements, demandes, avoirs).
// Les données et les actions viennent de PortalPage ; ces vues ne font qu'afficher et filtrer.
import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Badge, Empty, InvoiceStatusBadge, PaymentStatusBadge, PdfLink, QuoteStatusBadge } from '../sales/SalesUi';
import { ExportButtons } from '../ui/TableTools';
import { ShowMore, useShowMore } from '../ui/ShowMore';
import { Avatar, FilterTabs, Kpi, KpiGrid, ListCard, SearchField, TABLE_HEAD } from '../ui/ListKit';
import { PORTAL_INVOICE_COLUMNS, PORTAL_PAYMENT_COLUMNS, PORTAL_QUOTE_COLUMNS, PORTAL_REQUEST_COLUMNS } from '../../utils/exportColumns';
import { portalApi } from '../../services/salesApi';
import type { PortalInvoiceDto, PortalMeDto, PortalPaymentDto, PortalQuoteDto, PortalRequestDto } from '../../services/salesApi';
import { fcfa, fdate, fdateAt, fdatetime } from '../../utils/salesFormat';

const norm = (value: string | null | undefined) => (value ?? '').toLowerCase();
const matches = (query: string, ...fields: Array<string | null | undefined>) =>
  !query.trim() || fields.some((f) => norm(f).includes(query.trim().toLowerCase()));

/** En-tête d'un onglet : surtitre, titre, phrase d'aide et actions à droite. */
export function PortalHeading({ eyebrow, title, children, actions }: {
  eyebrow?: string; title: ReactNode; children?: ReactNode; actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        {eyebrow && <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-gtv-green">{eyebrow}</p>}
        <h1 className="mt-0.5 text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {children && <p className="mt-1 max-w-2xl text-sm text-slate-500">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** Carte « Votre commercial » : nom et e-mail du responsable GTV du client. */
export function PortalManagerCard({ manager, onWrite }: { manager: PortalMeDto['accountManager']; onWrite?: () => void }) {
  if (!manager) return null;
  return (
    <div className="flex items-center gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3">
      <Avatar name={manager.name} />
      <div className="min-w-0 flex-1">
        <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-slate-400">Votre commercial GTV</p>
        <p className="truncate text-sm font-semibold text-slate-900">{manager.name}</p>
        <a href={`mailto:${manager.email}`} className="block truncate text-xs text-brand-600 hover:underline">{manager.email}</a>
      </div>
      {onWrite && <button type="button" className="btn-secondary !py-1.5 text-xs" onClick={onWrite}>Écrire</button>}
    </div>
  );
}

const isOpenInvoice = (i: PortalInvoiceDto) => i.kind === 'INVOICE' && (i.status === 'ISSUED' || i.status === 'PARTIALLY_PAID');

/** Bouton « Payer », ou mention « en vérification » si le reste dû est déjà déclaré. */
function PayAction({ invoice, pendingTotal, onPay }: { invoice: PortalInvoiceDto; pendingTotal: number; onPay: () => void }) {
  if (!isOpenInvoice(invoice)) return null;
  return pendingTotal >= invoice.balanceDue
    ? <PaymentStatusBadge status="PENDING" />
    : <button type="button" className="btn-primary !py-1.5 text-xs" onClick={onPay}>Payer</button>;
}

/* ───────────────────────────── Accueil ───────────────────────────── */

export function PortalHome({ me, quotes, invoices, payments, missing, go, onOpenQuote, onPay, pendingTotal }: {
  me: PortalMeDto; quotes: PortalQuoteDto[]; invoices: PortalInvoiceDto[]; payments: PortalPaymentDto[];
  missing: string[]; go: (tab: string) => void; onOpenQuote: (q: PortalQuoteDto) => void;
  onPay: (i: PortalInvoiceDto) => void; pendingTotal: (invoiceId: string) => number;
}) {
  const s = me.summary;
  const pending = quotes.filter((q) => q.canDecide);
  const unpaid = invoices.filter(isOpenInvoice).sort((a, b) => b.daysOverdue - a.daysOverdue || a.dueDate.localeCompare(b.dueDate));
  const checking = payments.filter((p) => p.status === 'PENDING');
  const hour = new Date().getHours();

  return (
    <div className="space-y-6">
      <section className="surface-card relative grid gap-5 overflow-hidden p-6 lg:grid-cols-[minmax(0,1fr)_280px] lg:items-center">
        <span aria-hidden="true" className="absolute inset-x-0 top-0 flex h-1"><span className="flex-1 bg-gtv-green" /><span className="flex-1 bg-gtv-yellow" /><span className="flex-1 bg-brand-600" /></span>
        <div>
        <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-gtv-green">Espace client GTV Media Sales</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">{hour < 18 ? 'Bonjour' : 'Bonsoir'}, {me.user?.fullName.split(' ')[0] || me.client.name}</h1>
        <p className="mt-1 text-sm text-slate-500">
          {pending.length + unpaid.length === 0
            ? 'Tout est à jour : aucun devis ni aucune facture n’attend votre action.'
            : `${pending.length} devis à valider · ${unpaid.length} facture(s) à régler.`}
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" className="btn-primary" onClick={() => go('catalogue')}>Demander un devis</button>
          <button type="button" className="btn-secondary" onClick={() => go('messages')}>
            Écrire à mon commercial{s.unreadMessages > 0 && <span className="ml-1.5 rounded-full bg-brand-600 px-1.5 text-2xs text-white">{s.unreadMessages}</span>}
          </button>
        </div>
        </div>
        <PortalManagerCard manager={me.accountManager} />
      </section>

      <KpiGrid narrow>
        <Kpi label="Devis à valider" value={s.quotesPending} hint="En attente de votre réponse" tone={s.quotesPending ? 'warning' : 'default'} onClick={() => go('devis')} />
        <Kpi label="Factures à régler" value={s.invoicesUnpaid} hint={s.invoicesOverdue ? `${s.invoicesOverdue} en retard` : 'Aucun retard'} tone={s.invoicesOverdue ? 'danger' : 'default'} onClick={() => go('factures')} />
        <Kpi label="Reste à payer" value={fcfa(s.balanceDue)} hint={checking.length ? `${checking.length} paiement(s) en vérification` : undefined} onClick={() => go('factures')} />
        <Kpi label="Déjà réglé" value={fcfa(s.totalPaid)} tone="success" hint="Paiements validés par GTV" onClick={() => go('paiements')} />
      </KpiGrid>

      {missing.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-brand-100 bg-brand-50 px-4 py-3 text-sm text-brand-800">
          <span className="flex-1">Votre fiche entreprise est incomplète : {missing.slice(0, 4).join(', ')}{missing.length > 4 ? '…' : ''}. Ces informations figurent sur vos factures.</span>
          <button type="button" className="btn-secondary !py-1.5 text-xs" onClick={() => go('entreprise')}>Compléter</button>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <HomePanel title="Devis à valider" count={pending.length} more={() => go('devis')}
          empty="Aucun devis n’attend votre réponse.">
          {pending.slice(0, 4).map((q) => (
            <li key={q.id} className="flex items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-slate-800">{q.projectTitle}</p>
                <p className="text-xs text-slate-500"><span className="font-mono">{q.reference}</span>{q.validUntil ? ` · valable jusqu’au ${fdate(q.validUntil)}` : ''}</p>
              </div>
              <span className="hidden font-mono text-sm font-semibold tabular-nums sm:block">{fcfa(q.totalTtc, q.currency)}</span>
              <button type="button" className="btn-primary !py-1.5 text-xs" onClick={() => onOpenQuote(q)}>Répondre</button>
            </li>
          ))}
        </HomePanel>

        <HomePanel title="Factures à régler" count={unpaid.length} more={() => go('factures')}
          empty="Aucune facture en attente de règlement.">
          {unpaid.slice(0, 4).map((i) => (
            <li key={i.id} className="flex items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <p className="font-mono text-sm font-semibold text-slate-800">{i.reference}</p>
                <p className={`text-xs ${i.daysOverdue > 0 ? 'font-semibold text-danger-700' : 'text-slate-500'}`}>
                  {i.daysOverdue > 0 ? `En retard de ${i.daysOverdue} j` : `Échéance ${fdate(i.dueDate)}`}
                </p>
              </div>
              <span className="font-mono text-sm font-semibold tabular-nums">{fcfa(i.balanceDue, i.currency)}</span>
              <PayAction invoice={i} pendingTotal={pendingTotal(i.id)} onPay={() => onPay(i)} />
            </li>
          ))}
        </HomePanel>
      </div>
    </div>
  );
}

function HomePanel({ title, count, more, empty, children }: {
  title: string; count: number; more: () => void; empty: string; children: ReactNode;
}) {
  return (
    <section className="surface-card overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-900">{title} <span className="ml-1 font-mono text-slate-400">{count}</span></h2>
        <button type="button" className="text-xs font-semibold text-brand-600 hover:underline" onClick={more}>Tout voir →</button>
      </div>
      {count === 0 ? <p className="px-4 py-8 text-center text-sm text-slate-500">{empty}</p> : <ul className="divide-y divide-slate-100">{children}</ul>}
    </section>
  );
}

/* ───────────────────────────── Devis ───────────────────────────── */

type QuoteFilter = 'todo' | 'accepted' | 'closed' | 'all';
const QUOTE_MATCH: Record<QuoteFilter, (q: PortalQuoteDto) => boolean> = {
  todo: (q) => q.canDecide,
  accepted: (q) => q.status === 'ACCEPTED',
  closed: (q) => !q.canDecide && q.status !== 'ACCEPTED',
  all: () => true,
};

export function PortalQuotes({ quotes, onOpen }: { quotes: PortalQuoteDto[]; onOpen: (q: PortalQuoteDto) => void }) {
  const [filter, setFilter] = useState<QuoteFilter>(() => (quotes.some((q) => q.canDecide) ? 'todo' : 'all'));
  const [query, setQuery] = useState('');
  const rows = useMemo(() => quotes.filter((q) => QUOTE_MATCH[filter](q) && matches(query, q.reference, q.projectTitle)), [quotes, filter, query]);
  const more = useShowMore(rows);
  const count = (f: QuoteFilter) => quotes.filter(QUOTE_MATCH[f]).length;

  return (
    <div className="space-y-5">
      <PortalHeading eyebrow="Documents" title="Mes devis">Consultez les propositions de GTV, acceptez-les ou refusez-les en ligne. Le PDF reste disponible à tout moment.</PortalHeading>
      {quotes.length === 0 ? <Empty title="Aucun devis" hint="Les devis envoyés par GTV apparaîtront ici." /> : (
        <ListCard
          toolbar={<><SearchField label="Rechercher un devis" value={query} onChange={setQuery} placeholder="Référence ou campagne…" /><div className="ml-auto"><ExportButtons title="Mes devis" columns={PORTAL_QUOTE_COLUMNS} rows={rows} /></div></>}
          filters={<FilterTabs label="Filtrer les devis" value={filter} onChange={setFilter} options={[
            { id: 'todo', label: 'À valider', count: count('todo') },
            { id: 'accepted', label: 'Acceptés', count: count('accepted') },
            { id: 'closed', label: 'Clos', count: count('closed') },
            { id: 'all', label: 'Tous', count: quotes.length },
          ]} />}
          footer={<span>{rows.length} devis affiché(s)</span>}>
          {rows.length === 0 ? <p className="px-4 py-10 text-center text-sm text-slate-500">Aucun devis dans cette vue.</p> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-sm">
                <thead className={TABLE_HEAD}>
                  <tr><th className="px-4 py-2.5">Devis</th><th className="px-4 py-2.5">Reçu · validité</th><th className="px-4 py-2.5 text-right">Montant TTC</th><th className="px-4 py-2.5">Statut</th><th className="px-4 py-2.5" /></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {more.visible.map((q) => (
                    <tr key={q.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-slate-800">{q.projectTitle}</p>
                        <p className="font-mono text-xs text-brand-600">{q.reference} · v{q.version}</p>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {fdatetime(q.sentAt)}
                        {q.validUntil && <span className="block text-slate-400">jusqu’au {fdate(q.validUntil)}</span>}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        <span className="font-mono font-semibold tabular-nums">{fcfa(q.totalTtc, q.currency)}</span>
                        <span className="block font-mono text-2xs text-slate-400">HT {fcfa(q.totalHt, q.currency)}</span>
                      </td>
                      <td className="px-4 py-3"><QuoteStatusBadge status={q.status} /></td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-2">
                          <button type="button" className={q.canDecide ? 'btn-primary !py-1.5 text-xs' : 'btn-secondary !py-1.5 text-xs'} onClick={() => onOpen(q)}>
                            {q.canDecide ? 'Répondre' : 'Détail'}
                          </button>
                          <PdfLink href={portalApi.quotePdfUrl(q.id)} />
                        </div>
                      </td>
                    </tr>
                  ))}
                  <ShowMore more={more} colSpan={5} />
                </tbody>
              </table>
            </div>
          )}
        </ListCard>
      )}
    </div>
  );
}

/* ───────────────────────────── Factures ───────────────────────────── */

type InvoiceFilter = 'due' | 'overdue' | 'paid' | 'all';
const INVOICE_MATCH: Record<InvoiceFilter, (i: PortalInvoiceDto) => boolean> = {
  due: isOpenInvoice,
  overdue: (i) => isOpenInvoice(i) && i.daysOverdue > 0,
  paid: (i) => i.kind === 'INVOICE' && i.status === 'PAID',
  all: () => true,
};

export function PortalInvoices({ me, invoices, onPay, pendingTotal }: {
  me: PortalMeDto; invoices: PortalInvoiceDto[]; onPay: (i: PortalInvoiceDto) => void; pendingTotal: (invoiceId: string) => number;
}) {
  const [filter, setFilter] = useState<InvoiceFilter>(() => (invoices.some(isOpenInvoice) ? 'due' : 'all'));
  const [query, setQuery] = useState('');
  const rows = useMemo(() => invoices.filter((i) => INVOICE_MATCH[filter](i) && matches(query, i.reference, i.quoteReference, i.originalInvoiceReference)), [invoices, filter, query]);
  const more = useShowMore(rows);
  const count = (f: InvoiceFilter) => invoices.filter(INVOICE_MATCH[f]).length;
  const billed = invoices.filter((i) => i.kind === 'INVOICE' && i.status !== 'CANCELLED').reduce((sum, i) => sum + i.totalTtc, 0);
  const s = me.summary;

  return (
    <div className="space-y-5">
      <PortalHeading eyebrow="Documents" title="Mes factures">Réglez vos factures par virement ou Mobile Money, puis déclarez le paiement : GTV le vérifie avant de le comptabiliser.</PortalHeading>
      <KpiGrid narrow>
        <Kpi label="Facturé TTC" value={fcfa(billed)} />
        <Kpi label="Reste à payer" value={fcfa(s.balanceDue)} tone={s.balanceDue ? 'warning' : 'success'} onClick={() => setFilter('due')} active={filter === 'due'} />
        <Kpi label="En retard" value={s.invoicesOverdue} tone={s.invoicesOverdue ? 'danger' : 'default'} onClick={() => setFilter('overdue')} active={filter === 'overdue'} />
        <Kpi label="Déjà réglé" value={fcfa(s.totalPaid)} tone="success" onClick={() => setFilter('paid')} active={filter === 'paid'} />
      </KpiGrid>
      {invoices.length === 0 ? <Empty title="Aucune facture" hint="Vos factures apparaîtront ici dès leur émission." /> : (
        <ListCard
          toolbar={<><SearchField label="Rechercher une facture" value={query} onChange={setQuery} placeholder="Référence de facture ou de devis…" /><div className="ml-auto"><ExportButtons title="Mes factures" columns={PORTAL_INVOICE_COLUMNS} rows={rows} /></div></>}
          filters={<FilterTabs label="Filtrer les factures" value={filter} onChange={setFilter} options={[
            { id: 'due', label: 'À régler', count: count('due') },
            { id: 'overdue', label: 'En retard', count: count('overdue') },
            { id: 'paid', label: 'Payées', count: count('paid') },
            { id: 'all', label: 'Toutes', count: invoices.length },
          ]} />}
          footer={<span>Pour régler : virement ou Mobile Money en rappelant la référence de la facture, puis « Payer » avec le numéro de l’opération.</span>}>
          {rows.length === 0 ? <p className="px-4 py-10 text-center text-sm text-slate-500">Aucune facture dans cette vue.</p> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead className={TABLE_HEAD}>
                  <tr><th className="px-4 py-2.5">Pièce</th><th className="px-4 py-2.5">Émise · échéance</th><th className="px-4 py-2.5 text-right">Total TTC</th><th className="px-4 py-2.5 text-right">Reste dû</th><th className="px-4 py-2.5">Statut</th><th className="px-4 py-2.5" /></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {more.visible.map((i) => (
                    <tr key={i.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <p className="font-mono text-sm font-semibold text-slate-800">{i.reference}</p>
                        <p className="text-xs text-slate-400">
                          {i.kind === 'CREDIT_NOTE' ? `Avoir sur ${i.originalInvoiceReference}`
                            : i.status === 'CANCELLED' ? `Annulée par ${invoices.find((c) => c.kind === 'CREDIT_NOTE' && c.originalInvoiceReference === i.reference)?.reference ?? 'un avoir'}`
                            : i.quoteReference ? `Devis ${i.quoteReference}` : ''}
                        </p>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {fdateAt(i.issueDate, i.createdAt)}
                        {i.kind === 'INVOICE' && <span className={`block ${i.daysOverdue > 0 && isOpenInvoice(i) ? 'font-semibold text-danger-700' : 'text-slate-400'}`}>échéance {fdate(i.dueDate)}</span>}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        <span className="font-mono tabular-nums">{fcfa(i.totalTtc, i.currency)}</span>
                        <span className="block font-mono text-2xs text-slate-400">HT {fcfa(i.totalHt, i.currency)}</span>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono font-semibold tabular-nums">{i.kind === 'INVOICE' ? fcfa(i.balanceDue, i.currency) : '—'}</td>
                      <td className="px-4 py-3">{i.kind === 'CREDIT_NOTE' ? <Badge label="Avoir" tone="violet" /> : <InvoiceStatusBadge status={i.status} overdueDays={i.daysOverdue} />}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-2">
                          <PayAction invoice={i} pendingTotal={pendingTotal(i.id)} onPay={() => onPay(i)} />
                          <PdfLink href={portalApi.invoicePdfUrl(i.id)} />
                        </div>
                      </td>
                    </tr>
                  ))}
                  <ShowMore more={more} colSpan={6} />
                </tbody>
              </table>
            </div>
          )}
        </ListCard>
      )}
    </div>
  );
}

/* ───────────────────────────── Avoirs ───────────────────────────── */

export function PortalCredits({ credits }: { credits: PortalInvoiceDto[] }) {
  const total = credits.reduce((sum, c) => sum + c.totalTtc, 0);
  return (
    <div className="space-y-5">
      <PortalHeading eyebrow="Documents" title="Mes avoirs">Un avoir annule une facture : vous n’avez plus rien à payer sur la facture concernée.</PortalHeading>
      {credits.length === 0 ? <Empty title="Aucun avoir" hint="Si GTV annule une de vos factures, l’avoir correspondant apparaîtra ici." /> : (
        <ListCard footer={<><span>{credits.length} avoir(s)</span><span className="font-mono font-semibold text-slate-700">{fcfa(total)} TTC</span></>}>
          <ul className="divide-y divide-slate-100">
            {credits.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-4 px-4 py-3.5">
                <span aria-hidden="true" className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-violet-50 text-xs font-semibold text-violet-700">AV</span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-slate-800">Annule la facture <span className="font-mono">{c.originalInvoiceReference}</span></p>
                  <p className="break-words text-xs text-slate-500"><span className="font-mono text-brand-600">{c.reference}</span> · émis le {fdateAt(c.issueDate, c.createdAt)}{c.creditReason ? ` · ${c.creditReason}` : ''}</p>
                </div>
                <span className="font-mono text-sm font-semibold tabular-nums">{fcfa(c.totalTtc, c.currency)}</span>
                <PdfLink href={portalApi.invoicePdfUrl(c.id)} />
              </li>
            ))}
          </ul>
        </ListCard>
      )}
    </div>
  );
}

/* ───────────────────────────── Paiements ───────────────────────────── */

type PaymentFilter = 'PENDING' | 'CONFIRMED' | 'CANCELLED' | 'all';

export function PortalPayments({ payments }: { payments: PortalPaymentDto[] }) {
  const [filter, setFilter] = useState<PaymentFilter>('all');
  const [query, setQuery] = useState('');
  const rows = useMemo(() => payments.filter((p) => (filter === 'all' || p.status === filter) && matches(query, p.reference, p.invoiceReference, p.transactionRef)), [payments, filter, query]);
  const more = useShowMore(rows);
  const count = (f: PaymentFilter) => payments.filter((p) => f === 'all' || p.status === f).length;

  return (
    <div className="space-y-5">
      <PortalHeading eyebrow="Documents" title="Mes paiements">Suivez vos déclarations de paiement. Le reçu numéroté est disponible dès que GTV a validé l’encaissement.</PortalHeading>
      {payments.length === 0 ? <Empty title="Aucun paiement enregistré" hint="Depuis l’onglet Factures, cliquez sur « Payer » pour déclarer un règlement." /> : (
        <ListCard
          toolbar={<><SearchField label="Rechercher un paiement" value={query} onChange={setQuery} placeholder="Référence, facture, n° d’opération…" /><div className="ml-auto"><ExportButtons title="Mes paiements" columns={PORTAL_PAYMENT_COLUMNS} rows={rows} /></div></>}
          filters={<FilterTabs label="Filtrer les paiements" value={filter} onChange={setFilter} options={[
            { id: 'all', label: 'Tous', count: payments.length },
            { id: 'PENDING', label: 'En vérification', count: count('PENDING') },
            { id: 'CONFIRMED', label: 'Validés', count: count('CONFIRMED') },
            { id: 'CANCELLED', label: 'Annulés', count: count('CANCELLED') },
          ]} />}>
          {rows.length === 0 ? <p className="px-4 py-10 text-center text-sm text-slate-500">Aucun paiement dans cette vue.</p> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-sm">
                <thead className={TABLE_HEAD}>
                  <tr><th className="px-4 py-2.5">Paiement</th><th className="px-4 py-2.5">Mode · opération</th><th className="px-4 py-2.5">Suivi</th><th className="px-4 py-2.5 text-right">Montant</th><th className="px-4 py-2.5">Statut</th><th className="px-4 py-2.5" /></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {more.visible.map((p) => (
                    <tr key={p.id} className={`hover:bg-slate-50/70 ${p.status === 'CANCELLED' ? 'text-slate-400' : ''}`}>
                      <td className="px-4 py-3">
                        <p className="font-mono text-sm font-semibold">{p.reference}</p>
                        <p className="text-xs text-slate-400">Facture <span className="font-mono">{p.invoiceReference}</span> · {fdate(p.paidOn)}</p>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {p.methodLabel}
                        {p.transactionRef && <span className="block font-mono text-slate-400">{p.transactionRef}</span>}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-500">
                        Déclaré le {fdatetime(p.createdAt)}
                        {p.validatedAt && <span className="block text-success-700">Validé le {fdatetime(p.validatedAt)}</span>}
                        {p.cancelledAt && <span className="block">Annulé le {fdatetime(p.cancelledAt)}</span>}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono font-semibold tabular-nums">{fcfa(p.amount)}</td>
                      <td className="px-4 py-3"><PaymentStatusBadge status={p.status} cancelledAt={p.cancelledAt} /></td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">{p.status === 'CONFIRMED' && <PdfLink href={portalApi.receiptUrl(p.id)} label="Reçu" />}</td>
                    </tr>
                  ))}
                  <ShowMore more={more} colSpan={6} />
                </tbody>
              </table>
            </div>
          )}
        </ListCard>
      )}
    </div>
  );
}

/* ───────────────────────────── Demandes ───────────────────────────── */

export function PortalRequests({ requests, onNew }: { requests: PortalRequestDto[]; onNew: () => void }) {
  const [query, setQuery] = useState('');
  const rows = useMemo(() => requests.filter((r) => matches(query, r.reference, r.projectTitle, r.objective)), [requests, query]);
  const more = useShowMore(rows);

  return (
    <div className="space-y-5">
      <PortalHeading eyebrow="Mon activité" title="Mes demandes"
        actions={<button type="button" className="btn-primary" onClick={onNew}>Nouvelle demande</button>}>
        Vos demandes de devis envoyées depuis le catalogue ou le site. Votre commercial y répond par un devis.
      </PortalHeading>
      {requests.length === 0 ? <Empty title="Aucune demande" hint="Composez votre panier dans le catalogue pour demander un devis." /> : (
        <ListCard
          toolbar={<><SearchField label="Rechercher une demande" value={query} onChange={setQuery} placeholder="Référence ou objet…" /><div className="ml-auto"><ExportButtons title="Mes demandes" columns={PORTAL_REQUEST_COLUMNS} rows={rows} /></div></>}
          footer={<span>{rows.length} demande(s)</span>}>
          <ul className="divide-y divide-slate-100">
            {more.visible.map((r) => (
              <li key={r.reference} className="flex flex-wrap items-center gap-3 px-4 py-3.5">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-slate-800">{r.projectTitle ?? r.objective ?? 'Demande de devis'}</p>
                  <p className="text-xs text-slate-500"><span className="font-mono text-brand-600">{r.reference}</span>{r.submittedAt ? ` · envoyée le ${fdatetime(r.submittedAt)}` : ''}</p>
                </div>
                <Badge label={r.statusLabel} tone="blue" />
              </li>
            ))}
          </ul>
          <div className="px-4 pb-3"><ShowMore more={more} /></div>
        </ListCard>
      )}
    </div>
  );
}
