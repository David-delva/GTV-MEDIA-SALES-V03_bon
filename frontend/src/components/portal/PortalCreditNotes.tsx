import React from 'react';
import { Empty, PdfLink } from '../sales/SalesUi';
import { portalApi, type PortalInvoiceDto } from '../../services/salesApi';
import { fcfa, fdateAt } from '../../utils/salesFormat';

/** Espace client : les avoirs reçus, avec la facture annulée, le motif et le PDF. */
export function PortalCreditNotes({ credits }: { credits: PortalInvoiceDto[] }) {
  if (credits.length === 0) {
    return <Empty title="Aucun avoir" hint="Si GTV annule une de vos factures, l’avoir correspondant apparaîtra ici." />;
  }
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">Un avoir annule une facture : vous n’avez rien à payer sur la facture concernée.</p>
      <ul className="surface-card divide-y divide-slate-100">
        {credits.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
            <div className="min-w-0 flex-1">
              <p className="font-mono text-xs font-semibold text-brand-600">{c.reference}</p>
              <p className="text-sm font-semibold text-slate-800">Annule la facture {c.originalInvoiceReference}</p>
              <p className="break-words text-xs text-slate-500">Émis le {fdateAt(c.issueDate, c.createdAt)}{c.creditReason ? ` · Motif : ${c.creditReason}` : ''}</p>
            </div>
            <span className="text-sm font-semibold tabular-nums">{fcfa(c.totalTtc, c.currency)} TTC</span>
            <PdfLink href={portalApi.invoicePdfUrl(c.id)} />
          </li>
        ))}
      </ul>
    </div>
  );
}
