// =============================================================================
// Facture / avoir présenté comme le document émis (même mise en page que le PDF).
// =============================================================================

import React from 'react';
import { Link } from 'react-router-dom';
import type { InvoiceDetailDto, PartySnapshot } from '../../services/salesApi';
import { fcfa, fdate } from '../../utils/salesFormat';

function Label({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return <p className={`text-2xs font-semibold uppercase tracking-[0.07em] text-slate-500 ${className}`}>{children}</p>;
}

function partyLines(info: PartySnapshot): string[] {
  return [
    info.address,
    [info.city, info.country].filter(Boolean).join(' '),
    [info.taxId && `NIF ${info.taxId}`, info.rccm && `RCCM ${info.rccm}`].filter(Boolean).join(' · '),
    [info.phone, info.email].filter(Boolean).join(' · '),
  ].filter(Boolean);
}

function Stamp({ label, sub, tone }: { label: string; sub: string; tone: 'green' | 'red' }) {
  const color = tone === 'green' ? 'border-success-600 text-success-600' : 'border-danger-600 text-danger-600';
  return (
    <div aria-hidden="true" className={`doc-stamp inline-flex flex-col items-center rounded-lg border-2 px-5 py-1.5 ${color}`}>
      <span className="text-lg font-bold uppercase tracking-[0.08em]">{label}</span>
      <span className="text-2xs">{sub}</span>
    </div>
  );
}

export function InvoiceDocument({ invoice }: { invoice: InvoiceDetailDto }) {
  const isCredit = invoice.kind === 'CREDIT_NOTE';
  const cancelled = invoice.status === 'CANCELLED';
  const paid = !isCredit && invoice.status === 'PAID';
  const seller = invoice.sellerSnapshot;
  const buyer = invoice.billingSnapshot;
  const cur = invoice.currency;

  const meta: Array<[string, React.ReactNode]> = [['Date d’émission', fdate(invoice.issueDate)]];
  if (!isCredit) meta.push(['Échéance', fdate(invoice.dueDate)]);
  if (invoice.quoteId) meta.push(['Devis', <Link key="q" to={`/devis/${invoice.quoteId}`} className="hover:text-brand-600 hover:underline">{invoice.quoteReference}</Link>]);
  if (isCredit && invoice.originalInvoiceId) {
    meta.push(['Avoir sur facture', <Link key="o" to={`/factures/${invoice.originalInvoiceId}`} className="hover:text-brand-600 hover:underline">{invoice.originalInvoiceReference}</Link>]);
  }
  meta.push(['Devise', cur]);

  const highlight: [string, string, string] = isCredit
    ? ['Montant de l’avoir', fcfa(invoice.totalTtc, cur), `Sur la facture ${invoice.originalInvoiceReference ?? ''}`]
    : cancelled
      ? ['Montant TTC', fcfa(invoice.totalTtc, cur), 'Facture annulée par avoir']
      : paid
        ? ['Net à payer', fcfa(0, cur), 'Facture intégralement réglée']
        : ['Net à payer', fcfa(invoice.balanceDue, cur), invoice.isOverdue ? `Échue depuis ${invoice.daysOverdue} jour${invoice.daysOverdue > 1 ? 's' : ''}` : `À régler avant le ${fdate(invoice.dueDate)}`];

  const totals: Array<[string, string, 'plain' | 'total' | 'due']> = [
    ['Total HT', fcfa(invoice.totalHt, cur), 'plain'],
    [`TVA (${new Intl.NumberFormat('fr-FR').format(invoice.tvaRate)} %)`, fcfa(invoice.totalTva, cur), 'plain'],
    ['Total TTC', fcfa(invoice.totalTtc, cur), 'total'],
  ];
  if (!isCredit && !cancelled) {
    totals.push(['Déjà réglé', fcfa(invoice.amountPaid, cur), 'plain'], ['Reste à payer', fcfa(invoice.balanceDue, cur), 'due']);
  }

  return (
    <article className="doc-sheet relative overflow-hidden rounded-lg border border-slate-200 bg-white shadow-md print:border-0 print:shadow-none">
      <div className="px-6 pb-8 pt-7 sm:px-10 sm:pt-9">
        {/* En-tête */}
        <header className="flex flex-wrap items-start justify-between gap-6">
          <div className="flex items-start gap-4">
            <img src="/images/Logo_GabonTV.png" alt="" className="h-14 w-auto shrink-0" />
            <div className="text-xs leading-5 text-slate-500">
              <p className="text-sm font-semibold text-navy">{seller.legalName || seller.name}</p>
              <p className="text-2xs font-semibold uppercase tracking-[0.06em] text-success-600">Régie publicitaire · GTV Media Sales</p>
              <div className="mt-1.5">{partyLines(seller).map((l) => <p key={l}>{l}</p>)}</div>
            </div>
          </div>
          <div className="text-right">
            <h2 className="text-3xl font-semibold tracking-tight text-navy">{isCredit ? 'Avoir' : 'Facture'}</h2>
            <p className="mt-1 text-sm text-slate-500">N° <span className="font-mono font-medium text-slate-900">{invoice.reference}</span></p>
          </div>
        </header>

        <div className="gtv-tricolor-bar mt-6 !h-1 rounded-full" aria-hidden="true" />

        {/* Références */}
        <dl className="mt-6 grid border-y border-slate-200 bg-slate-50 sm:grid-flow-col sm:auto-cols-fr">
          {meta.map(([label, value], i) => (
            <div key={label} className={`px-4 py-3 ${i ? 'border-t border-slate-200 sm:border-l sm:border-t-0' : ''}`}>
              <dt><Label>{label}</Label></dt>
              <dd className="mt-1 text-sm font-semibold text-slate-900">{value}</dd>
            </div>
          ))}
        </dl>

        {/* Client + montant */}
        <div className="mt-7 grid gap-6 sm:grid-cols-[1fr_auto] sm:items-start">
          <div>
            <Label>Facturé à</Label>
            <p className="mt-1.5 text-base font-semibold text-slate-900">{buyer.legalName || buyer.name}</p>
            <div className="mt-0.5 text-sm leading-6 text-slate-600">{partyLines(buyer).map((l) => <p key={l}>{l}</p>)}</div>
          </div>
          <div className="min-w-[240px] border-l-[3px] border-brand-600 bg-brand-50 px-5 py-4 text-right">
            <Label>{highlight[0]}</Label>
            <p className="mt-1 font-mono text-2xl font-semibold tracking-tight text-navy">{highlight[1]}</p>
            <p className={`mt-0.5 text-xs ${!isCredit && !paid && !cancelled && invoice.isOverdue ? 'font-medium text-danger-700' : 'text-slate-500'}`}>{highlight[2]}</p>
          </div>
        </div>

        {/* Lignes */}
        <div className="mt-8 overflow-x-auto">
          <table className="w-full min-w-[620px] text-sm">
            <thead>
              <tr className="border-t border-b-2 border-t-slate-200 border-b-navy bg-slate-50 text-2xs font-semibold uppercase tracking-[0.06em] text-navy">
                <th className="w-10 px-3 py-2.5 text-left">N°</th>
                <th className="px-3 py-2.5 text-left">Désignation</th>
                <th className="px-3 py-2.5 text-right">Qté</th>
                <th className="px-3 py-2.5 text-right">P.U. HT</th>
                <th className="px-3 py-2.5 text-right">Remise</th>
                <th className="px-3 py-2.5 text-right">Total HT</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {invoice.lines.map((l, i) => (
                <tr key={l.id} className="align-top">
                  <td className="px-3 py-3 font-mono text-xs text-slate-400">{String(i + 1).padStart(2, '0')}</td>
                  <td className="px-3 py-3 text-slate-800">{l.label}</td>
                  <td className="px-3 py-3 text-right font-mono text-slate-700">{l.quantity}</td>
                  <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-slate-700">{fcfa(l.unitPriceHt, cur)}</td>
                  <td className="px-3 py-3 text-right font-mono text-slate-700">{l.discountPct ? `${l.discountPct} %` : '—'}</td>
                  <td className="whitespace-nowrap px-3 py-3 text-right font-mono font-medium text-slate-900">{fcfa(l.totalHt, cur)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Mentions + totaux */}
        <div className="mt-6 grid gap-6 sm:grid-cols-[1fr_minmax(280px,340px)]">
          <div className="space-y-4">
            {invoice.notes && (
              <div>
                <Label>Notes</Label>
                <p className="mt-1 whitespace-pre-line text-sm text-slate-700">{invoice.notes}</p>
              </div>
            )}
            {paid && <Stamp label="Acquittée" sub="réglée intégralement" tone="green" />}
            {cancelled && <Stamp label="Annulée" sub="par avoir" tone="red" />}
          </div>
          <dl className="text-sm">
            {totals.map(([label, value, kind]) => (
              <div
                key={label}
                className={
                  kind === 'total'
                    ? 'flex justify-between gap-4 bg-navy px-4 py-3 font-semibold text-white'
                    : kind === 'due'
                      ? 'flex justify-between gap-4 border-l-[3px] border-brand-600 bg-brand-50 px-4 py-2.5 font-semibold text-slate-900'
                      : 'flex justify-between gap-4 border-b border-slate-200 px-4 py-2 text-slate-600'
                }
              >
                <dt>{label}</dt>
                <dd className={`font-mono ${kind === 'plain' ? '' : 'text-base'}`}>{value}</dd>
              </div>
            ))}
          </dl>
        </div>

        {/* Règlement */}
        {!isCredit && !cancelled && !paid && (
          <div className="mt-8 rounded-md border border-slate-200 px-5 py-4 text-sm text-slate-700">
            <Label>Modalités de règlement</Label>
            <div className="mt-1.5 space-y-0.5">
              {seller.bankDetails && <p><span className="font-semibold text-slate-900">Virement bancaire</span> — {seller.bankDetails}</p>}
              <p>Échéance de paiement : <span className="font-semibold text-slate-900">{fdate(invoice.dueDate)}</span>.</p>
              <p>Merci de rappeler la référence <span className="font-mono font-medium text-slate-900">{invoice.reference}</span> lors de votre règlement.</p>
            </div>
          </div>
        )}
      </div>

      {/* Pied */}
      <footer className="border-t border-slate-100 bg-slate-50/60 px-6 py-3 text-center text-2xs text-slate-500 sm:px-10">
        {[seller.legalName || seller.name, seller.taxId && `NIF ${seller.taxId}`, seller.rccm && `RCCM ${seller.rccm}`].filter(Boolean).join(' · ')}
      </footer>
    </article>
  );
}
