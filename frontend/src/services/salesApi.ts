// =============================================================================
// GTV Media Sales — API de la vente (partie R) : devis, factures, paiements,
// fiche entreprise, messagerie, paramètres de facturation, tableau de bord et
// espace client. Même client HTTP que services/api.ts (session + CSRF).
// =============================================================================

import { apiUrl, request } from './api';
import type { VisitorCatalogDto, VisitorRequestPayload } from './api';

// ── Fiche entreprise ─────────────────────────────────────────────────────────

export interface ClientBillingFields {
  fullName: string | null;
  sector: string | null;
  civility: string | null;
  clientType: string | null;
  postalCode: string | null;
  vatNumber: string | null;
  legalForm: string | null;
  legalName: string | null;
  taxId: string | null;
  rccm: string | null;
  address: string | null;
  city: string | null;
  country: string | null;
  email: string | null;
  phone: string | null;
}

export interface ClientDetailDto extends ClientBillingFields {
  id: string;
  name: string;
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
  consentMarketing: boolean;
  billingMissing: string[];
  accountManager: import('./api').AccountManagerRef | null;
  accountManagerSince: string | null;
}

export type ClientUpdatePayload = Partial<ClientBillingFields> & { name?: string };

export const clientDetailApi = {
  get: (id: string) => request<ClientDetailDto>(`/clients/${id}`),
  update: (id: string, payload: ClientUpdatePayload) =>
    request<ClientDetailDto>(`/clients/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
};

export const tvaApi = {
  get: () => request<{ tvaRate: number; currency: string }>('/billing/tva'),
};

// ── Devis ────────────────────────────────────────────────────────────────────

export type QuoteStatus = 'DRAFT' | 'SENT' | 'ACCEPTED' | 'REFUSED' | 'EXPIRED' | 'REPLACED' | 'CANCELLED';

export interface QuoteLineDto {
  id: string;
  label: string;
  formatId: string | null;
  daypart: string | null;
  channel: string | null;
  quantity: number;
  unitPriceHt: number;
  discountPct: number;
  discountMaxPct: number;
  totalHt: number;
  /** Période de diffusion (``null`` : non précisée). */
  startDate: string | null;
  endDate: string | null;
  /** Écran publicitaire choisi : heure de passage prévue. */
  adBreakId: string | null;
  airTime: string | null;
  adBreakLabel: string | null;
}

export interface QuoteDto {
  id: string;
  reference: string;
  version: number;
  status: QuoteStatus;
  /** ``null`` : devis créé sans projet. */
  projectId: string | null;
  projectReference: string | null;
  projectTitle: string;
  projectStatus: string | null;
  clientId: string;
  clientName: string;
  clientEmail: string | null;
  ownerName: string;
  totalHt: number;
  tvaRate: number;
  totalTva: number;
  totalTtc: number;
  currency: string;
  validityDays: number;
  validUntil: string | null;
  sentAt: string | null;
  clientDecisionAt: string | null;
  decisionReason: string | null;
  decidedVia: 'STAFF' | 'PORTAL' | null;
  createdAt: string;
  invoice: { id: string; reference: string; status: string; sentAt: string | null } | null;
}

export interface QuoteDetailDto extends QuoteDto {
  conditions: string | null;
  cancelledAt: string | null;
  cancelReason: string;
  lines: QuoteLineDto[];
}

export const quotesApi = {
  list: (params: { status?: string; clientId?: string; q?: string; scope?: 'orders' | 'all' } = {}) =>
    request<QuoteDto[]>(`/quotes${query(params)}`),
  forProject: (projectId: string) => request<QuoteDto[]>(`/projects/${projectId}/quotes`),
  generate: (projectId: string) =>
    request<QuoteDetailDto>(`/projects/${projectId}/quotes`, { method: 'POST', body: '{}' }),
  get: (id: string) => request<QuoteDetailDto>(`/quotes/${id}`),
  create: (payload: {
    clientId: string;
    subject: string;
    tvaRate?: number;
    validityDays?: number;
    conditions?: string;
    lines: Array<{ quantity: number; discountPct: number; formatId?: string; daypart?: string; channel?: string; label?: string; unitPriceHt?: number; startDate?: string; endDate?: string; adBreakId?: string }>;
  }) => request<QuoteDetailDto>('/quotes', { method: 'POST', body: JSON.stringify(payload) }),
  update: (id: string, payload: {
    tvaRate?: number;
    conditions?: string | null;
    validityDays?: number;
    lines?: Array<{ id: string; quantity: number; discountPct: number; startDate: string | null; endDate: string | null; adBreakId: string | null }>;
  }) => request<QuoteDetailDto>(`/quotes/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  send: (id: string) =>
    request<QuoteDetailDto & { emailSent: boolean; portalWarning: string | null }>(`/quotes/${id}/send`, { method: 'POST', body: '{}' }),
  decide: (id: string, decision: 'ACCEPT' | 'REFUSE', reason?: string) =>
    request<QuoteDetailDto>(`/quotes/${id}/decision`, { method: 'POST', body: JSON.stringify({ decision, reason }) }),
  remove: (id: string) => request<null>(`/quotes/${id}`, { method: 'DELETE' }),
  /** Programme la diffusion d'une commande : dates et horaire, sans toucher aux prix. */
  schedule: (id: string, lines: Array<{ id: string; startDate: string | null; endDate: string | null; adBreakId: string | null }>) =>
    request<QuoteDetailDto>(`/quotes/${id}/schedule`, { method: 'PUT', body: JSON.stringify({ lines }) }),
  cancel: (id: string, reason: string) =>
    request<QuoteDetailDto>(`/quotes/${id}/cancel`, { method: 'POST', body: JSON.stringify({ reason }) }),
  pdfUrl: (id: string) => apiUrl(`/quotes/${id}/pdf`),
};

// ── Disponibilités des créneaux ──────────────────────────────────────────────

export interface SlotCellDto { date: string; optioned: number; booked: number; closed: boolean }
export interface BreakRowDto { id: string; label: string; airTime: string; durationS: number; cells: SlotCellDto[] }
export interface SlotRowDto {
  channel: string; daypart: string; daypartLabel: string;
  /** ``null`` : tranche sans limite de passages. */
  capacity: number | null;
  cells: SlotCellDto[];
  breaks: BreakRowDto[];
}
export interface AvailabilityDto { start: string; dates: string[]; slots: SlotRowDto[] }
export interface SlotDetailDto { quoteId: string | null; reference: string | null; clientName: string | null; firm: boolean; spots: number }
export interface CapacityDto { channel: string; daypart: string; daypartLabel: string; spotsPerDay: number | null }

export const availabilityApi = {
  calendar: (start: string, days: number) => request<AvailabilityDto>(`/availability?start=${start}&days=${days}`),
  detail: (channel: string, daypart: string, date: string, adBreak?: string) =>
    request<SlotDetailDto[]>(`/availability/detail?channel=${encodeURIComponent(channel)}&daypart=${daypart}&date=${date}${adBreak ? `&adBreak=${adBreak}` : ''}`),
  capacities: () => request<CapacityDto[]>('/availability/capacities'),
  setCapacity: (channel: string, daypart: string, spotsPerDay: number | null) =>
    request<CapacityDto[]>('/availability/capacities', { method: 'PUT', body: JSON.stringify({ channel, daypart, spotsPerDay }) }),
};

// ── Écrans publicitaires ─────────────────────────────────────────────────────

export interface AdBreakDto {
  id: string; channel: string; daypart: string; label: string;
  airTime: string; days: number[]; durationS: number; isActive: boolean;
}
export interface AdBreakOptionDto { id: string; label: string; airTime: string; days: number[]; fits: boolean | null }
export type AdBreakPayload = Omit<AdBreakDto, 'id' | 'isActive'> & { isActive?: boolean };

export const adBreakApi = {
  list: () => request<AdBreakDto[]>('/ad-breaks'),
  create: (payload: AdBreakPayload) => request<AdBreakDto>('/ad-breaks', { method: 'POST', body: JSON.stringify(payload) }),
  update: (id: string, payload: Partial<AdBreakPayload>) =>
    request<AdBreakDto>(`/ad-breaks/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  remove: (id: string) => request<null>(`/ad-breaks/${id}`, { method: 'DELETE' }),
  options: (params: Record<string, string | undefined>, staff: boolean) => {
    const search = new URLSearchParams(Object.entries(params).filter((e): e is [string, string] => Boolean(e[1])));
    return request<AdBreakOptionDto[]>(`${staff ? '/ad-breaks/options' : '/public/ad-breaks'}?${search}`);
  },
};

// ── Conducteur de diffusion ──────────────────────────────────────────────────

export interface RundownSpotDto {
  quoteId: string | null; reference: string | null; clientName: string | null;
  formatLabel: string; durationS: number | null; spots: number; firm: boolean;
  /** De quoi parle la diffusion : objet du devis, objectif du client, période. */
  subject: string | null; objective: string | null; startDate: string | null; endDate: string | null;
}
export interface RundownDto {
  date: string;
  channels: Array<{
    channel: string;
    breaks: Array<{ id: string; airTime: string; label: string; durationS: number; usedS: number; spots: RundownSpotDto[] }>;
    unslotted: Array<{ daypart: string | null; daypartLabel: string; spots: RundownSpotDto[] }>;
  }>;
  unscheduled: Array<{ quoteId: string; reference: string; clientName: string | null }>;
}

export const rundownApi = {
  day: (date: string, options: boolean) => request<RundownDto>(`/rundown?date=${date}${options ? '&options=1' : ''}`),
};

// ── Factures, avoirs, paiements ──────────────────────────────────────────────

export type InvoiceStatus = 'ISSUED' | 'PARTIALLY_PAID' | 'PAID' | 'CANCELLED';
export type PaymentStatus = 'PENDING' | 'CONFIRMED' | 'CANCELLED';
export type PaymentMethod = 'TRANSFER' | 'CHEQUE' | 'CASH' | 'AIRTEL_MONEY' | 'MOOV_MONEY' | 'CARD';

export const PAYMENT_METHODS: Array<[PaymentMethod, string]> = [
  ['TRANSFER', 'Virement bancaire'],
  ['CHEQUE', 'Chèque'],
  ['CASH', 'Espèces'],
  ['AIRTEL_MONEY', 'Airtel Money'],
  ['MOOV_MONEY', 'Moov Money'],
  ['CARD', 'Carte bancaire (TPE)'],
];

/** Modes proposés au client : ceux dont GTV peut vérifier la référence. */
export const CLIENT_PAYMENT_METHODS = PAYMENT_METHODS.filter(([m]) => m !== 'CASH' && m !== 'CARD');

export interface InvoiceLineDto {
  id: string;
  label: string;
  quantity: number;
  unitPriceHt: number;
  discountPct: number;
  totalHt: number;
}

export interface PaymentDto {
  id: string;
  reference: string;
  invoiceId: string;
  invoiceReference: string;
  clientId: string;
  clientName: string;
  status: PaymentStatus;
  statusLabel: string;
  amount: number;
  paidOn: string;
  method: PaymentMethod;
  methodLabel: string;
  transactionRef: string | null;
  notes: string | null;
  receivedByName: string;
  validatedAt: string | null;
  validatedByName: string | null;
  createdAt: string;
  cancelledAt: string | null;
  cancelReason: string | null;
  cancelledByName: string | null;
}

export interface InvoiceDto {
  sentAt: string | null;
  id: string;
  reference: string;
  kind: 'INVOICE' | 'CREDIT_NOTE';
  status: InvoiceStatus;
  clientId: string;
  clientName: string;
  quoteId: string | null;
  quoteReference: string | null;
  projectId: string | null;
  originalInvoiceId: string | null;
  originalInvoiceReference: string | null;
  issueDate: string;
  dueDate: string;
  currency: string;
  totalHt: number;
  tvaRate: number;
  totalTva: number;
  totalTtc: number;
  amountPaid: number;
  balanceDue: number;
  daysOverdue: number;
  isOverdue: boolean;
  notes: string | null;
  createdAt: string;
  createdByName: string;
}

export interface PartySnapshot {
  name: string;
  legalName?: string;
  address: string;
  city: string;
  country: string;
  taxId: string;
  rccm: string;
  phone: string;
  email: string;
  bankDetails?: string;
}

export interface InvoiceDetailDto extends InvoiceDto {
  billingSnapshot: PartySnapshot;
  sellerSnapshot: PartySnapshot;
  lines: InvoiceLineDto[];
  payments: PaymentDto[];
  creditNotes: Array<{ id: string; reference: string; issueDate: string }>;
}

export interface PaymentPayload {
  amount: number;
  paidOn: string;
  method: PaymentMethod;
  transactionRef?: string;
  notes?: string;
}

export const invoicesApi = {
  createFromQuote: (quoteId: string, notes?: string) =>
    request<InvoiceDetailDto>(`/quotes/${quoteId}/invoice`, { method: 'POST', body: JSON.stringify({ notes }) }),
  list: (params: { status?: string; kind?: string; overdue?: boolean; unpaid?: boolean; clientId?: string; q?: string } = {}) =>
    request<InvoiceDto[]>(`/invoices${query({
      ...params,
      overdue: params.overdue ? '1' : undefined,
      unpaid: params.unpaid ? '1' : undefined,
    })}`),
  get: (id: string) => request<InvoiceDetailDto>(`/invoices/${id}`),
  send: (id: string) =>
    request<InvoiceDetailDto & { emailSent: boolean }>(`/invoices/${id}/send`, { method: 'POST', body: '{}' }),
  creditNote: (id: string, reason: string, cancelOrder = false, amountTtc?: number) =>
    request<InvoiceDetailDto>(`/invoices/${id}/credit-note`, { method: 'POST', body: JSON.stringify({ reason, cancelOrder, amountTtc }) }),
  addPayment: (id: string, payload: PaymentPayload) =>
    request<PaymentDto>(`/invoices/${id}/payments`, { method: 'POST', body: JSON.stringify(payload) }),
  pdfUrl: (id: string) => apiUrl(`/invoices/${id}/pdf`),
};

export const paymentsApi = {
  list: (clientId?: string) => request<PaymentDto[]>(`/payments${query({ clientId })}`),
  confirm: (id: string) =>
    request<PaymentDto>(`/payments/${id}/confirm`, { method: 'POST', body: '{}' }),
  cancel: (id: string, reason: string) =>
    request<PaymentDto>(`/payments/${id}/cancel`, { method: 'POST', body: JSON.stringify({ reason }) }),
  receiptUrl: (id: string) => apiUrl(`/payments/${id}/receipt`),
};

// ── Paramètres de facturation (ADMIN) ────────────────────────────────────────

export interface BillingSettingsDto {
  tvaRate: number;
  paymentTermsDays: number;
  quoteValidityDays: number;
  quoteConditions: string;
  invoiceFooter: string;
  companyInfo: {
    name: string; address: string; city: string; country: string; taxId: string;
    rccm: string; phone: string; email: string; bankDetails: string;
  };
}

export const billingSettingsApi = {
  get: () => request<BillingSettingsDto>('/admin/billing-settings'),
  save: (payload: BillingSettingsDto) =>
    request<BillingSettingsDto>('/admin/billing-settings', { method: 'PUT', body: JSON.stringify(payload) }),
};

// ── Messagerie ───────────────────────────────────────────────────────────────

export interface MessageDto {
  id: string;
  authorType: 'PROSPECT' | 'SALES' | 'SYSTEM';
  authorName: string;
  body: string;
  createdAt: string;
  readAt: string | null;
  isInternal?: boolean;
}

export interface MessageThreadDto {
  clientId: string;
  clientName: string;
  lastAt: string;
  total: number;
  unread: number;
}

/** Ajoute le message envoyé, sauf si le rafraîchissement automatique l'a déjà reçu. */
export const appendMessage = (list: MessageDto[], message: MessageDto) =>
  list.some((m) => m.id === message.id) ? list : [...list, message];

export const messagesApi = {
  threads: () => request<MessageThreadDto[]>('/messages/threads'),
  list: (clientId: string) => request<MessageDto[]>(`/clients/${clientId}/messages`),
  post: (clientId: string, body: string, isInternal = false) =>
    request<MessageDto>(`/clients/${clientId}/messages`, { method: 'POST', body: JSON.stringify({ body, isInternal }) }),
};

// ── Tableau de bord ──────────────────────────────────────────────────────────

export type DashboardPeriod = '30d' | '90d' | '12m' | 'ytd';
export type SalesGroup = 'day' | 'week' | 'month' | 'year';

export interface SalesPoint { start: string; invoiced: number; collected: number; won: number; wonCount: number }

export interface DashboardDto {
  period: { key: DashboardPeriod; start: string; end: string };
  scope: { ownerId: string | null; isPersonal: boolean };
  kpis: {
    invoiced: number; invoicedHt: number; invoicedDeltaPct: number | null;
    collected: number; collectedDeltaPct: number | null;
    outstanding: number; overdueAmount: number; overdueCount: number;
    quotesSent: number; quotesAccepted: number; conversionRate: number | null; averageDeal: number;
    pipelineValue: number; pipelineCount: number; openProjects: number; visitorRequestsPending: number;
    avgCollectionDays: number | null; collectionRate: number | null;
  };
  monthly: Array<{ month: string; invoiced: number; collected: number; won: number }>;
  salesSeries: { group: SalesGroup; points: SalesPoint[] };
  pipelineFunnel: Array<{ key: string; label: string; count: number; amount: number }>;
  funnel: Array<{ status: string; label: string; count: number }>;
  quotesByStatus: Array<{ status: string; label: string; count: number }>;
  topClients: Array<{ clientId: string; name: string; amount: number; count: number }>;
  byFormat: Array<{ label: string; amount: number; spots: number }>;
  byChannel: Array<{ label: string; amount: number }>;
  byDaypart: Array<{ label: string; amount: number }>;
  paymentMethods: Array<{ method: string; label: string; amount: number; count: number }>;
  aging: Array<{ bucket: string; label: string; amount: number }>;
  byCommercial: Array<{
    userId: string; name: string; invoiced: number; collected: number; won: number;
    conversionRate: number | null; openProjects: number;
  }>;
  overdueInvoices: Array<{ id: string; reference: string; clientName: string; dueDate: string; daysOverdue: number; balanceDue: number }>;
  expiringQuotes: Array<{ id: string; reference: string; clientName: string; validUntil: string; totalTtc: number }>;
  upcomingFollowUps: Array<{ id: string; projectId: string; projectReference: string; projectTitle: string; note: string; dueDate: string; late: boolean }>;
  recentActivity: Array<{ id: string; action: string; label: string; userName: string; occurredAt: string; reference: string | null }>;
}

export const dashboardApi = {
  get: (period: DashboardPeriod, ownerId?: string, group: SalesGroup = 'month') =>
    request<DashboardDto>(`/dashboard${query({ period, ownerId, group })}`),
};

// ── Espace client ────────────────────────────────────────────────────────────

export interface PortalQuoteDto {
  id: string;
  reference: string;
  version: number;
  status: QuoteStatus;
  projectTitle: string;
  campaignStart: string | null;
  campaignEnd: string | null;
  totalHt: number;
  tvaRate: number;
  totalTva: number;
  totalTtc: number;
  currency: string;
  validUntil: string | null;
  sentAt: string | null;
  clientDecisionAt: string | null;
  decisionReason: string | null;
  conditions: string | null;
  lines: QuoteLineDto[];
  canDecide: boolean;
}

export interface PortalInvoiceDto {
  createdAt: string;
  id: string;
  creditReason: string | null;
  reference: string;
  kind: 'INVOICE' | 'CREDIT_NOTE';
  status: InvoiceStatus;
  quoteReference: string | null;
  originalInvoiceReference: string | null;
  issueDate: string;
  dueDate: string;
  currency: string;
  totalHt: number;
  tvaRate: number;
  totalTva: number;
  totalTtc: number;
  amountPaid: number;
  balanceDue: number;
  daysOverdue: number;
  lines: InvoiceLineDto[];
}

export interface PortalPaymentDto {
  createdAt: string;
  id: string;
  reference: string;
  invoiceId: string;
  invoiceReference: string;
  status: PaymentStatus;
  statusLabel: string;
  amount: number;
  paidOn: string;
  method: PaymentMethod;
  methodLabel: string;
  transactionRef: string | null;
  validatedAt: string | null;
  cancelledAt: string | null;
}

export interface PortalRequestDto {
  reference: string;
  status: string;
  statusLabel: string;
  objective: string | null;
  submittedAt: string | null;
  projectTitle: string | null;
}

export interface PortalCompanyRef { id: string; name: string }

/** Réponse des étapes de connexion : code e-mail, ou session ouverte sur l'entreprise du compte
 *  (une entreprise = un compte ; une adresse e-mail = un compte = une entreprise). */
export interface PortalLoginStep {
  step: 'otp' | 'done';
  next?: string;
  email?: string;
  minutes?: number;
  client?: PortalCompanyRef;
}

export interface PortalAccountDto {
  profile: { email: string; fullName: string; phone: string; passwordChangedAt: string | null; lastLoginAt: string | null };
  devices: Array<{ id: string; label: string; createdAt: string; lastUsedAt: string | null; expiresAt: string }>;
  sessions: Array<{ id: string; label: string; ip: string | null; company: string; createdAt: string; lastSeenAt: string; current: boolean }>;
  events: Array<{ outcome: string; label: string; ip: string | null; device: string; createdAt: string }>;
}

export type PortalMemberStatus = 'ACTIVE' | 'INVITED' | 'LOCKED' | 'REVOKED';

export interface PortalMemberDto {
  id: string; email: string; fullName: string; phone: string; status: PortalMemberStatus;
  lastLoginAt: string | null; invitedAt: string; revokedAt: string | null;
}

export const PORTAL_MEMBER_STATUS: Record<PortalMemberStatus, [string, string]> = {
  ACTIVE: ['Actif', 'bg-success-50 text-success-700'],
  INVITED: ['Invité', 'bg-brand-50 text-brand-700'],
  LOCKED: ['Verrouillé', 'bg-warning-50 text-warning-800'],
  REVOKED: ['Désactivé', 'bg-slate-100 text-slate-500'],
};

export interface PortalMeDto {
  client: ClientDetailDto;
  /** Personne connectée (null en aperçu administrateur). */
  user: { id: string; email: string; fullName: string } | null;
  /** Ouvert par un administrateur GTV : consultation seule. */
  preview?: boolean;
  summary: {
    quotesPending: number; invoicesUnpaid: number; balanceDue: number; invoicesOverdue: number;
    unreadMessages: number; totalPaid: number;
  };
  /** Commercial GTV qui suit l'entreprise. */
  accountManager: { name: string; email: string } | null;
}

export const portalApi = {
  login: (email: string, password: string, next?: string) =>
    request<PortalLoginStep>('/portal/login', { method: 'POST', body: JSON.stringify({ email, password, next: next ?? '' }) }),
  verifyOtp: (code: string, remember: boolean) =>
    request<PortalLoginStep>('/portal/otp/verify', { method: 'POST', body: JSON.stringify({ code, remember }) }),
  resendOtp: () => request<{ sent: boolean }>('/portal/otp/resend', { method: 'POST' }),
  invitation: (token: string) =>
    request<{ email: string; fullName: string; company: string | null }>(`/portal/activate/${encodeURIComponent(token)}`),
  activate: (token: string, password: string, fullName: string) =>
    request<PortalLoginStep>(`/portal/activate/${encodeURIComponent(token)}`, { method: 'POST', body: JSON.stringify({ password, fullName }) }),
  forgotPassword: (email: string) =>
    request<{ message: string }>('/portal/password/forgot', { method: 'POST', body: JSON.stringify({ email }) }),
  resetInfo: (token: string) => request<{ email: string }>(`/portal/password/reset/${encodeURIComponent(token)}`),
  resetPassword: (token: string, password: string) =>
    request<void>(`/portal/password/reset/${encodeURIComponent(token)}`, { method: 'POST', body: JSON.stringify({ password }) }),
  account: () => request<PortalAccountDto>('/portal/account'),
  updateAccount: (payload: { fullName?: string; phone?: string }) =>
    request<{ email: string; fullName: string; phone: string }>('/portal/account', { method: 'PATCH', body: JSON.stringify(payload) }),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<void>('/portal/account/password', { method: 'POST', body: JSON.stringify({ currentPassword, newPassword }) }),
  removeDevice: (id: string) => request<void>(`/portal/account/devices/${id}`, { method: 'DELETE' }),
  closeOtherSessions: () => request<{ closed: number }>('/portal/account/sessions', { method: 'POST' }),
  closeSession: (id: string) => request<void>(`/portal/account/sessions/${id}`, { method: 'DELETE' }),
  logout: () => request<void>('/portal/logout', { method: 'POST' }),
  me: () => request<PortalMeDto>('/portal/me'),
  updates: () => request<{ documents: string; messages: string }>('/portal/updates'),
  updateCompany: (payload: Partial<ClientBillingFields> & { consentMarketing?: boolean }) =>
    request<ClientDetailDto>('/portal/company', { method: 'PATCH', body: JSON.stringify(payload) }),
  quotes: () => request<PortalQuoteDto[]>('/portal/quotes'),
  decide: (id: string, decision: 'ACCEPT' | 'REFUSE', reason?: string) =>
    request<PortalQuoteDto>(`/portal/quotes/${id}/decision`, { method: 'POST', body: JSON.stringify({ decision, reason }) }),
  invoices: () => request<PortalInvoiceDto[]>('/portal/invoices'),
  payments: () => request<PortalPaymentDto[]>('/portal/payments'),
  requests: () => request<PortalRequestDto[]>('/portal/requests'),
  catalog: () => request<VisitorCatalogDto>('/portal/catalog'),
  createRequest: (payload: Omit<VisitorRequestPayload, 'contact'>) =>
    request<{ reference: string }>('/portal/requests', { method: 'POST', body: JSON.stringify(payload) }),
  messages: () => request<MessageDto[]>('/portal/messages'),
  postMessage: (body: string) =>
    request<MessageDto>('/portal/messages', { method: 'POST', body: JSON.stringify({ body }) }),
  quotePdfUrl: (id: string) => apiUrl(`/portal/quotes/${id}/pdf`),
  payInvoice: (id: string, method: PaymentMethod, transactionRef: string, amount?: number) =>
    request<{ invoice: PortalInvoiceDto; payment: PortalPaymentDto }>(`/portal/invoices/${id}/pay`, {
      method: 'POST', body: JSON.stringify({ method, transactionRef, ...(amount ? { amount } : {}) }),
    }),
  invoicePdfUrl: (id: string) => apiUrl(`/portal/invoices/${id}/pdf`),
  receiptUrl: (id: string) => apiUrl(`/portal/payments/${id}/receipt`),
};

function query(params: Record<string, string | undefined | null | boolean>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '' && value !== false) search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

/** Côté GTV : personnes ayant accès à l'espace client d'une entreprise. */
export const clientPortalUsersApi = {
  list: (clientId: string) => request<PortalMemberDto[]>(`/clients/${clientId}/portal-users`),
  invite: (clientId: string, email: string, fullName: string) =>
    request<PortalMemberDto[]>(`/clients/${clientId}/portal-users`, { method: 'POST', body: JSON.stringify({ email, fullName }) }),
  revoke: (clientId: string, userId: string) => request<void>(`/clients/${clientId}/portal-users/${userId}`, { method: 'DELETE' }),
  resend: (clientId: string, userId: string) => request<void>(`/clients/${clientId}/portal-users/${userId}/resend`, { method: 'POST' }),
  disconnect: (clientId: string, userId: string) =>
    request<{ closed: number }>(`/clients/${clientId}/portal-users/${userId}/sessions`, { method: 'DELETE' }),
};
