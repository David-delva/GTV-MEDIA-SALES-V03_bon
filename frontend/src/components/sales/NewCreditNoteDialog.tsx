import React, { useEffect, useState } from 'react';
import { Modal } from '../ui/Modal';
import { confirmAction } from '../ui/ConfirmDialog';
import { Alert, Field, Loading } from './SalesUi';
import { OrderFateChoice } from './OrderFateChoice';
import { invoicesApi, type InvoiceDto } from '../../services/salesApi';
import { errorMessage, fcfa, fdateAt } from '../../utils/salesFormat';

/** Émission d'un avoir depuis la liste : seule une facture sans paiement peut être annulée. */
export function NewCreditNoteDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const [invoices, setInvoices] = useState<InvoiceDto[] | null>(null);
  const [invoiceId, setInvoiceId] = useState('');
  const [reason, setReason] = useState('');
  const [cancelOrder, setCancelOrder] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    invoicesApi.list({ unpaid: true })
      .then(({ data }) => setInvoices(data.filter((i) => i.kind === 'INVOICE' && i.status === 'ISSUED')))
      .catch((err) => { setInvoices([]); setError(errorMessage(err, 'Factures indisponibles.')); });
  }, []);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const invoice = invoices?.find((i) => i.id === invoiceId);
    if (!invoice) return;
    if (!(await confirmAction({
      title: 'Confirmer l’avoir',
      message: `La facture ${invoice.reference} (${fcfa(invoice.totalTtc, invoice.currency)}) sera annulée${cancelOrder ? ', ainsi que la commande (places libérées)' : ''}. Cette action est définitive.`,
      confirmLabel: 'Émettre l’avoir',
    }))) return;
    setSaving(true);
    setError(null);
    try {
      const { data } = await invoicesApi.creditNote(invoice.id, reason.trim(), cancelOrder);
      onCreated(data.id);
    } catch (err) {
      setError(errorMessage(err, 'L’avoir n’a pas pu être émis.'));
      setSaving(false);
    }
  };

  return (
    <Modal title="Nouvel avoir" eyebrow="Avoirs" onClose={onClose} closeDisabled={saving}
      description="L’avoir annule entièrement une facture.">
      {!invoices ? <Loading /> : (
        <form onSubmit={(event) => void submit(event)} className="space-y-4">
          {error && <Alert>{error}</Alert>}
          {invoices.length === 0 ? (
            <Alert kind="info">Aucune facture ne peut être annulée : il faut une facture « À payer », sans paiement. Pour une facture réglée, annulez d’abord ses paiements depuis sa fiche.</Alert>
          ) : (
            <>
              <Field label="Facture à annuler">
                <select required value={invoiceId} onChange={(e) => { setInvoiceId(e.target.value); setCancelOrder(false); }} className="form-control">
                  <option value="">— Choisir une facture —</option>
                  {invoices.map((i) => (
                    <option key={i.id} value={i.id}>{i.reference} · {i.clientName} · {fcfa(i.totalTtc, i.currency)} · {fdateAt(i.issueDate, i.createdAt)}</option>
                  ))}
                </select>
              </Field>
              <Field label="Motif (obligatoire)" hint="Imprimé sur l’avoir et visible par le client.">
                <textarea required minLength={3} maxLength={500} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} className="form-control" />
              </Field>
            </>
          )}
          {invoices.find((i) => i.id === invoiceId)?.quoteId && <OrderFateChoice cancel={cancelOrder} onChange={setCancelOrder} />}
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Fermer</button>
            {invoices.length > 0 && (
              <button type="submit" className="btn-primary" disabled={saving || !invoiceId || reason.trim().length < 3}>{saving ? 'Émission…' : 'Émettre l’avoir'}</button>
            )}
          </div>
        </form>
      )}
    </Modal>
  );
}
