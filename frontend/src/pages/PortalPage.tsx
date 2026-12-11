import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { GtvLogo } from '../components/ui/AppShell';
import { Modal } from '../components/ui/Modal';
import { BillingFieldsForm, toBillingForm } from '../components/sales/BillingFieldsForm';
import type { BillingForm } from '../components/sales/BillingFieldsForm';
import { EMPTY_CART, PortalCatalog } from '../components/portal/PortalCatalog';
import { MessageThread } from '../components/sales/MessageThread';
import { Alert, Badge, Empty, Field, InvoiceStatusBadge, Loading, PaymentStatusBadge, PdfLink, QuoteStatusBadge, Totals } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { PORTAL_INVOICE_COLUMNS, PORTAL_PAYMENT_COLUMNS, PORTAL_QUOTE_COLUMNS, PORTAL_REQUEST_COLUMNS, quoteLineColumns } from '../utils/exportColumns';
import { CLIENT_COLUMNS } from '../utils/clientFields';
import { ApiError } from '../services/api';
import { appendMessage, CLIENT_PAYMENT_METHODS, portalApi } from '../services/salesApi';
import type { MessageDto, PortalInvoiceDto, PaymentMethod, PortalMeDto, PortalPaymentDto, PortalQuoteDto, PortalRequestDto } from '../services/salesApi';
import { airTimeLabel, periodLabel, DAYPARTS, errorMessage, fcfa, fdate, fdateAt, fdatetime } from '../utils/salesFormat';
import { PortalPasswordForm } from '../components/portal/PortalPasswordForm';
import { PortalCreditNotes } from '../components/portal/PortalCreditNotes';

const TABS = [
  ['accueil', 'Accueil'], ['catalogue', 'Catalogue'], ['devis', 'Devis'], ['factures', 'Factures'], ['avoirs', 'Avoirs'], ['paiements', 'Paiements'],
  ['demandes', 'Demandes'], ['messages', 'Messages'], ['entreprise', 'Mon entreprise'],
  ['mot-de-passe', 'Mot de passe'],
] as const;

const REFRESH_MS = 3000; // délai maximal avant l’apparition d’un nouveau document

export function PortalPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') ?? 'accueil';
  const [me, setMe] = useState<PortalMeDto | null>(null);
  const [quotes, setQuotes] = useState<PortalQuoteDto[]>([]);
  const [invoices, setInvoices] = useState<PortalInvoiceDto[]>([]);
  const [payments, setPayments] = useState<PortalPaymentDto[]>([]);
  const [requests, setRequests] = useState<PortalRequestDto[]>([]);
  const moreQuotes = useShowMore(quotes);
  const moreInvoices = useShowMore(invoices);
  const morePayments = useShowMore(payments);
  const moreRequests = useShowMore(requests);
  const [messages, setMessages] = useState<MessageDto[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [openQuote, setOpenQuote] = useState<PortalQuoteDto | null>(null);
  const [refusing, setRefusing] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [company, setCompany] = useState<BillingForm | null>(null);
  const [consent, setConsent] = useState(false);
  const [messagesVersion, setMessagesVersion] = useState('');
  const [cart, setCart] = useState(EMPTY_CART);
  const [paying, setPaying] = useState<PortalInvoiceDto | null>(null);
  const [method, setMethod] = useState<PaymentMethod>('TRANSFER');
  const [transactionRef, setTransactionRef] = useState('');
  const [amount, setAmount] = useState('');
  const knownDocs = useRef<Set<string> | null>(null);

  const handle = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) navigate('/espace-client/connexion', { replace: true });
    else setError(errorMessage(err, 'Chargement impossible.'));
  }, [navigate]);

  const refresh = useCallback(async () => {
    const meData = (await portalApi.me()).data;
    const [q, i, p, r] = await Promise.all([portalApi.quotes(), portalApi.invoices(), portalApi.payments(), portalApi.requests()]);
    setMe(meData);
    setQuotes(q.data);
    setInvoices(i.data);
    setPayments(p.data);
    setRequests(r.data);
    const docs = [...q.data, ...i.data, ...p.data];
    const known = knownDocs.current;
    const added = known ? docs.filter((d) => !known.has(d.id)) : [];
    knownDocs.current = new Set(docs.map((d) => d.id));
    if (added.length > 0) setNotice(`Nouveau document reçu : ${added.map((d) => d.reference).join(', ')}`);
  }, []);

  const load = useCallback(() => refresh().catch(handle), [refresh, handle]);

  useEffect(() => { void load(); }, [load]);

  // Mise à jour en direct : on interroge les empreintes et on ne recharge que si elles changent.
  // En pause quand l’onglet est masqué ; vérification immédiate dès qu’il redevient visible.
  useEffect(() => {
    let stopped = false;
    let running = false;
    let timer: number | undefined;
    let documents: string | null = null;
    const check = async () => {
      if (stopped || running) return;
      running = true;
      window.clearTimeout(timer);
      try {
        if (!document.hidden) {
          const { data } = await portalApi.updates();
          if (data.documents !== documents) {
            await refresh();
            documents = data.documents;
          }
          if (!stopped) setMessagesVersion(data.messages);
        }
      } catch (err) {
        // Coupure passagère : on réessaie au prochain tour. Session expirée : retour à la connexion.
        if (!stopped && err instanceof ApiError && err.status === 401) handle(err);
      } finally {
        running = false;
        if (!stopped) timer = window.setTimeout(() => void check(), REFRESH_MS);
      }
    };
    const onVisible = () => { if (!document.hidden) void check(); };
    document.addEventListener('visibilitychange', onVisible);
    void check();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [refresh, handle]);

  // Le formulaire n’est rempli qu’une fois : les rafraîchissements n’écrasent pas une saisie en cours.
  useEffect(() => {
    if (!me) return;
    setCompany(toBillingForm(me.client));
    setConsent(me.client.consentMarketing);
  }, [me?.client.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // La fenêtre d’un devis ouvert suit les changements faits par GTV.
  useEffect(() => {
    if (!openQuote) return;
    const fresh = quotes.find((q) => q.id === openQuote.id);
    if (fresh === openQuote) return;
    setOpenQuote(fresh ?? null);
    if (!fresh) {
      setRefusing(false);
      setNotice(`Le devis ${openQuote.reference} est en cours de modification par GTV.`);
    }
  }, [quotes]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (tab !== 'messages' || !me) return;
    portalApi.messages().then(({ data }) => {
      setMessages(data);
      setMe((current) => current && { ...current, summary: { ...current.summary, unreadMessages: 0 } });
    }).catch(handle);
  }, [tab, me?.client.id, messagesVersion, handle]); // eslint-disable-line react-hooks/exhaustive-deps

  const logout = async () => {
    const back = me?.preview ? `/clients/${me.client.id}` : '/espace-client/connexion';
    await portalApi.logout().catch(() => undefined);
    navigate(back, { replace: true });
  };

  const decide = async (decision: 'ACCEPT' | 'REFUSE') => {
    if (!openQuote) return;
    setBusy(true);
    setError(null);
    try {
      const { data } = await portalApi.decide(openQuote.id, decision, decision === 'REFUSE' ? reason : undefined);
      setQuotes((current) => current.map((q) => (q.id === data.id ? data : q)));
      setOpenQuote(null);
      setRefusing(false);
      setNotice(decision === 'ACCEPT'
        ? `Merci ! Le devis ${data.reference} est accepté. Votre commercial vous contacte pour la suite et vous recevrez la facture.`
        : `Le devis ${data.reference} est refusé. Votre commercial pourra vous proposer une nouvelle version.`);
      void load();
    } catch (err) {
      setError(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(false);
    }
  };

  const pendingTotal = (invoiceId: string) =>
    payments.filter((p) => p.invoiceId === invoiceId && p.status === 'PENDING')
      .reduce((sum, p) => sum + p.amount, 0);

  const openPayment = (invoice: PortalInvoiceDto) => {
    setMethod('TRANSFER');
    setTransactionRef('');
    setAmount(String(Math.max(0, invoice.balanceDue - pendingTotal(invoice.id))));
    setError(null);
    setNotice(null);
    setPaying(invoice);
  };

  const pay = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!paying || busy || !transactionRef.trim()) return;
    const amountValue = Number(amount.replace(/\s/g, '').replace(',', '.'));
    if (!amountValue || amountValue <= 0) {
      setError('Indiquez un montant supérieur à zéro.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { data } = await portalApi.payInvoice(paying.id, method, transactionRef.trim(), amountValue);
      knownDocs.current?.add(data.payment.id); // son propre paiement n’est pas un « nouveau document »
      setInvoices((current) => current.map((i) => (i.id === data.invoice.id ? data.invoice : i)));
      setPayments((current) => current.some((p) => p.id === data.payment.id) ? current : [data.payment, ...current]);
      setPaying(null);
      setNotice(`Déclaration enregistrée (${data.payment.reference}). GTV vérifie l’encaissement : le reçu et le statut « Payée » seront disponibles après validation.`);
      void load();
    } catch (err) {
      setError(errorMessage(err, 'Déclaration impossible.'));
      void load();
    } finally {
      setBusy(false);
    }
  };

  const saveCompany = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { data } = await portalApi.updateCompany({ ...company!, consentMarketing: consent });
      setMe((current) => current && { ...current, client: data });
      setNotice('Vos coordonnées ont été mises à jour.');
    } catch (err) {
      setError(errorMessage(err, 'Enregistrement impossible.'));
    } finally {
      setBusy(false);
    }
  };

  const s = me?.summary;
  const missing = me ? CLIENT_COLUMNS.filter(([key]) => !me.client[key]).map(([, label]) => label) : [];
  const pending = quotes.filter((q) => q.canDecide);

  return (
    <div className="gtv-shell min-h-screen">
      <header className="gtv-topbar sticky top-0 z-40 flex min-h-[68px] flex-wrap items-center gap-3 px-4 py-2 sm:px-8">
        <Link to="/" aria-label="Accueil GTV Media Sales"><GtvLogo /></Link>
        <span className="hidden text-xs font-semibold uppercase tracking-[0.08em] text-gtv-green sm:inline">Espace client</span>
        <div className="ml-auto flex items-center gap-3">
          {me && <span className="text-sm font-semibold text-slate-700">{me.client.name}</span>}
          <button type="button" onClick={() => void logout()} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50">Se déconnecter</button>
        </div>
      </header>

      {me?.preview && (
        <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-center text-sm font-semibold text-amber-900">
          Aperçu administrateur : vous voyez l’espace de {me.client.name} en consultation seule.{' '}
          <Link to={`/clients/${me.client.id}`} className="underline">Retour à la fiche client</Link>
        </div>
      )}
      <main className={`mx-auto space-y-5 px-4 py-7 sm:px-8 ${tab === 'catalogue' ? 'max-w-6xl' : 'max-w-5xl'}`}>
        <nav className="flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
          {TABS.map(([key, label]) => {
            const badge = key === 'devis' ? pending.length : key === 'messages' ? s?.unreadMessages ?? 0 : 0;
            return (
              <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => { setNotice(null); setError(null); setParams(key === 'accueil' ? {} : { tab: key }); }}
                className={`-mb-px flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-semibold ${tab === key ? 'border-brand-600 text-brand-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
                {label}
                {badge > 0 && <span className="rounded-full bg-brand-600 px-1.5 text-2xs text-white">{badge}</span>}
              </button>
            );
          })}
        </nav>

        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}
        {!me || !s ? <Loading /> : (
          <>
            {tab === 'accueil' && (
              <div className="space-y-5">
                <h1 className="text-2xl font-semibold text-slate-900">Bonjour, {me.client.name}</h1>
                {missing.length > 0 && (
                  <Alert kind="info">Complétez votre fiche entreprise ({missing.length} information(s) à renseigner). <button type="button" className="font-semibold underline" onClick={() => setParams({ tab: 'entreprise' })}>Compléter</button></Alert>
                )}
                <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                  {[
                    ['Devis à valider', String(s.quotesPending), 'devis'],
                    ['Factures à régler', String(s.invoicesUnpaid), 'factures'],
                    ['Reste à payer', fcfa(s.balanceDue), 'factures'],
                    ['Déjà réglé', fcfa(s.totalPaid), 'paiements'],
                  ].map(([label, value, target]) => (
                    <button key={label} type="button" onClick={() => setParams({ tab: target })} className="surface-card px-4 py-4 text-left hover:ring-1 hover:ring-brand-600/30">
                      <span className="block text-2xs font-semibold uppercase tracking-wide text-slate-400">{label}</span>
                      <span className="mt-1 block text-xl font-semibold tabular-nums text-slate-900">{value}</span>
                    </button>
                  ))}
                </div>
                {s.invoicesOverdue > 0 && <Alert kind="warning">{s.invoicesOverdue} facture(s) ont dépassé leur échéance.</Alert>}
                {pending.length > 0 && (
                  <section className="surface-card p-5">
                    <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">Devis en attente de votre réponse</h2>
                    <ul className="divide-y divide-slate-100">
                      {pending.map((q) => (
                        <li key={q.id} className="flex flex-wrap items-center gap-3 py-3">
                          <span className="font-mono text-xs font-semibold text-brand-600">{q.reference}</span>
                          <span className="text-sm text-slate-700">{q.projectTitle}</span>
                          <span className="ml-auto text-sm font-semibold tabular-nums">{fcfa(q.totalTtc, q.currency)}</span>
                          <button type="button" className="btn-primary !py-1.5 text-xs" onClick={() => setOpenQuote(q)}>Consulter et répondre</button>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {s.unreadMessages > 0 && (
                  <Alert kind="info">Vous avez {s.unreadMessages} nouveau(x) message(s). <button type="button" className="font-semibold underline" onClick={() => setParams({ tab: 'messages' })}>Lire</button></Alert>
                )}
              </div>
            )}

            {tab === 'catalogue' && (
              <PortalCatalog cart={cart} onChange={setCart} onSent={(reference) => {
                setParams({ tab: 'demandes' });
                setNotice(`Votre demande ${reference} a été envoyée à GTV.`);
                void load();
              }} />
            )}

            {tab === 'devis' && (quotes.length === 0 ? <Empty title="Aucun devis" hint="Les devis envoyés par GTV apparaîtront ici." /> : (
              <ul className="space-y-3">
                <li><ExportButtons title="Mes devis" columns={PORTAL_QUOTE_COLUMNS} rows={quotes} /></li>
                {moreQuotes.visible.map((q) => (
                  <li key={q.id} className="surface-card flex flex-wrap items-center gap-3 p-4">
                    <div className="min-w-0 flex-1">
                      <p className="font-mono text-xs font-semibold text-brand-600">{q.reference} · v{q.version}</p>
                      <p className="font-semibold text-slate-800">{q.projectTitle}</p>
                      <p className="text-xs text-slate-500">Reçu le {fdatetime(q.sentAt)}{q.validUntil ? ` · valable jusqu’au ${fdate(q.validUntil)}` : ''}</p>
                    </div>
                    <span className="text-xs tabular-nums text-slate-500">HT {fcfa(q.totalHt, q.currency)} · TVA {fcfa(q.totalTva, q.currency)}</span>
                    <span className="text-sm font-semibold tabular-nums">{fcfa(q.totalTtc, q.currency)} TTC</span>
                    <QuoteStatusBadge status={q.status} />
                    <button type="button" className={q.canDecide ? 'btn-primary !py-1.5 text-xs' : 'btn-secondary !py-1.5 text-xs'} onClick={() => setOpenQuote(q)}>
                      {q.canDecide ? 'Répondre' : 'Détail'}
                    </button>
                    <PdfLink href={portalApi.quotePdfUrl(q.id)} />
                  </li>
                ))}
                <li><ShowMore more={moreQuotes} /></li>
              </ul>
            ))}

            {tab === 'factures' && (invoices.length === 0 ? <Empty title="Aucune facture" /> : (
              <div className="space-y-3">
              <ExportButtons title="Mes factures" columns={PORTAL_INVOICE_COLUMNS} rows={invoices} />
              <div className="surface-card overflow-x-auto">
                <table className="w-full min-w-[820px] text-sm">
                  <thead className="bg-slate-50 text-left text-2xs font-semibold uppercase tracking-wide text-slate-500">
                    <tr><th className="px-4 py-3">Pièce</th><th className="px-4 py-3">Date</th><th className="px-4 py-3">Échéance</th><th className="px-4 py-3 text-right">Total HT</th><th className="px-4 py-3 text-right">TVA</th><th className="px-4 py-3 text-right">Total TTC</th><th className="px-4 py-3 text-right">Reste dû</th><th className="px-4 py-3">Statut</th><th className="px-4 py-3" /></tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {moreInvoices.visible.map((i) => (
                      <tr key={i.id}>
                        <td className="px-4 py-3 font-mono text-xs font-semibold">{i.reference}{i.kind === 'CREDIT_NOTE' && <span className="block font-sans font-normal text-slate-400">Avoir sur {i.originalInvoiceReference}</span>}{i.status === 'CANCELLED' && <span className="block font-sans font-normal text-slate-400">Annulée par {invoices.find((c) => c.kind === 'CREDIT_NOTE' && c.originalInvoiceReference === i.reference)?.reference ?? 'un avoir'}</span>}</td>
                        <td className="px-4 py-3">{fdateAt(i.issueDate, i.createdAt)}</td>
                        <td className="px-4 py-3">{i.kind === 'INVOICE' ? fdate(i.dueDate) : '—'}</td>
                        <td className="px-4 py-3 text-right tabular-nums">{fcfa(i.totalHt, i.currency)}</td>
                        <td className="px-4 py-3 text-right tabular-nums">{fcfa(i.totalTva, i.currency)}</td>
                        <td className="px-4 py-3 text-right tabular-nums">{fcfa(i.totalTtc, i.currency)}</td>
                        <td className="px-4 py-3 text-right font-semibold tabular-nums">{i.kind === 'INVOICE' ? fcfa(i.balanceDue, i.currency) : '—'}</td>
                        <td className="px-4 py-3">{i.kind === 'CREDIT_NOTE' ? <Badge label="Avoir" tone="violet" /> : <InvoiceStatusBadge status={i.status} overdueDays={i.daysOverdue} />}</td>
                        <td className="px-4 py-3">
                          <div className="flex items-center justify-end gap-2">
                            {i.kind === 'INVOICE' && (i.status === 'ISSUED' || i.status === 'PARTIALLY_PAID') && (
                              pendingTotal(i.id) >= i.balanceDue
                                ? <PaymentStatusBadge status="PENDING" />
                                : <button type="button" className="btn-primary !py-1.5 text-xs" onClick={() => openPayment(i)}>Payer</button>
                            )}
                            <PdfLink href={portalApi.invoicePdfUrl(i.id)} />
                          </div>
                        </td>
                      </tr>
                    ))}
                    <ShowMore more={moreInvoices} colSpan={9} />
                  </tbody>
                </table>
                <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-500">Pour régler une facture : effectuez votre virement ou paiement Mobile Money en rappelant sa référence, puis cliquez sur « Payer » et indiquez le numéro de l’opération. La déclaration est vérifiée par GTV avant d’être comptabilisée.</p>
              </div>
              </div>
            ))}

            {tab === 'avoirs' && <PortalCreditNotes credits={invoices.filter((i) => i.kind === 'CREDIT_NOTE')} />}

            {tab === 'paiements' && (payments.length === 0 ? <Empty title="Aucun paiement enregistré" /> : (
              <ul className="surface-card divide-y divide-slate-100">
                <li className="px-5 py-3"><ExportButtons title="Mes paiements" columns={PORTAL_PAYMENT_COLUMNS} rows={payments} /></li>
                {morePayments.visible.map((p) => (
                  <li key={p.id} className={`flex flex-wrap items-center gap-3 px-5 py-3 ${p.status === 'CANCELLED' ? 'text-slate-400' : ''}`}>
                    <span className="font-mono text-xs font-semibold">{p.reference}</span>
                    <span className="text-sm">
                      {fdate(p.paidOn)} · {p.methodLabel} · facture {p.invoiceReference}
                      <span className="block text-2xs text-slate-400">
                        Déclaré le {fdatetime(p.createdAt)}
                        {p.validatedAt ? ` · validé le ${fdatetime(p.validatedAt)}` : ''}
                        {p.cancelledAt ? ` · annulé le ${fdatetime(p.cancelledAt)}` : ''}
                      </span>
                    </span>
                    <span className="ml-auto font-semibold tabular-nums">{fcfa(p.amount)}</span>
                    <PaymentStatusBadge status={p.status} cancelledAt={p.cancelledAt} />
                    {p.status === 'CONFIRMED' && <PdfLink href={portalApi.receiptUrl(p.id)} label="Reçu" />}
                  </li>
                ))}
                <li><ShowMore more={morePayments} /></li>
              </ul>
            ))}

            {tab === 'demandes' && (requests.length === 0 ? <Empty title="Aucune demande" hint="Vos demandes de devis faites sur le site apparaîtront ici." /> : (
              <ul className="surface-card divide-y divide-slate-100">
                <li className="px-5 py-3"><ExportButtons title="Mes demandes" columns={PORTAL_REQUEST_COLUMNS} rows={requests} /></li>
                {moreRequests.visible.map((r) => (
                  <li key={r.reference} className="flex flex-wrap items-center gap-3 px-5 py-3">
                    <span className="font-mono text-xs font-semibold">{r.reference}</span>
                    <span className="text-sm text-slate-700">{r.projectTitle ?? r.objective ?? 'Demande de devis'}</span>
                    <span className="text-xs text-slate-500">{fdatetime(r.submittedAt)}</span>
                    <span className="ml-auto"><Badge label={r.statusLabel} tone="blue" /></span>
                  </li>
                ))}
                <li><ShowMore more={moreRequests} /></li>
              </ul>
            ))}

            {tab === 'messages' && (
              <section className="rounded-lg shadow-sm animate-fade-in">
                <MessageThread
                  messages={messages}
                  viewer="CLIENT"
                  emptyHint="Posez votre question : votre commercial GTV vous répond ici."
                  onSend={async (body) => {
                    const { data } = await portalApi.postMessage(body);
                    setMessages((current) => appendMessage(current, data));
                  }}
                />
              </section>
            )}

            {tab === 'mot-de-passe' && me && (
              <PortalPasswordForm hasPassword={me.hasPassword} onChanged={() => setMe((current) => current && { ...current, hasPassword: true })} />
            )}

            {tab === 'entreprise' && company && (
              <form onSubmit={saveCompany} className="surface-card space-y-5 p-5">
                <p className="text-sm text-slate-500">Complétez vos informations : elles sont transmises directement à GTV et figurent sur vos prochaines factures (les factures déjà émises ne changent pas).</p>
                <BillingFieldsForm value={company} onChange={setCompany} />
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                  J’accepte de recevoir les offres commerciales de GTV Media Sales
                </label>
                <div className="flex justify-end"><button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Enregistrement…' : 'Enregistrer'}</button></div>
              </form>
            )}
          </>
        )}
      </main>

      {paying && (
        <Modal title="Déclarer un paiement" eyebrow={paying.reference}
          description={`Reste dû : ${fcfa(paying.balanceDue, paying.currency)}`}
          onClose={() => setPaying(null)} closeDisabled={busy}>
          <form onSubmit={pay} className="space-y-4">
            {error && <Alert>{error}</Alert>}
            <Field label="Montant réglé" hint="Vous pouvez déclarer un acompte ; le solde restera dû.">
              <input required inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} className="form-control" />
            </Field>
            <Field label="Mode de paiement">
              <select value={method} onChange={(e) => setMethod(e.target.value as PaymentMethod)} className="form-control">
                {CLIENT_PAYMENT_METHODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </Field>
            <Field label="Référence de l’opération (obligatoire)" hint="Numéro de virement, de transaction Mobile Money ou de chèque.">
              <input required maxLength={100} value={transactionRef} onChange={(e) => setTransactionRef(e.target.value)} className="form-control" />
            </Field>
            <p className="text-xs text-slate-500">
              En cliquant sur « Déclarer », vous informez GTV du règlement effectué. La facture ne passe à « Payée » et le reçu numéroté
              ne devient disponible qu’après vérification de l’encaissement par GTV.
            </p>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary" onClick={() => setPaying(null)} disabled={busy}>Annuler</button>
              <button type="submit" className="btn-primary" disabled={busy || !transactionRef.trim() || !amount.trim()}>
                {busy ? 'Envoi…' : 'Déclarer le paiement'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {openQuote && (
        <Modal title={`Devis ${openQuote.reference}`} eyebrow={openQuote.projectTitle}
          description={openQuote.validUntil ? `Valable jusqu’au ${fdate(openQuote.validUntil)}` : undefined}
          onClose={() => { setOpenQuote(null); setRefusing(false); }} closeDisabled={busy}>
          <div className="space-y-4">
            {error && <Alert>{error}</Alert>}
            {(openQuote.campaignStart || openQuote.campaignEnd) && (
              <p className="text-sm text-slate-600">Campagne du {fdate(openQuote.campaignStart)} au {fdate(openQuote.campaignEnd)}</p>
            )}
            <ExportButtons title={`Devis ${openQuote.reference}`} columns={quoteLineColumns(openQuote)} rows={openQuote.lines} />
            <ul className="divide-y divide-slate-100 text-sm">
              {openQuote.lines.map((l) => (
                <li key={l.id} className="flex justify-between gap-3 py-2">
                  <span>
                    <span className="font-semibold text-slate-800">{l.label}</span>
                    <span className="block text-xs text-slate-500">{[DAYPARTS[l.daypart ?? ''] ?? l.daypart, l.channel].filter(Boolean).join(' · ')} · {l.quantity} passage(s){l.discountPct ? ` · remise ${l.discountPct} %` : ''}</span>
                    {l.startDate && <span className="block text-xs text-slate-500">{periodLabel(l.startDate, l.endDate)}</span>}
                    {l.airTime && <span className="block text-xs font-semibold text-slate-600">{airTimeLabel(l.airTime, l.adBreakLabel)}</span>}
                  </span>
                  <span className="shrink-0 font-semibold tabular-nums">{fcfa(l.totalHt, openQuote.currency)}</span>
                </li>
              ))}
            </ul>
            <Totals ht={openQuote.totalHt} tvaRate={openQuote.tvaRate} tva={openQuote.totalTva} ttc={openQuote.totalTtc} currency={openQuote.currency} />
            {openQuote.conditions && <p className="whitespace-pre-line rounded-lg bg-slate-50 p-3 text-xs text-slate-600">{openQuote.conditions}</p>}
            <PdfLink href={portalApi.quotePdfUrl(openQuote.id)} label="Télécharger le PDF" />
            {openQuote.canDecide && (refusing ? (
              <div className="space-y-3 border-t border-slate-100 pt-4">
                <Field label="Motif du refus (obligatoire)">
                  <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={1000} className="form-control" placeholder="Budget, calendrier, contenu du plan…" />
                </Field>
                <div className="flex justify-end gap-2">
                  <button type="button" className="btn-secondary" onClick={() => setRefusing(false)} disabled={busy}>Retour</button>
                  <button type="button" className="btn-primary" disabled={busy || !reason.trim()} onClick={() => void decide('REFUSE')}>Confirmer le refus</button>
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-2 border-t border-slate-100 pt-4 sm:flex-row sm:justify-end">
                <button type="button" className="btn-secondary" disabled={busy} onClick={() => { setReason(''); setRefusing(true); }}>Refuser</button>
                <button type="button" className="btn-primary" disabled={busy} onClick={() => void decide('ACCEPT')}>
                  {busy ? '…' : `J’accepte ce devis (${fcfa(openQuote.totalTtc, openQuote.currency)} TTC)`}
                </button>
              </div>
            ))}
            {openQuote.canDecide && !refusing && (
              <p className="text-2xs text-slate-400">En acceptant, vous donnez votre accord sur ce devis et ses conditions. L’acceptation est horodatée et enregistrée avec votre adresse IP.</p>
            )}
            {openQuote.decisionReason && <p className="text-sm text-slate-600">Motif indiqué : {openQuote.decisionReason}</p>}
          </div>
        </Modal>
      )}
    </div>
  );
}
