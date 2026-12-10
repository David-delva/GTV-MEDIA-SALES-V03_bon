// Colonnes exportées (Excel / PDF) par les tableaux de l'application. Les montants restent des
// nombres pour pouvoir être additionnés dans Excel.

import type { ExportColumn } from '../components/ui/TableTools';
import type { ProjectDto } from '../services/api';
import type {
  InvoiceDetailDto, InvoiceDto, InvoiceLineDto, PaymentDto, PortalInvoiceDto, PortalPaymentDto,
  PortalQuoteDto, PortalRequestDto, QuoteDetailDto, QuoteDto, QuoteLineDto,
} from '../services/salesApi';
import { DAYPARTS, fdate, INVOICE_STATUS, PROJECT_STATUS, QUOTE_STATUS, fdateAt, fdatetime } from './salesFormat';

const day = (value: string | null | undefined) => (value ? fdate(value) : '');
const moment = (value: string | null | undefined) => (value ? fdatetime(value) : '');
const quoteStatus = (status: string) => QUOTE_STATUS[status]?.[0] ?? status;
const invoiceStatus = (kind: string, status: string) => (kind === 'CREDIT_NOTE' ? 'Avoir' : INVOICE_STATUS[status]?.[0] ?? status);

interface Amounts { totalHt: number; tvaRate: number; totalTva: number; totalTtc: number }

function amountColumns<T extends Amounts>(): Array<ExportColumn<T>> {
  return [
    ['Total HT', (r) => r.totalHt],
    ['TVA (%)', (r) => r.tvaRate],
    ['Montant TVA', (r) => r.totalTva],
    ['Total TTC', (r) => r.totalTtc],
  ];
}

export const QUOTE_COLUMNS: Array<ExportColumn<QuoteDto>> = [
  ['Devis', (q) => q.reference],
  ['Version', (q) => q.version],
  ['Client', (q) => q.clientName],
  ['Objet / projet', (q) => q.projectTitle],
  ['Statut', (q) => quoteStatus(q.status)],
  ...amountColumns<QuoteDto>(),
  ['Créé le', (q) => moment(q.createdAt)],
  ['Envoyé le', (q) => moment(q.sentAt)],
  ['Validité', (q) => day(q.validUntil)],
  ['Commercial', (q) => q.ownerName],
];

export const INVOICE_COLUMNS: Array<ExportColumn<InvoiceDto>> = [
  ['Pièce', (i) => i.reference],
  ['Client', (i) => i.clientName],
  ['Émise le', (i) => fdateAt(i.issueDate, i.createdAt)],
  ['Échéance', (i) => (i.kind === 'INVOICE' ? day(i.dueDate) : '')],
  ['Statut', (i) => invoiceStatus(i.kind, i.status)],
  ...amountColumns<InvoiceDto>(),
  ['Déjà réglé', (i) => i.amountPaid],
  ['Reste dû', (i) => i.balanceDue],
];

export const PAYMENT_COLUMNS: Array<ExportColumn<PaymentDto>> = [
  ['Reçu', (p) => p.reference],
  ['Date', (p) => day(p.paidOn)],
  ['Enregistré le', (p) => moment(p.createdAt)],
  ['Annulé le', (p) => moment(p.cancelledAt)],
  ['Client', (p) => p.clientName],
  ['Facture', (p) => p.invoiceReference],
  ['Mode', (p) => p.methodLabel],
  ['Référence', (p) => p.transactionRef],
  ['Montant', (p) => p.amount],
  ['Statut', (p) => (p.cancelledAt ? 'Annulé' : p.statusLabel)],
  ['Validé le', (p) => moment(p.validatedAt)],
];

/** Lignes d'une pièce, suivies de la TVA et du TTC de chaque ligne au taux de la pièce. */
function lineColumns<T extends { quantity: number; unitPriceHt: number; discountPct: number; totalHt: number }>(
  label: (line: T) => string, tvaRate: number
): Array<ExportColumn<T>> {
  const tva = (line: T) => Math.round(line.totalHt * tvaRate) / 100;
  return [
    ['Désignation', label],
    ['Quantité', (l) => l.quantity],
    ['Prix unitaire HT', (l) => l.unitPriceHt],
    ['Remise (%)', (l) => l.discountPct],
    ['Total HT', (l) => l.totalHt],
    ['TVA (%)', () => tvaRate],
    ['Montant TVA', tva],
    ['Total TTC', (l) => Math.round((l.totalHt + tva(l)) * 100) / 100],
  ];
}

export const quoteLineColumns = (quote: QuoteDetailDto | PortalQuoteDto): Array<ExportColumn<QuoteLineDto>> => {
  const [label, ...rest] = lineColumns<QuoteLineDto>(
    (l) => [l.label, DAYPARTS[l.daypart ?? ''] ?? l.daypart, l.channel].filter(Boolean).join(' · '),
    quote.tvaRate
  );
  return [label, ['Diffusion du', (l) => day(l.startDate)], ['Diffusion au', (l) => day(l.endDate)], ['Heure prévue', (l) => l.airTime ?? ''], ...rest];
};

export const invoiceLineColumns = (invoice: InvoiceDetailDto) => lineColumns<InvoiceLineDto>((l) => l.label, invoice.tvaRate);

export const PROJECT_COLUMNS: Array<ExportColumn<ProjectDto>> = [
  ['Référence', (p) => p.reference],
  ['Titre', (p) => p.title],
  ['Annonceur', (p) => p.clientName],
  ['Créée le', (p) => moment(p.createdAt)],
  ['Statut', (p) => PROJECT_STATUS[p.status] ?? p.status],
  ['Budget cible', (p) => p.budgetTarget],
  ['Montant TTC', (p) => p.order?.totalTtc],
  ['Début', (p) => day(p.campaignStart)],
  ['Fin', (p) => day(p.campaignEnd)],
  ['Facture', (p) => p.order?.invoice?.reference],
  ['Commercial', (p) => p.ownerName],
];

export const PORTAL_QUOTE_COLUMNS: Array<ExportColumn<PortalQuoteDto>> = [
  ['Devis', (q) => q.reference],
  ['Objet', (q) => q.projectTitle],
  ['Reçu le', (q) => moment(q.sentAt)],
  ['Validité', (q) => day(q.validUntil)],
  ['Statut', (q) => quoteStatus(q.status)],
  ...amountColumns<PortalQuoteDto>(),
];

export const PORTAL_INVOICE_COLUMNS: Array<ExportColumn<PortalInvoiceDto>> = [
  ['Pièce', (i) => i.reference],
  ['Date', (i) => fdateAt(i.issueDate, i.createdAt)],
  ['Échéance', (i) => (i.kind === 'INVOICE' ? day(i.dueDate) : '')],
  ['Statut', (i) => invoiceStatus(i.kind, i.status)],
  ...amountColumns<PortalInvoiceDto>(),
  ['Reste dû', (i) => i.balanceDue],
];

export const PORTAL_PAYMENT_COLUMNS: Array<ExportColumn<PortalPaymentDto>> = [
  ['Reçu', (p) => p.reference],
  ['Date', (p) => day(p.paidOn)],
  ['Enregistré le', (p) => moment(p.createdAt)],
  ['Annulé le', (p) => moment(p.cancelledAt)],
  ['Facture', (p) => p.invoiceReference],
  ['Mode', (p) => p.methodLabel],
  ['Montant', (p) => p.amount],
  ['Statut', (p) => (p.cancelledAt ? 'Annulé' : p.statusLabel)],
  ['Validé le', (p) => moment(p.validatedAt)],
];

export const PORTAL_REQUEST_COLUMNS: Array<ExportColumn<PortalRequestDto>> = [
  ['Référence', (r) => r.reference],
  ['Objet', (r) => r.projectTitle ?? r.objective ?? 'Demande de devis'],
  ['Envoyée le', (r) => moment(r.submittedAt)],
  ['Statut', (r) => r.statusLabel],
];
