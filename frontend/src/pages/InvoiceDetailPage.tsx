import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { Modal } from '../components/ui/Modal';
import { Alert, Badge, Field, InvoiceStatusBadge, Loading, PaymentStatusBadge, PdfLink, SectionTitle, Totals } from '../components/sales/SalesUi';
import { OrderFateChoice } from '../components/sales/OrderFateChoice';
import { ExportButtons } from '../components/ui/TableTools';
import { invoiceLineColumns, PAYMENT_COLUMNS } from '../utils/exportColumns';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { useAuthStore } from '../store/authStore';
import { invoicesApi, PAYMENT_METHODS, paymentsApi } from '../services/salesApi';
import type { InvoiceDetailDto, PartySnapshot, PaymentMethod } from '../services/salesApi';
import { errorMessage, fcfa, fdate, fdatetime, todayIso, fdateAt } from '../utils/salesFormat';
import { Fcfa } from '../components/ui/FormInputs';

const NEEDS_REF: PaymentMethod[] = ['TRANSFER', 'CHEQUE', 'AIRTEL_MONEY', 'MOOV_MONEY'];

function Party({ title, info }: { title: string; info: PartySnapshot }) {
  return (
    <div>
      <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">{title}</p>
      <p className="font-bold text-slate-800">{info.legalName || info.name}</p>
      {info.address && <p className="text-xs text-slate-600">{info.address}</p>}
      <p className="text-xs text-slate-600">{[info.city, info.country].filter(Boolean).join(', ')}</p>
      {(info.taxId || info.rccm) && <p className="text-xs text-slate-500">{[info.taxId && `NIF ${info.taxId}`, info.rccm && `RCCM ${info.rccm}`].filter(Boolean).join(' · ')}</p>}
      {info.email && <p className="text-xs text-slate-500">{info.email}</p>}
    </div>
  );
}

export function InvoiceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const role = useAuthStore((s) => s.user?.role);
  const canWrite = role === 'ADMIN' || role === 'COMMERCIAL';
  const isAdmin = role === 'ADMIN';
  const [invoice, setInvoice] = useState<InvoiceDetailDto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [payOpen, setPayOpen] = useState(false);
  const [creditOpen, setCreditOpen] = useState(false);
  const [creditAmount, setCreditAmount] = useState('');
  const [cancelOrder, setCancelOrder] = useState(false);
  const [cancelId, setCancelId] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const [form, setForm] = useState({ amount: '', paidOn: todayIso(), method: 'TRANSFER' as PaymentMethod, transactionRef: '', notes: '' });

  const load = useCallback(async () => {
    try {
      setInvoice((await invoicesApi.get(id!)).data);
    } catch (err) {
      setError(errorMessage(err, 'Facture introuvable.'));
    }
  }, [id]);

  useEffect(() => { void load(); }, [load]);
  // Le paiement fait par le client apparaît sans recharger la page.
  useAutoRefresh(() => { invoicesApi.get(id!).then(({ data }) => setInvoice(data)).catch(() => undefined); }, 3000);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(false);
    }
  };

  const openPayment = () => {
    setForm({ amount: String(invoice!.balanceDue), paidOn: todayIso(), method: 'TRANSFER', transactionRef: '', notes: '' });
    setError(null);
    setPayOpen(true);
  };

  const submitPayment = (event: React.FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const amount = Number(form.amount.replace(/\s/g, '').replace(',', '.'));
      if (!amount || amount <= 0) throw new Error('Montant invalide.');
      if (amount > invoice!.balanceDue) throw new Error(`Le montant dépasse le reste à payer (${fcfa(invoice!.balanceDue)}).`);
      if (NEEDS_REF.includes(form.method) && !form.transactionRef.trim()) throw new Error('Indiquez la référence (n° de chèque, de virement ou de transaction).');
      const { data } = await invoicesApi.addPayment(invoice!.id, {
        amount, paidOn: form.paidOn, method: form.method,
        transactionRef: form.transactionRef.trim() || undefined, notes: form.notes.trim() || undefined,
      });
      setPayOpen(false);
      setNotice(`Paiement enregistré : reçu ${data.reference}${invoice!.billingSnapshot.email ? ' envoyé au client par e-mail' : ''}. Le reçu est téléchargeable ci-dessous.`);
      await load();
    });
  };

  const sendToClient = () => run(async () => {
    const { data } = await invoicesApi.send(invoice!.id);
    setInvoice(data);
    if (data.kind === 'CREDIT_NOTE') {
      setNotice(data.emailSent ? `Avoir envoyé à ${data.billingSnapshot.email} avec son PDF.` : 'Avoir marqué comme remis : la fiche client n’a pas d’adresse e-mail.');
      return;
    }
    setNotice(data.emailSent
      ? `Facture envoyée à ${data.billingSnapshot.email} avec son PDF : le client peut la consulter et la régler (reçu envoyé à chaque paiement).`
      : "Facture marquée comme remise. Aucun e-mail n'a été expédié : la fiche client n'a pas d'adresse e-mail (remettez le PDF au client).");
  });

  const submitCredit = () => run(async () => {
    const raw = creditAmount.replace(/\s/g, '').replace(',', '.');
    const amountValue = raw ? Number(raw) : undefined;
    if (raw && (!amountValue || amountValue <= 0)) throw new Error('Montant d’avoir invalide.');
    if (amountValue && amountValue > invoice!.totalTtc) throw new Error(`L’avoir dépasse le montant de la facture (${fcfa(invoice!.totalTtc, invoice!.currency)}).`);
    const { data } = await invoicesApi.creditNote(invoice!.id, reason, cancelOrder, amountValue);
    setCreditOpen(false);
    navigate(`/factures/${data.id}`);
  });

  const submitCancel = () => run(async () => {
    await paymentsApi.cancel(cancelId!, reason);
    setCancelId(null);
    setNotice('Paiement annulé : le reste dû a été recalculé.');
    await load();
  });

  const confirmPayment = (paymentId: string) => run(async () => {
    await paymentsApi.confirm(paymentId);
    setNotice('Paiement validé : la facture et le reçu sont mis à jour, le client est notifié.');
    await load();
  });

  if (!invoice) {
    return (
      <AppShell eyebrow="Facture" title="Facture">
        <main className="mx-auto max-w-5xl px-5 py-7 lg:px-8">{error ? <Alert>{error}</Alert> : <Loading />}</main>
      </AppShell>
    );
  }

  const isCredit = invoice.kind === 'CREDIT_NOTE';
  const payable = !isCredit && (invoice.status === 'ISSUED' || invoice.status === 'PARTIALLY_PAID');
  const activePayments = invoice.payments.filter((p) => !p.cancelledAt);
  const cancelTarget = invoice.payments.find((p) => p.id === cancelId);

  return (
    <AppShell eyebrow={isCredit ? 'Avoir' : 'Facture'} title={invoice.reference}>
      <main className="mx-auto max-w-5xl space-y-5 px-5 py-7 lg:px-8">
        <div className="flex flex-wrap items-center gap-3">
          <Link to="/factures" className="text-sm font-semibold text-slate-500 hover:text-slate-800">← Factures</Link>
          <span className="ml-auto" />
          {isCredit ? <Badge label="Avoir" tone="violet" /> : <InvoiceStatusBadge status={invoice.status} overdueDays={invoice.daysOverdue} />}
          <PdfLink href={invoicesApi.pdfUrl(invoice.id)} label="Voir le PDF" />
        </div>
        {error && !payOpen && !creditOpen && !cancelId && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}

        {canWrite && invoice.status !== 'CANCELLED' && (
          <section className="surface-card flex flex-wrap items-center gap-3 p-5">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-bold text-slate-800">{isCredit ? (invoice.sentAt ? 'Avoir envoyé au client' : 'Avoir prêt à être envoyé') : (invoice.sentAt ? 'Facture envoyée au client' : 'Facture prête à être envoyée')}</p>
              <p className="text-xs text-slate-500">
                {invoice.sentAt
                  ? `Dernier envoi le ${fdatetime(invoice.sentAt)}${invoice.billingSnapshot.email ? ` à ${invoice.billingSnapshot.email}` : ''}.`
                  : invoice.billingSnapshot.email
                    ? `Envoi à ${invoice.billingSnapshot.email} avec le PDF en pièce jointe.`
                    : "Aucune adresse e-mail sur la fiche client : l'envoi marquera la pièce comme remise en main propre."}
              </p>
            </div>
            <button type="button" className={invoice.sentAt ? 'btn-secondary' : 'btn-primary'} disabled={busy} onClick={() => void sendToClient()}>
              {busy ? 'Envoi…' : invoice.sentAt ? 'Renvoyer au client' : 'Envoyer au client'}
            </button>
          </section>
        )}

        <section className="surface-card grid gap-5 p-5 sm:grid-cols-3">
          <Party title="Émetteur" info={invoice.sellerSnapshot} />
          <Party title="Client facturé" info={invoice.billingSnapshot} />
          <div className="text-xs text-slate-600">
            <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">Références</p>
            <p>Émise le {fdateAt(invoice.issueDate, invoice.createdAt)} par {invoice.createdByName}</p>
            {!isCredit && <p>Échéance : <strong>{fdate(invoice.dueDate)}</strong></p>}
            {invoice.quoteId && <p>Devis : <Link to={`/devis/${invoice.quoteId}`} className="text-[#0055B8] hover:underline">{invoice.quoteReference}</Link></p>}
            {invoice.originalInvoiceId && <p>Annule la facture <Link to={`/factures/${invoice.originalInvoiceId}`} className="text-[#0055B8] hover:underline">{invoice.originalInvoiceReference}</Link></p>}
            {invoice.creditNotes.map((c) => <p key={c.id}>Annulée par l’avoir <Link to={`/factures/${c.id}`} className="text-[#0055B8] hover:underline">{c.reference}</Link></p>)}
            {invoice.notes && <p className="mt-1 italic">{invoice.notes}</p>}
          </div>
        </section>

        <section className="surface-card p-5">
          <SectionTitle action={<ExportButtons title={`Détail ${invoice.reference}`} columns={invoiceLineColumns(invoice)} rows={invoice.lines} />}>Détail</SectionTitle>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-sm">
              <thead className="text-left text-[11px] font-bold uppercase tracking-wide text-slate-400">
                <tr><th className="py-2 pr-3">Désignation</th><th className="py-2 pr-3 text-right">Qté</th><th className="py-2 pr-3 text-right">P.U. HT</th><th className="py-2 pr-3 text-right">Remise</th><th className="py-2 text-right">Total HT</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {invoice.lines.map((l) => (
                  <tr key={l.id}>
                    <td className="py-2.5 pr-3 text-slate-800">{l.label}</td>
                    <td className="py-2.5 pr-3 text-right">{l.quantity}</td>
                    <td className="py-2.5 pr-3 text-right tabular-nums">{fcfa(l.unitPriceHt, invoice.currency)}</td>
                    <td className="py-2.5 pr-3 text-right">{l.discountPct ? `${l.discountPct} %` : '—'}</td>
                    <td className="py-2.5 text-right font-semibold tabular-nums">{fcfa(l.totalHt, invoice.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4">
            <Totals ht={invoice.totalHt} tvaRate={invoice.tvaRate} tva={invoice.totalTva} ttc={invoice.totalTtc} currency={invoice.currency}
              extra={isCredit ? [] : [['Déjà réglé', fcfa(invoice.amountPaid, invoice.currency)], ['Reste à payer', fcfa(invoice.balanceDue, invoice.currency), true]]} />
          </div>
        </section>

        {!isCredit && (
          <section className="surface-card p-5">
            <SectionTitle action={isAdmin && payable ? <button type="button" className="btn-primary" onClick={openPayment}>Régulariser un paiement</button> : undefined}>
              Paiements ({activePayments.length})
            </SectionTitle>
            <ExportButtons title={`Paiements ${invoice.reference}`} columns={PAYMENT_COLUMNS} rows={invoice.payments} className="mb-2" />
            {payable && <p className="mb-2 text-xs text-slate-500">Le client déclare ses paiements depuis son espace client. Une déclaration reste « en attente » jusqu’à sa validation comptable ci-dessous.</p>}
            {invoice.payments.length === 0 ? (
              <p className="text-sm text-slate-500">Aucun paiement enregistré pour cette facture.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {invoice.payments.map((p) => (
                  <li key={p.id} className="flex flex-wrap items-center gap-3 py-3">
                    <div className={`min-w-0 flex-1 ${p.cancelledAt ? 'text-slate-400' : ''}`}>
                      <p className="text-sm font-semibold"><span className="font-mono text-xs">{p.reference}</span> · {fcfa(p.amount, invoice.currency)}</p>
                      <p className="text-xs text-slate-500">
                        {fdate(p.paidOn)} · {p.methodLabel}{p.transactionRef ? ` · réf. ${p.transactionRef}` : ''} · {p.receivedByName} · déclaré le {fdatetime(p.createdAt)}
                      </p>
                      {p.status === 'CONFIRMED' && p.validatedByName && (
                        <p className="text-xs text-emerald-700">Validé le {fdatetime(p.validatedAt)} par {p.validatedByName}.</p>
                      )}
                      {p.cancelledAt && <p className="text-xs text-red-600">Annulé le {fdatetime(p.cancelledAt)} par {p.cancelledByName} : {p.cancelReason}</p>}
                    </div>
                    <PaymentStatusBadge status={p.status} cancelledAt={p.cancelledAt} />
                    {p.status === 'CONFIRMED' && <PdfLink href={paymentsApi.receiptUrl(p.id)} label="Reçu" />}
                    {isAdmin && p.status === 'PENDING' && (
                      <button type="button" disabled={busy} onClick={() => void confirmPayment(p.id)} className="btn-primary !py-1.5 text-xs">
                        Valider l’encaissement
                      </button>
                    )}
                    {isAdmin && !p.cancelledAt && (
                      <button type="button" onClick={() => { setReason(''); setError(null); setCancelId(p.id); }} className="text-xs font-bold text-slate-500 hover:text-red-600">
                        {p.status === 'PENDING' ? 'Rejeter' : 'Annuler'}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {isAdmin && invoice.status !== 'CANCELLED' && !isCredit && (
              <div className="mt-4 border-t border-slate-100 pt-4">
                <button type="button" onClick={() => { setReason(''); setError(null); setCancelOrder(false); setCreditAmount(''); setCreditOpen(true); }} className="text-xs font-bold text-slate-500 hover:text-red-600">
                  Émettre un avoir sur cette facture…
                </button>
              </div>
            )}
          </section>
        )}
      </main>

      {payOpen && (
        <Modal title="Régulariser un paiement" eyebrow={invoice.reference} description={`Reste à payer : ${fcfa(invoice.balanceDue, invoice.currency)}`} onClose={() => setPayOpen(false)} closeDisabled={busy}>
          <form onSubmit={submitPayment} className="space-y-4">
            {error && <Alert>{error}</Alert>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Montant reçu">
                <Fcfa><input inputMode="decimal" data-kind="number" required value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} className="form-control !pr-14" /></Fcfa>
              </Field>
              <Field label="Date du paiement">
                <input type="date" required max={todayIso()} value={form.paidOn} onChange={(e) => setForm({ ...form, paidOn: e.target.value })} className="form-control" />
              </Field>
              <Field label="Mode de paiement">
                <select value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value as PaymentMethod })} className="form-control">
                  {PAYMENT_METHODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </Field>
              <Field label={NEEDS_REF.includes(form.method) ? 'Référence (obligatoire)' : 'Référence (facultatif)'}>
                <input value={form.transactionRef} maxLength={100} onChange={(e) => setForm({ ...form, transactionRef: e.target.value })} className="form-control" placeholder="N° de chèque, virement, transaction…" />
              </Field>
            </div>
            <Field label="Note interne (facultatif)">
              <input value={form.notes} maxLength={500} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="form-control" />
            </Field>
            <p className="text-xs text-slate-500">Un reçu numéroté est généré et envoyé au client par e-mail si sa fiche a une adresse.</p>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary" onClick={() => setPayOpen(false)} disabled={busy}>Annuler</button>
              <button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Enregistrement…' : 'Enregistrer et générer le reçu'}</button>
            </div>
          </form>
        </Modal>
      )}

      {(creditOpen || cancelId) && (
        <Modal
          title={creditOpen ? 'Émettre un avoir' : cancelTarget?.status === 'PENDING' ? 'Rejeter la déclaration' : 'Annuler le paiement'}
          description={creditOpen
            ? 'Un avoir total annule la facture ; un avoir partiel réduit le reste dû sans toucher aux paiements encaissés (pièce comptable définitive).'
            : cancelTarget?.status === 'PENDING'
              ? 'La déclaration du client sera marquée rejetée ; la facture reste due et aucun reçu n’est émis.'
              : 'Le paiement reste visible, marqué annulé, et son reçu porte la mention ANNULÉ.'}
          onClose={() => { setCreditOpen(false); setCancelId(null); }}
          closeDisabled={busy}
        >
          {error && <div className="mb-3"><Alert>{error}</Alert></div>}
          <Field label="Motif (obligatoire)">
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={500} className="form-control" />
          </Field>
          {creditOpen && (
            <div className="mt-3">
              <Field label="Montant TTC de l’avoir" hint={`Laisser vide pour annuler toute la facture (${fcfa(invoice.totalTtc, invoice.currency)}).`}>
                <Fcfa><input inputMode="decimal" data-kind="number" value={creditAmount} onChange={(e) => setCreditAmount(e.target.value)} className="form-control !pr-14" /></Fcfa>
              </Field>
            </div>
          )}
          {creditOpen && invoice.quoteId && <div className="mt-3"><OrderFateChoice cancel={cancelOrder} onChange={setCancelOrder} /></div>}
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => { setCreditOpen(false); setCancelId(null); }}>Retour</button>
            <button type="button" className="btn-primary" disabled={busy || reason.trim().length < 3}
              onClick={() => void (creditOpen ? submitCredit() : submitCancel())}>
              {busy ? '…' : creditOpen ? 'Émettre l’avoir' : cancelTarget?.status === 'PENDING' ? 'Rejeter la déclaration' : 'Annuler le paiement'}
            </button>
          </div>
        </Modal>
      )}
    </AppShell>
  );
}
