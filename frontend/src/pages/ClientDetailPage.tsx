import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { BillingFieldsForm, toBillingForm } from '../components/sales/BillingFieldsForm';
import type { BillingForm } from '../components/sales/BillingFieldsForm';
import { MessageThread } from '../components/sales/MessageThread';
import { Alert, Field, InvoiceStatusBadge, Loading, PaymentStatusBadge, PdfLink, QuoteStatusBadge, Badge } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { ClientManagerCard } from '../components/clients/AccountManager';
import { ClientPortalUsers } from '../components/clients/ClientPortalUsers';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { INVOICE_COLUMNS, PAYMENT_COLUMNS, QUOTE_COLUMNS } from '../utils/exportColumns';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { useAuthStore } from '../store/authStore';
import { clientsApi } from '../services/api';
import { appendMessage, clientDetailApi, invoicesApi, messagesApi, paymentsApi, quotesApi } from '../services/salesApi';
import type { ClientDetailDto, InvoiceDto, MessageDto, PaymentDto, QuoteDto } from '../services/salesApi';
import { errorMessage, fcfa, fdate, fdateAt, fdatetime } from '../utils/salesFormat';

const TABS = [['fiche', 'Fiche entreprise'], ['devis', 'Devis'], ['factures', 'Factures'], ['paiements', 'Paiements'], ['messages', 'Messages'], ['acces', 'Accès espace client']] as const;

export function ClientDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') ?? 'fiche';
  const role = useAuthStore((s) => s.user?.role);
  const canWrite = role === 'ADMIN' || role === 'COMMERCIAL';
  const canReadMessages = canWrite || role === 'DG'; // le DG lit les échanges sans écrire
  const navigate = useNavigate();
  const [client, setClient] = useState<ClientDetailDto | null>(null);
  const [form, setForm] = useState<BillingForm | null>(null);
  const [name, setName] = useState('');
  const [quotes, setQuotes] = useState<QuoteDto[]>([]);
  const [invoices, setInvoices] = useState<InvoiceDto[]>([]);
  const [payments, setPayments] = useState<PaymentDto[]>([]);
  const [messages, setMessages] = useState<MessageDto[]>([]);
  const moreQuotes = useShowMore(quotes);
  const moreInvoices = useShowMore(invoices);
  const morePayments = useShowMore(payments);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const applyClient = (data: ClientDetailDto) => {
    setClient(data);
    setForm(toBillingForm(data));
    setName(data.name);
  };

  const load = useCallback(async () => {
    setError(null);
    try {
      applyClient((await clientDetailApi.get(id!)).data);
      const [q, i, p] = await Promise.all([quotesApi.list({ clientId: id, scope: 'all' }), invoicesApi.list({ clientId: id }), paymentsApi.list(id)]);
      setQuotes(q.data);
      setInvoices(i.data);
      setPayments(p.data);
      if (canReadMessages) setMessages((await messagesApi.list(id!)).data);
    } catch (err) {
      setError(errorMessage(err, 'Fiche introuvable.'));
    }
  }, [id, canReadMessages]);

  useEffect(() => { void load(); }, [load]);
  // Paiements et messages du client, sans toucher à la fiche en cours de saisie.
  useAutoRefresh(() => {
    invoicesApi.list({ clientId: id }).then(({ data }) => setInvoices(data)).catch(() => undefined);
    paymentsApi.list(id).then(({ data }) => setPayments(data)).catch(() => undefined);
    if (canReadMessages && tab === 'messages') messagesApi.list(id!).then(({ data }) => setMessages(data)).catch(() => undefined);
  }, 3000);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      applyClient((await clientDetailApi.update(id!, { ...form!, name })).data);
      setNotice('Fiche enregistrée. Les factures déjà émises gardent les coordonnées de leur date d’émission.');
    } catch (err) {
      setError(errorMessage(err, 'Enregistrement impossible.'));
    } finally {
      setSaving(false);
    }
  };

  if (!client || !form) {
    return <AppShell eyebrow="Client" title="Fiche client"><main className="mx-auto max-w-5xl px-5 py-7">{error ? <Alert>{error}</Alert> : <Loading />}</main></AppShell>;
  }

  const due = invoices.filter((i) => i.kind === 'INVOICE').reduce((s, i) => s + i.balanceDue, 0);
  const paid = payments.filter((p) => p.status === 'CONFIRMED' && !p.cancelledAt).reduce((s, p) => s + p.amount, 0);
  const tabs = TABS.filter(([key]) => key !== 'messages' || canReadMessages);

  return (
    <AppShell eyebrow="Fiche entreprise" title={client.name}>
      <main className="mx-auto max-w-5xl space-y-5 px-5 py-7 lg:px-8">
        {role === 'ADMIN' && (
          <div className="flex justify-end">
            <button type="button" className="btn-secondary !py-1.5 text-xs" onClick={async () => {
              try { await clientsApi.openPortal(client.id); navigate('/espace-client'); }
              catch (err) { setError(errorMessage(err, 'Ouverture de l’espace client impossible.')); }
            }}>
              Voir son espace client
            </button>
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-4">
          {[
            ['Devis', String(quotes.length)],
            ['Factures', String(invoices.filter((i) => i.kind === 'INVOICE').length)],
            ['Encaissé', fcfa(paid)],
            ['Reste dû', fcfa(due)],
          ].map(([label, value]) => (
            <div key={label} className="surface-card px-4 py-3">
              <p className="text-2xs font-semibold uppercase tracking-wide text-slate-400">{label}</p>
              <p className="text-lg font-semibold tabular-nums text-slate-800">{value}</p>
            </div>
          ))}
        </div>

        <ClientManagerCard client={client} onError={setError}
          onChanged={(message) => { setNotice(message); void load(); }} />

        {client.billingMissing.length > 0 && (
          <Alert kind="warning">Fiche incomplète pour facturer : {client.billingMissing.join(', ')}.</Alert>
        )}
        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}

        <div className="flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
          {tabs.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setParams(key === 'fiche' ? {} : { tab: key })}
              className={`-mb-px whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-semibold ${tab === key ? 'border-brand-600 text-brand-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
              {label}
            </button>
          ))}
        </div>

        {tab === 'fiche' && (
          <form onSubmit={save} className="surface-card space-y-5 p-5">
            <Field label="Nom du client">
              <input value={name} required maxLength={150} disabled={!canWrite} onChange={(e) => setName(e.target.value)} className="form-control" />
            </Field>
            <BillingFieldsForm value={form} onChange={setForm} disabled={!canWrite} />
            <p className="text-xs text-slate-500">
              Espace client : l’entreprise dispose d’un compte unique (une adresse e-mail), géré dans l’onglet{' '}
              <button type="button" className="font-semibold text-brand-600 hover:underline" onClick={() => setParams({ tab: 'acces' })}>Accès espace client</button>.
              {client.consentMarketing ? ' Il accepte les communications commerciales.' : ''}
            </p>
            {canWrite && <div className="flex justify-end"><button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Enregistrement…' : 'Enregistrer la fiche'}</button></div>}
          </form>
        )}

        {tab === 'acces' && <ClientPortalUsers clientId={client.id} clientEmail={client.email ?? null} canWrite={canWrite} />}

        {tab === 'devis' && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              {canWrite ? <Link to={`/devis?nouveau=1&client=${client.id}`} className="btn-primary">+ Nouveau devis</Link> : <span />}
              <ExportButtons title={`Devis - ${client.name}`} columns={QUOTE_COLUMNS} rows={quotes} />
            </div>
            <section className="surface-card divide-y divide-slate-100">
              {quotes.length === 0 && <p className="p-5 text-sm text-slate-500">Aucun devis.</p>}
              {moreQuotes.visible.map((q) => (
                <div key={q.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                  <Link to={`/devis/${q.id}`} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{q.reference}</Link>
                  <span className="text-sm text-slate-600">{q.projectTitle}</span>
                  <span className="ml-auto text-xs tabular-nums text-slate-500">HT {fcfa(q.totalHt, q.currency)} · TVA {fcfa(q.totalTva, q.currency)}</span>
                  <span className="text-sm font-semibold tabular-nums">{fcfa(q.totalTtc, q.currency)} TTC</span>
                  <QuoteStatusBadge status={q.status} />
                </div>
              ))}
              <ShowMore more={moreQuotes} />
            </section>
          </div>
        )}

        {tab === 'factures' && (
          <div className="space-y-3">
            <ExportButtons title={`Factures - ${client.name}`} columns={INVOICE_COLUMNS} rows={invoices} />
            <section className="surface-card divide-y divide-slate-100">
              {invoices.length === 0 && <p className="p-5 text-sm text-slate-500">Aucune facture.</p>}
              {moreInvoices.visible.map((i) => (
                <div key={i.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                  <Link to={`/factures/${i.id}`} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{i.reference}</Link>
                  <span className="text-xs text-slate-500">{fdateAt(i.issueDate, i.createdAt)}</span>
                  <span className="ml-auto text-xs tabular-nums text-slate-500">HT {fcfa(i.totalHt, i.currency)} · TVA {fcfa(i.totalTva, i.currency)}</span>
                  <span className="text-sm font-semibold tabular-nums">{fcfa(i.totalTtc, i.currency)} TTC</span>
                  {i.kind === 'CREDIT_NOTE' ? <Badge label="Avoir" tone="violet" /> : <InvoiceStatusBadge status={i.status} overdueDays={i.daysOverdue} />}
                  <PdfLink href={invoicesApi.pdfUrl(i.id)} />
                </div>
              ))}
              <ShowMore more={moreInvoices} />
            </section>
          </div>
        )}

        {tab === 'paiements' && (
          <div className="space-y-3">
            <ExportButtons title={`Paiements - ${client.name}`} columns={PAYMENT_COLUMNS} rows={payments} />
            <section className="surface-card divide-y divide-slate-100">
              {payments.length === 0 && <p className="p-5 text-sm text-slate-500">Aucun paiement.</p>}
              {morePayments.visible.map((p) => (
                <div key={p.id} className={`flex flex-wrap items-center gap-3 px-5 py-3 ${p.status === 'CANCELLED' ? 'text-slate-400' : ''}`}>
                  <span className="font-mono text-xs font-semibold">{p.reference}</span>
                  <span className="text-xs">{fdate(p.paidOn)} · {p.methodLabel} · {p.invoiceReference} · déclaré le {fdatetime(p.createdAt)}{p.validatedAt ? ` · validé le ${fdatetime(p.validatedAt)}` : ''}{p.cancelledAt ? ` · annulé le ${fdatetime(p.cancelledAt)}` : ''}</span>
                  <span className="ml-auto text-sm font-semibold tabular-nums">{fcfa(p.amount)}</span>
                  <PaymentStatusBadge status={p.status} cancelledAt={p.cancelledAt} />
                  {p.status === 'CONFIRMED' && <PdfLink href={paymentsApi.receiptUrl(p.id)} label="Reçu" />}
                </div>
              ))}
              <ShowMore more={morePayments} />
            </section>
          </div>
        )}

        {tab === 'messages' && canReadMessages && (
          <section className="rounded-lg shadow-sm animate-fade-in">
            <MessageThread
              messages={messages}
              viewer="STAFF"
              readOnly={!canWrite}
              allowInternal
              emptyHint="Aucun échange. Le client voit ces messages dans son espace client et reçoit un e-mail."
              onSend={async (body, isInternal) => {
                const { data } = await messagesApi.post(client.id, body, isInternal);
                setMessages((current) => appendMessage(current, data));
              }}
            />
          </section>
        )}
      </main>
    </AppShell>
  );
}
