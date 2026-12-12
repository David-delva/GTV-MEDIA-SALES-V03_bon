import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { GtvLogo } from '../components/ui/AppShell';
import { Modal } from '../components/ui/Modal';
import { BillingFieldsForm, toBillingForm } from '../components/sales/BillingFieldsForm';
import type { BillingForm } from '../components/sales/BillingFieldsForm';
import { EMPTY_CART, PortalCatalog } from '../components/portal/PortalCatalog';
import { clearDraft, hasDraftSelection, loadDraft } from '../utils/campaignDraft';
import { MessageThread } from '../components/sales/MessageThread';
import { Alert, Field, Loading, PdfLink, Totals } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { Avatar } from '../components/ui/ListKit';
import { PortalCredits, PortalHeading, PortalHome, PortalManagerCard, PortalInvoices, PortalPayments, PortalQuotes, PortalRequests } from '../components/portal/PortalViews';
import { quoteLineColumns } from '../utils/exportColumns';
import { CLIENT_COLUMNS } from '../utils/clientFields';
import { ApiError } from '../services/api';
import { appendMessage, CLIENT_PAYMENT_METHODS, portalApi } from '../services/salesApi';
import type { MessageDto, PortalInvoiceDto, PaymentMethod, PortalMeDto, PortalPaymentDto, PortalQuoteDto, PortalRequestDto } from '../services/salesApi';
import { airTimeLabel, periodLabel, DAYPARTS, errorMessage, fcfa, fdate } from '../utils/salesFormat';
import { PortalAccount } from '../components/portal/PortalAccount';

const TABS = [
  ['accueil', 'Accueil'], ['catalogue', 'Catalogue'], ['devis', 'Devis'], ['factures', 'Factures'], ['avoirs', 'Avoirs'], ['paiements', 'Paiements'],
  ['demandes', 'Demandes'], ['messages', 'Messages'], ['entreprise', 'Mon entreprise'],
  ['compte', 'Mon compte'],
] as const;

/** Regroupement des onglets dans la colonne de navigation (grand écran). */
const NAV_GROUPS: Array<[string, string[]]> = [
  ['Mon activité', ['accueil', 'catalogue', 'demandes']],
  ['Documents', ['devis', 'factures', 'avoirs', 'paiements']],
  ['Échanges', ['messages']],
  ['Mon compte', ['entreprise', 'compte']],
];

const REFRESH_MS = 3000; // délai maximal avant l’apparition d’un nouveau document

export function PortalPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { docId } = useParams<{ docId?: string }>();
  const [params, setParams] = useSearchParams();
  const rawTab = params.get('tab') ?? 'accueil';
  const tab = rawTab === 'mot-de-passe' ? 'compte' : rawTab; // anciens liens
  const deepLinkDone = useRef(false);
  const [me, setMe] = useState<PortalMeDto | null>(null);
  const [quotes, setQuotes] = useState<PortalQuoteDto[]>([]);
  const [invoices, setInvoices] = useState<PortalInvoiceDto[]>([]);
  const [payments, setPayments] = useState<PortalPaymentDto[]>([]);
  const [requests, setRequests] = useState<PortalRequestDto[]>([]);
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
    if (err instanceof ApiError && err.status === 401) {
      // Session absente ou expirée : connexion, puis retour sur la page demandée (lien d'un e-mail).
      const here = `${location.pathname}${location.search}`;
      const next = here === '/espace-client' ? '' : `?next=${encodeURIComponent(here)}`;
      navigate(`/espace-client/connexion${next}`, { replace: true });
    } else setError(errorMessage(err, 'Chargement impossible.'));
  }, [navigate, location.pathname, location.search]);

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

  // Arrivée depuis le parcours annonceur (/campagne) : avis transmis par la navigation.
  useEffect(() => {
    const sent = (location.state as { notice?: string } | null)?.notice;
    if (sent) setNotice(sent);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Sélection composée sur /campagne avant connexion : reprise dans le panier du catalogue.
  const draftTaken = useRef(false);
  useEffect(() => {
    if (!me || me.preview || draftTaken.current || docId) return;
    draftTaken.current = true;
    const draft = loadDraft();
    if (!hasDraftSelection(draft) || !draft) return;
    const { sectorCode: _sector, ...brief } = draft.brief;
    setCart({ quantities: draft.quantities, breaks: draft.breaks, form: { ...EMPTY_CART.form, ...brief, message: draft.message } });
    clearDraft();
    if (tab === 'accueil') setParams({ tab: 'catalogue' });
    setNotice('La sélection composée sur le parcours annonceur a été reprise dans votre panier : vérifiez-la puis envoyez votre demande.');
  }, [me]); // eslint-disable-line react-hooks/exhaustive-deps

  // Lien d’un e-mail (/espace-client/devis/:id ou /factures/:id) : ouvre le bon onglet et le document.
  useEffect(() => {
    if (!docId || !me || deepLinkDone.current) return;
    deepLinkDone.current = true;
    const isQuote = location.pathname.startsWith('/espace-client/devis/');
    if (isQuote) {
      const found = quotes.find((q) => q.id === docId);
      if (found) setOpenQuote(found);
      else setError('Ce devis n’est pas disponible dans l’espace de cette entreprise.');
    } else {
      const found = invoices.find((i) => i.id === docId);
      if (found) setNotice(`Facture ${found.reference} : reste dû ${fcfa(found.balanceDue, found.currency)}. Téléchargez-la ou déclarez votre paiement ci-dessous.`);
      else setError('Cette facture n’est pas disponible dans l’espace de cette entreprise.');
    }
    navigate(`/espace-client?tab=${isQuote ? 'devis' : 'factures'}`, { replace: true });
  }, [docId, me, quotes, invoices]); // eslint-disable-line react-hooks/exhaustive-deps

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
  const credits = invoices.filter((i) => i.kind === 'CREDIT_NOTE');
  const go = (key: string) => { setNotice(null); setError(null); setParams(key === 'accueil' ? {} : { tab: key }); };
  const badgeOf = (key: string) => key === 'devis' ? pending.length : key === 'messages' ? s?.unreadMessages ?? 0
    : key === 'factures' ? s?.invoicesOverdue ?? 0 : key === 'entreprise' ? missing.length : 0;
  const current = TABS.find(([key]) => key === tab) ?? TABS[0];

  return (
    <div className="gtv-shell min-h-screen">
      <header className="gtv-topbar sticky top-0 z-40 flex min-h-[64px] items-center gap-3 px-4 py-2 sm:px-8">
        <Link to="/" aria-label="Accueil GTV Media Sales"><GtvLogo /></Link>
        <span className="hidden border-l border-slate-200 pl-3 text-xs font-semibold uppercase tracking-[0.12em] text-gtv-green sm:inline">Espace client</span>
        <div className="ml-auto flex items-center gap-3">
          {me && (
            <span className="hidden items-center gap-2 sm:flex">
              <Avatar name={me.user?.fullName || me.client.name} size="sm" />
              <span className="min-w-0 leading-tight">
                {me.user && <span className="block max-w-[200px] truncate text-sm font-semibold text-slate-800">{me.user.fullName || me.user.email}</span>}
                <span className={`block max-w-[200px] truncate ${me.user ? 'text-xs text-slate-500' : 'text-sm font-semibold text-slate-700'}`}>{me.client.name}</span>
              </span>
            </span>
          )}
          <button type="button" onClick={() => void logout()} className="btn-secondary !py-1.5 text-xs">{me?.preview ? 'Quitter l’aperçu' : 'Se déconnecter'}</button>
        </div>
      </header>

      {me?.preview && (
        <div className="border-b border-warning-200 bg-warning-50 px-4 py-2 text-center text-sm font-semibold text-warning-900">
          Aperçu administrateur : vous voyez l’espace de {me.client.name} en consultation seule.{' '}
          <Link to={`/clients/${me.client.id}`} className="underline">Retour à la fiche client</Link>
        </div>
      )}

      <div className="mx-auto grid w-full max-w-7xl gap-6 px-4 py-6 sm:px-8 lg:grid-cols-[220px_minmax(0,1fr)] lg:py-8">
        {/* Navigation : barre horizontale sur mobile, colonne groupée sur grand écran. */}
        <nav aria-label="Espace client" className="lg:sticky lg:top-24 lg:self-start">
          <div className="-mx-4 flex gap-1 overflow-x-auto border-b border-slate-200 px-4 pb-px lg:hidden" role="tablist">
            {TABS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => go(key)}
                className={`-mb-px flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-semibold ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
                {label}
                {badgeOf(key) > 0 && <span className="rounded-full bg-brand-600 px-1.5 text-2xs text-white">{badgeOf(key)}</span>}
              </button>
            ))}
          </div>
          <div className="hidden space-y-5 lg:block">
            {NAV_GROUPS.map(([group, keys]) => (
              <div key={group}>
                <p className="mb-1.5 px-3 text-2xs font-semibold uppercase tracking-[0.12em] text-slate-400">{group}</p>
                <ul className="space-y-0.5">
                  {keys.map((key) => {
                    const label = TABS.find(([k]) => k === key)![1];
                    const active = tab === key;
                    const badge = badgeOf(key);
                    return (
                      <li key={key}>
                        <button type="button" aria-current={active ? 'page' : undefined} onClick={() => go(key)}
                          className={`relative flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm font-medium transition-colors ${active ? 'bg-white text-brand-700 shadow-sm ring-1 ring-slate-200' : 'text-slate-600 hover:bg-white/70 hover:text-slate-900'}`}>
                          {active && <span aria-hidden="true" className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-brand-600" />}
                          <span className="flex-1">{label}</span>
                          {badge > 0 && <span className={`rounded-full px-1.5 text-2xs font-semibold ${key === 'entreprise' ? 'bg-slate-100 text-slate-500' : key === 'factures' ? 'bg-danger-50 text-danger-700' : 'bg-brand-600 text-white'}`}>{badge}</span>}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
            {me && !me.preview && (
              <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs text-slate-500">
                Une question ? <button type="button" className="font-semibold text-brand-600 hover:underline" onClick={() => go('messages')}>Écrivez à votre commercial</button>, il vous répond ici.
              </div>
            )}
          </div>
        </nav>

        <main key={current[0]} className="min-w-0 space-y-5 animate-fade-in">
          {error && <Alert>{error}</Alert>}
          {notice && <Alert kind="success">{notice}</Alert>}
          {!me || !s ? <Loading /> : (
            <>
              {tab === 'accueil' && (
                <PortalHome me={me} quotes={quotes} invoices={invoices} payments={payments} missing={missing} go={go}
                  onOpenQuote={setOpenQuote} onPay={openPayment} pendingTotal={pendingTotal} />
              )}

              {tab === 'catalogue' && (
                <>
                  <PortalHeading eyebrow="Mon activité" title="Catalogue des offres">Composez votre panier parmi les offres de la grille en vigueur, puis envoyez votre demande : votre commercial vous répond par un devis.</PortalHeading>
                  <PortalCatalog cart={cart} onChange={setCart} onSent={(reference) => {
                    setParams({ tab: 'demandes' });
                    setNotice(`Votre demande ${reference} a été envoyée à GTV.`);
                    void load();
                  }} />
                </>
              )}

              {tab === 'devis' && <PortalQuotes quotes={quotes} onOpen={setOpenQuote} />}
              {tab === 'factures' && <PortalInvoices me={me} invoices={invoices} onPay={openPayment} pendingTotal={pendingTotal} />}
              {tab === 'avoirs' && <PortalCredits credits={credits} />}
              {tab === 'paiements' && <PortalPayments payments={payments} />}
              {tab === 'demandes' && <PortalRequests requests={requests} onNew={() => go('catalogue')} />}

              {tab === 'messages' && (
                <>
                  <PortalHeading eyebrow="Échanges" title="Messages">Votre fil de discussion avec l’équipe commerciale GTV : questions, documents, suivi de campagne.</PortalHeading>
                  <PortalManagerCard manager={me.accountManager} />
                  <section className="surface-card overflow-hidden">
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
                </>
              )}

              {tab === 'entreprise' && company && (
                <>
                  <PortalHeading eyebrow="Mon compte" title="Mon entreprise">Ces informations sont transmises à GTV et figurent sur vos prochaines factures. Les factures déjà émises ne changent pas.</PortalHeading>
                  <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_280px]">
                    <form onSubmit={saveCompany} className="surface-card overflow-hidden">
                      <div className="space-y-5 p-5"><BillingFieldsForm value={company} onChange={setCompany} /></div>
                      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50/60 px-5 py-3">
                        <label className="flex items-center gap-2 text-sm text-slate-700">
                          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                          J’accepte de recevoir les offres commerciales de GTV Media Sales
                        </label>
                        <button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Enregistrement…' : 'Enregistrer'}</button>
                      </div>
                    </form>
                    <aside className="surface-card space-y-3 p-5">
                      <div className="flex items-center gap-3">
                        <Avatar name={me.client.name} />
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-slate-900">{me.client.name}</p>
                          <p className="text-xs text-slate-500">Fiche client GTV</p>
                        </div>
                      </div>
                      {missing.length === 0
                        ? <p className="rounded-md bg-success-50 px-3 py-2 text-xs font-semibold text-success-700">Fiche complète</p>
                        : (
                          <div className="text-xs text-slate-600">
                            <p className="mb-1.5 font-semibold text-warning-700">{missing.length} information(s) à compléter</p>
                            <ul className="list-inside list-disc space-y-0.5 text-slate-500">{missing.map((m) => <li key={m}>{m}</li>)}</ul>
                          </div>
                        )}
                    </aside>
                  </div>
                </>
              )}

              {tab === 'compte' && (
                <PortalAccount readOnly={me.preview} onProfileChange={(fullName) => setMe((cur) => cur && cur.user ? { ...cur, user: { ...cur.user, fullName } } : cur)} />
              )}
            </>
          )}
        </main>
      </div>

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
