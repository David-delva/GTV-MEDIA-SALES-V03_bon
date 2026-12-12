// =============================================================================
// GTV Media Sales — Couche service API (client HTTP centralisé)
// POURQUOI centraliser : un seul endroit pour gérer la session Django (cookie),
// le jeton CSRF, les erreurs réseau et le baseURL. Aucun composant ne fait de
// fetch direct.
// Authentification : cookie de session HttpOnly (`sessionid`) + en-tête
// `X-CSRFToken` sur les requêtes non sûres. Plus aucun JWT.
// =============================================================================

// Dev : le navigateur appelle Django directement (plus de proxy Vite).
// Prod : même domaine derrière nginx, donc '/api'. VITE_API_URL l'emporte dans les deux cas.
// Même nom d'hôte que la page (localhost ou 127.0.0.1) : sinon le navigateur traite l'API comme
// un autre site, bloque la réponse (CORS) et n'envoie pas les cookies de session / CSRF.
const DEV_API_URL = `${window.location.protocol}//${window.location.hostname}:8000/api`;
const BASE_URL = String(
  import.meta.env.VITE_API_URL || (import.meta.env.DEV ? DEV_API_URL : '/api')
).replace(/\/+$/, '');

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE']);

/** Lit un cookie par son nom (le cookie `csrftoken` n'est pas HttpOnly). */
function readCookie(name: string): string | null {
  const prefix = `${encodeURIComponent(name)}=`;
  for (const part of document.cookie.split('; ')) {
    if (part.startsWith(prefix)) return decodeURIComponent(part.slice(prefix.length));
  }
  return null;
}

/** Appelé quand l'API répond 401 sur une route protégée (session expirée ou révoquée). */
let unauthorizedHandler: (() => void) | null = null;
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

/** Les routes /auth/* gèrent elles-mêmes leurs 401 (ex. INVALID_CREDENTIALS). */
// /portal/* : session de l'espace client, distincte de la session GTV (un 401 n'y déconnecte personne)
const isAuthPath = (path: string) => path.startsWith('/auth/') || path.startsWith('/portal/');

/** URL absolue d'une ressource de l'API (liens directs vers les PDF). */
export function apiUrl(path: string): string {
  return `${BASE_URL}${path}`;
}

/** Demande au serveur de poser le cookie `csrftoken` (appelé au démarrage de l'app). */
export async function ensureCsrfCookie(): Promise<void> {
  await fetch(`${BASE_URL}/auth/csrf`, { credentials: 'include' });
}

export async function request<T>(
  path: string,
  options: RequestInit = {},
  retryCsrf = true
): Promise<{ data: T; status: number }> {
  const method = (options.method ?? 'GET').toUpperCase();
  const unsafe = !SAFE_METHODS.has(method);

  if (unsafe && !readCookie('csrftoken')) await ensureCsrfCookie();
  const csrf = unsafe ? readCookie('csrftoken') : null;

  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}`, {
      ...options,
      credentials: 'include',
      headers: {
        ...(typeof options.body === 'string' ? { 'Content-Type': 'application/json' } : {}),
        ...(csrf ? { 'X-CSRFToken': csrf } : {}),
        ...options.headers,
      },
    });
  } catch {
    // Serveur arrêté, réseau coupé ou requête bloquée (CORS) : message compréhensible
    throw new ApiError(
      'NETWORK_ERROR',
      'Impossible de joindre le serveur. Vérifiez votre connexion ou que le backend est démarré.',
      0
    );
  }

  // 204 / corps vide (logout, suppression…) : ne pas appeler res.json()
  const text = res.status === 204 ? '' : await res.text();
  let body: { data?: T; error?: { code?: string; message?: string } } = {};
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = {};
    }
  }

  // Jeton CSRF périmé/absent : on le renouvelle et on rejoue la requête une fois.
  if (res.status === 403 && body.error?.code === 'CSRF_FAILED' && unsafe && retryCsrf) {
    await ensureCsrfCookie();
    return request<T>(path, options, false);
  }

  // 206 = mode dégradé → on laisse passer, le composant gère l'avertissement
  if (!res.ok && res.status !== 206) {
    if (res.status === 401 && !isAuthPath(path)) unauthorizedHandler?.();
    throw new ApiError(
      body.error?.code ?? 'UNKNOWN',
      body.error?.message ?? 'Erreur inconnue',
      res.status
    );
  }

  return { data: body.data as T, status: res.status };
}

export class ApiError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number
  ) {
    super(message);
  }
}

// ── Tableaux : export Excel / PDF et import Excel ────────────────────────────

export type ExportCell = string | number | null;

export interface ImportReport {
  created: number;
  updated: number;
  errorCount: number;
  errors: Array<{ row: number; message: string }>;
}

/** Fait générer le fichier par le serveur puis le télécharge. */
export async function exportTable(
  format: 'xlsx' | 'pdf', title: string, columns: string[], rows: ExportCell[][], retryCsrf = true
): Promise<void> {
  if (!readCookie('csrftoken')) await ensureCsrfCookie();
  const csrf = readCookie('csrftoken');
  let res: Response;
  try {
    res = await fetch(`${BASE_URL}/export`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...(csrf ? { 'X-CSRFToken': csrf } : {}) },
      body: JSON.stringify({ format, title, columns, rows }),
    });
  } catch {
    throw new ApiError('NETWORK_ERROR', 'Impossible de joindre le serveur.', 0);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    if (retryCsrf && body.error?.code === 'CSRF_FAILED') {
      await ensureCsrfCookie();
      return exportTable(format, title, columns, rows, false);
    }
    throw new ApiError(body.error?.code ?? 'UNKNOWN', body.error?.message ?? 'Export impossible.', res.status);
  }
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement('a');
  link.href = url;
  const slug = title.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '');
  link.download = `${slug.toLowerCase() || 'export'}.${format}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export async function importExcel(path: string, file: File): Promise<ImportReport> {
  const form = new FormData();
  form.append('file', file);
  return (await request<ImportReport>(path, { method: 'POST', body: form })).data;
}

// ── Authentification (session Django) ────────────────────────────────────────

import type { AuthUser } from '../types/auth';
import type { ClientBillingFields } from './salesApi';

export interface DelegationDto {
  id: string;
  grantorName: string;
  delegateName: string;
  canWrite: boolean;
  createdAt: string;
  expiresAt: string;
}

/** Partage d'accès entre commerciaux (sans jamais partager de mot de passe). */
export const delegationApi = {
  list: () => request<{ given: DelegationDto[]; received: DelegationDto[] }>('/delegations'),
  colleagues: () => request<Array<{ id: string; name: string }>>('/delegations/colleagues'),
  grant: (payload: { delegateId: string; durationHours: number; canWrite: boolean; password: string }) =>
    request<DelegationDto>('/delegations', { method: 'POST', body: JSON.stringify(payload) }),
  revoke: (id: string) => request<void>(`/delegations/${id}`, { method: 'DELETE' }),
};

export const authApi = {
  login: (email: string, password: string) =>
    request<{ user: AuthUser }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  me: () => request<{ user: AuthUser }>('/auth/me'),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<void>('/auth/password', {
      method: 'POST',
      body: JSON.stringify({ currentPassword, newPassword }),
    }),
};

// ── Formats ──────────────────────────────────────────────────────────────────

export interface FormatDto {
  id: string;
  code: string;
  label: string;
  category: string;
  durationSec: number | null;
}

export type FormatCategory = 'SPOT' | 'PARRAINAGE' | 'HABILLAGE' | 'AUTRE';

export interface AdminFormatDto extends FormatDto {
  isActive: boolean;
  createdAt: string;
  lineCount: number;
  /** Chemin d'API du visuel ; null : image par défaut. */
  imageUrl: string | null;
}

export interface FormatPayload {
  code: string;
  label: string;
  category: FormatCategory;
  durationSec: number | null;
  isActive: boolean;
}

export const formatsApi = {
  list: () => request<FormatDto[]>('/formats'),
  listAdmin: () => request<AdminFormatDto[]>('/admin/formats'),
  importExcel: (file: File) => importExcel('/admin/import/formats', file),
  /** Format et visuel envoyés ensemble : une image refusée ne crée aucun format. */
  create: (payload: FormatPayload, image: File) => {
    const form = new FormData();
    Object.entries(payload).forEach(([key, value]) => { if (value !== null) form.append(key, String(value)); });
    form.append('image', image);
    return request<AdminFormatDto>('/admin/formats', { method: 'POST', body: form });
  },
  setImage: (id: string, image: File) => {
    const form = new FormData();
    form.append('image', image);
    return request<AdminFormatDto>(`/admin/formats/${id}/image`, { method: 'PUT', body: form });
  },
  update: (id: string, payload: Partial<FormatPayload>) =>
    request<AdminFormatDto>(`/admin/formats/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
};

// ── Rate Cards ────────────────────────────────────────────────────────────────

export interface RateCardLineDto {
  id: string;
  formatId: string;
  daypart: string;
  channel: string;
  grossPrice: number;
  discountMaxPct: number;
  currency: string;
  isNegotiable: boolean;
}

export interface ActiveRateCardDto {
  id: string;
  name: string;
  validFrom: string;
  lines: RateCardLineDto[];
}

export interface AdminRateCardDto {
  id: string;
  name: string;
  validFrom: string;
  validTo: string | null;
  status: 'DRAFT' | 'ACTIVE' | 'ARCHIVED';
  createdAt: string;
  lines: RateCardLineDto[];
}

export interface RateCardDetailDto extends ActiveRateCardDto {
  validTo: string | null;
  status: 'DRAFT' | 'ACTIVE' | 'ARCHIVED';
}

export const rateCardsApi = {
  getActive: () => request<ActiveRateCardDto>('/rate-cards/active'),
  /** Grille d'un projet (reste lisible une fois archivée). */
  getOne: (id: string) => request<RateCardDetailDto>(`/rate-cards/${id}`),
  listAdmin: () => request<AdminRateCardDto[]>('/admin/rate-cards'),
  importLines: (rateCardId: string, file: File) => importExcel(`/admin/rate-cards/${rateCardId}/import`, file),
  create: (payload: { name: string; validFrom: string; validTo?: string }) =>
    request<{ id: string }>('/rate-cards', { method: 'POST', body: JSON.stringify(payload) }),
  update: (id: string, payload: { name?: string; validFrom?: string; validTo?: string | null }) =>
    request<AdminRateCardDto>(`/rate-cards/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  remove: (id: string) =>
    request<never>(`/rate-cards/${id}`, { method: 'DELETE' }),
  addLine: (rateCardId: string, payload: {
    formatId: string;
    daypart: string;
    channel: string;
    grossPrice: number;
    discountMaxPct: number;
    currency: string;
    isNegotiable: boolean;
  }) => request<RateCardLineDto>(`/admin/rate-cards/${rateCardId}/lines`, {
    method: 'POST',
    body: JSON.stringify(payload),
  }),
  updateLine: (rateCardId: string, lineId: string, payload: {
    formatId: string;
    daypart: string;
    channel: string;
    grossPrice: number;
    discountMaxPct: number;
    currency: string;
    isNegotiable: boolean;
  }) => request<RateCardLineDto>(`/admin/rate-cards/${rateCardId}/lines/${lineId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  }),
  deleteLine: (rateCardId: string, lineId: string) =>
    request<never>(`/admin/rate-cards/${rateCardId}/lines/${lineId}`, { method: 'DELETE' }),
  activate: (id: string) =>
    request<never>(`/rate-cards/${id}/activate`, { method: 'PATCH' }),
  /** Copie une grille (même publiée) en brouillon modifiable, avec toutes ses lignes. */
  duplicate: (id: string) =>
    request<{ id: string; name: string }>(`/rate-cards/${id}/duplicate`, { method: 'POST' }),
  // Assistants de campagne : offres de la grille d'un projet, quel que soit son statut (ADMIN)
  addOffer: (rateCardId: string, payload: OfferPayload) =>
    request<RateCardLineDto>(`/rate-cards/${rateCardId}/offers`, { method: 'POST', body: JSON.stringify(payload) }),
  updateOffer: (rateCardId: string, lineId: string, payload: OfferPayload) =>
    request<RateCardLineDto>(`/rate-cards/${rateCardId}/offers/${lineId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteOffer: (rateCardId: string, lineId: string) =>
    request<never>(`/rate-cards/${rateCardId}/offers/${lineId}`, { method: 'DELETE' }),
};

export interface OfferPayload {
  formatId: string;
  daypart: string;
  channel: string;
  grossPrice: number;
  discountMaxPct: number;
  currency: string;
  isNegotiable: boolean;
}

// ── Corbeille ─────────────────────────────────────────────────────────────────

export interface TrashItemDto {
  id: string;
  kind: string;
  kindLabel: string;
  /** Zone d'origine : la corbeille range les éléments par zone. */
  zone: string;
  zoneLabel: string;
  label: string;
  deletedAt: string;
  deletedByName: string | null;
}

export const trashApi = {
  list: () => request<TrashItemDto[]>('/trash'),
  restore: (id: string) => request<{ kind: string; label: string }>(`/trash/${id}/restore`, { method: 'POST' }),
  /** Suppression définitive : l'élément ne pourra plus être restauré. */
  purge: (id: string) => request<void>(`/trash/${id}`, { method: 'DELETE' }),
  /** Vide toute la corbeille, ou une seule zone. */
  empty: (zone?: string) => request<{ deleted: number }>('/trash/empty', { method: 'POST', body: JSON.stringify({ zone }) }),
};

// ── Scoring ───────────────────────────────────────────────────────────────────

export interface ScoringBatchRequestItem {
  formatId: string;
  daypart: import('../types').Daypart;
  channel: string;
}

export interface ScoredOptionDto {
  option: ScoringBatchRequestItem;
  scoring: import('../types').ScoringResult;
}

export const scoringApi = {
  batch: (
    options: ScoringBatchRequestItem[],
    targetSegment: string,
    rateCardId?: string
  ) =>
    request<ScoredOptionDto[]>('/scoring/batch', {
      method: 'POST',
      body: JSON.stringify({ options, targetSegment, rateCardId }),
    }),
};

// ── Audience ──────────────────────────────────────────────────────────────────

export const audienceApi = {
  segments: (formatId: string, daypart: string, channel: string) =>
    request<string[]>(
      `/audience/segments?${new URLSearchParams({ formatId, daypart, channel })}`
    ),

  create: (name: string) =>
    request<{ name: string }>('/audience/segments', { method: 'POST', body: JSON.stringify({ name }) }),

  // Segments disponibles tous formats confondus pour un projet
  allSegments: (rateCardId: string) =>
    request<string[]>(`/audience/segments/all?${new URLSearchParams({ rateCardId })}`),
};

// ── Projects ──────────────────────────────────────────────────────────────────

/** Commercial responsable d'un client (portefeuille). */
export interface AccountManagerRef {
  id: string;
  name: string;
}

export interface ClientDto {
  id: string;
  name: string;
  sector: string | null;
  accountManager: AccountManagerRef | null;
}

export interface AdminClientDto extends ClientDto, ClientBillingFields {
  isActive: boolean;
  createdAt: string;
  projectCount: number;
  accountManagerSince: string | null;
}

/** Responsable possible, avec la taille de son portefeuille. */
export interface AccountManagerDto extends AccountManagerRef {
  role: 'ADMIN' | 'COMMERCIAL';
  clientCount: number;
}

/** Statistiques de portefeuille (tableau de bord) ; ``id = null`` : clients sans responsable. */
export interface PortfolioStatDto {
  id: string | null;
  name: string;
  clientCount: number;
  invoicedYear: number;
  pendingQuotes: number;
  pendingAmount: number;
}

export interface ClientAssignmentDto {
  id: string;
  createdAt: string;
  source: 'MANUAL' | 'CLAIM' | 'AUTO' | 'BULK' | 'BACKFILL';
  sourceLabel: string;
  reason: string;
  previous: AccountManagerRef | null;
  new: AccountManagerRef | null;
  assignedBy: AccountManagerRef | null;
}

/** Filtre de portefeuille : mes clients, sans responsable, ou ceux d'un commercial. */
export type ManagerFilter = 'me' | 'none' | string;

export const clientsApi = {
  list: () => request<ClientDto[]>('/clients'),
  /** ADMIN et COMMERCIAL : création depuis le formulaire « Nouveau projet ». */
  create: (payload: { name: string; sector?: string | null } & Partial<ClientBillingFields>) =>
    request<ClientDto>('/clients', { method: 'POST', body: JSON.stringify(payload) }),
  listAdmin: () => request<AdminClientDto[]>('/admin/clients'),
  /** Fiches complètes pour le tableau des clients (tous rôles). */
  listDetails: () => request<AdminClientDto[]>('/clients?details=1'),
  accountManagers: () => request<AccountManagerDto[]>('/clients/account-managers'),
  portfolioStats: () => request<PortfolioStatDto[]>('/clients/account-managers?stats=1'),
  /** ADMIN : attribue (ou retire, ``userId=null``) le commercial responsable. */
  assign: (id: string, userId: string | null, reason = '') =>
    request<import('./salesApi').ClientDetailDto>(`/clients/${id}/assign`, { method: 'POST', body: JSON.stringify({ userId, reason }) }),
  /** COMMERCIAL : prend en charge un client sans responsable. */
  claim: (id: string) => request<import('./salesApi').ClientDetailDto>(`/clients/${id}/claim`, { method: 'POST' }),
  assignments: (id: string) => request<ClientAssignmentDto[]>(`/clients/${id}/assignments`),
  /** ADMIN : transfère tout ou partie du portefeuille d'un commercial à un autre. */
  reassign: (payload: { fromUserId: string; toUserId: string; clientIds?: string[]; reason?: string }) =>
    request<{ moved: number }>('/admin/clients/reassign', { method: 'POST', body: JSON.stringify(payload) }),
  importExcel: (file: File) => importExcel('/import/clients', file),
  /** ADMIN : ouvre l'espace client de l'entreprise, en consultation seule. */
  openPortal: (id: string) => request<{ clientId: string; name: string }>(`/clients/${id}/portal-access`, { method: 'POST' }),
  update: (id: string, payload: { name?: string; sector?: string | null }) =>
    request<AdminClientDto>(`/admin/clients/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  setActive: (id: string, isActive: boolean) =>
    request<{ id: string; isActive: boolean }>(`/admin/clients/${id}/active`, {
      method: 'PATCH',
      body: JSON.stringify({ isActive }),
    }),
};

export interface ProjectDto {
  id: string;
  reference: string;
  title: string;
  clientId: string;
  clientName: string;
  ownerId: string;
  ownerName: string;
  status: string;
  campaignStart: string | null;
  campaignEnd: string | null;
  budgetTarget: number | null;
  rateCardId: string;
  scoringSnapshot: unknown | null;
  createdAt: string;
  updatedAt: string;
  /** Commande = devis accepté du projet ; ``null`` tant que le client n'a pas accepté. */
  order: {
    quoteId: string;
    quoteReference: string;
    totalTtc: number;
    currency: string;
    acceptedAt: string | null;
    invoice: { id: string; reference: string; status: string; sentAt: string | null; totalTtc: number; amountPaid: number } | null;
  } | null;
}

export interface ProjectUpdatePayload {
  title?: string;
  clientId?: string;
  campaignStart?: string | null;
  campaignEnd?: string | null;
  budgetTarget?: number | null;
}

export interface FollowUpDto {
  id: string;
  projectId: string;
  authorId: string;
  authorName: string;
  note: string;
  dueDate: string;
  completedAt: string | null;
  createdAt: string;
}

/** Ligne de simulation telle que restituée par le serveur (prix relus dans la grille). */
export interface SimulationLineDto {
  formatId: string;
  formatLabel: string;
  daypart: import('../types').Daypart;
  channel: string;
  grossPriceUnit: number;
  quantity: number;
  discountPct: number;
  discountMaxPct: number;
  isLocked: boolean;
  scoring: import('../types').ScoringResult | null;
  grossTotal: number;
  netTotal: number;
}

export interface SimulationDto {
  id: string;
  projectId: string;
  rateCardId: string;
  label: string | null;
  lines: SimulationLineDto[];
  totalGross: number;
  totalHt: number;
  totalTtc: number;
  tvaRate: number;
  createdAt: string;
}

export interface SimulationLinePayload {
  formatId: string;
  daypart: string;
  channel: string;
  quantity: number;
  discountPct: number;
  isLocked: boolean;
  scoring: import('../types').ScoringResult | null;
}

export const projectsApi = {
  list:   ()           => request<ProjectDto[]>('/projects'),
  getOne: (id: string) => request<ProjectDto>(`/projects/${id}`),
  update: (id: string, payload: ProjectUpdatePayload) =>
    request<ProjectDto>(`/projects/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Simulations sauvegardées (brouillon du plan média)
  listSimulations: (id: string) => request<SimulationDto[]>(`/projects/${id}/simulations`),
  saveSimulation: (id: string, lines: SimulationLinePayload[], label?: string) =>
    request<SimulationDto>(`/projects/${id}/simulations`, {
      method: 'POST',
      body: JSON.stringify({ lines, ...(label ? { label } : {}) }),
    }),

  // Relances commerciales
  listFollowUps: (id: string) => request<FollowUpDto[]>(`/projects/${id}/follow-ups`),
  createFollowUp: (id: string, payload: { note: string; dueDate: string }) =>
    request<FollowUpDto>(`/projects/${id}/follow-ups`, { method: 'POST', body: JSON.stringify(payload) }),
  updateFollowUp: (id: string, followUpId: string, payload: { note?: string; dueDate?: string; completed?: boolean }) =>
    request<FollowUpDto>(`/projects/${id}/follow-ups/${followUpId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteFollowUp: (id: string, followUpId: string) =>
    request<void>(`/projects/${id}/follow-ups/${followUpId}`, { method: 'DELETE' }),
  updateStatus: (id: string, status: string) =>
    request<{ id: string; status: string }>(`/projects/${id}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    }),
  create: (payload: {
    title: string;
    clientId: string;
    campaignStart?: string;
    campaignEnd?: string;
    budgetTarget?: number;
  }) => request<{ id: string }>('/projects', { method: 'POST', body: JSON.stringify(payload) }),

  submit: (id: string, scoringSnapshot: unknown) =>
    request<never>(`/projects/${id}/submit`, {
      method: 'POST',
      body: JSON.stringify({ scoringSnapshot }),
    }),
};

// ── Administration ────────────────────────────────────────────────────────────

export interface AdminUserDto {
  id: string;
  email: string;
  name: string;
  role: import('../types/auth').UserRole;
  isActive: boolean;
  createdAt: string;
  /** Clients dont ce compte est le commercial responsable. */
  clientCount: number;
}

export const adminUsersApi = {
  list: () => request<AdminUserDto[]>('/admin/users'),
  create: (payload: { email: string; name: string; role: AdminUserDto['role']; password: string }) =>
    request<AdminUserDto>('/admin/users', { method: 'POST', body: JSON.stringify(payload) }),
  update: (id: string, payload: { name?: string; role?: AdminUserDto['role']; password?: string }) =>
    request<AdminUserDto>(`/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  setActive: (id: string, isActive: boolean) =>
    request<{ id: string; isActive: boolean }>(`/admin/users/${id}/active`, {
      method: 'PATCH',
      body: JSON.stringify({ isActive }),
    }),
};

// ── Espace visiteur public ────────────────────────────────────────────────────

export interface VisitorCatalogLine {
    formatId: string;
    formatLabel: string;
    category: string;
    durationSec: number | null;
    imageUrl: string | null;
    daypart: string;
    channel: string;
    grossPrice: number;
    discountMaxPct: number;
    currency: string;
}

export interface VisitorCatalogDto {
    rateCard: { id: string; name: string; validFrom: string } | null;
    lines: VisitorCatalogLine[];
    segments: string[];
    /** Créneaux à places limitées : des dates y sont exigées. */
    limitedSlots: Array<{ channel: string; daypart: string }>;
}

export interface VisitorRequestPayload {
    rateCardId: string | null;
    brief: {
      objective: string;
      targetSegment: string | null;
      budgetHT: number | null;
      periodStart: string | null;
      periodEnd: string | null;
      sectorCode: string | null;
    };
    contact: {
      companyName: string;
      fullName: string;
      email: string;
      phone: string | null;
      city: string | null;
      consentMarketing: boolean;
    };
    selections: Array<{
      formatId: string;
      daypart: string;
      channel: string;
      quantity: number;
      adBreakId?: string;
    }>;
    message: string | null;
}

/** Résultat de l'invitation du demandeur à la transformation d'une demande
 *  (une entreprise = un compte ; une adresse e-mail = une entreprise). */
export type RequesterAccess = 'invited' | 'member' | 'disabled' | 'none' | 'company_has_account' | 'email_elsewhere';

export interface VisitorTrackedRequest {
    reference: string;
    status: string;
    /** Espace client du demandeur : à ouvrir par GTV, invitation envoyée, ou compte activé. */
    portalAccess?: 'none' | 'invited' | 'active';
    submittedAt: string;
    brief: VisitorRequestPayload['brief'];
    plan: Array<VisitorRequestPayload['selections'][number] & {
      formatLabel: string;
      airTime?: string;
      adBreakLabel?: string;
      grossPriceUnit: number;
      grossTotal: number;
      currency: string;
    }>;
}

export interface VisitorInboxItem extends VisitorTrackedRequest {
  objective: string | null;
  companyName: string;
  fullName: string;
  email: string;
  phone: string | null;
  projectId: string | null;
  projectReference: string | null;
  clientId: string | null;
  clientName: string | null;
}

export const visitorApi = {
    catalog: () => request<VisitorCatalogDto>('/public/catalog'),
    score: (
      rateCardId: string,
      targetSegment: string | null,
      options: ScoringBatchRequestItem[]
    ) => request<ScoredOptionDto[]>('/public/scoring/batch', {
      method: 'POST',
      body: JSON.stringify({ rateCardId, targetSegment, options }),
    }),
    submit: (payload: VisitorRequestPayload) =>
      request<{ reference: string; trackingToken: string }>('/public/quote-requests', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    track: (token: string) =>
      request<VisitorTrackedRequest>(`/public/quote-requests/${encodeURIComponent(token)}`),
    inbox: () => request<VisitorInboxItem[]>('/visitor/quote-requests'),
    remove: (reference: string) =>
      request<void>(`/visitor/quote-requests/${encodeURIComponent(reference)}`, { method: 'DELETE' }),
    convert: (reference: string, payload: { clientId?: string | null; title?: string }) =>
      request<{ projectId: string; projectReference: string; clientId: string; skippedLines: number; requesterAccess: RequesterAccess; requesterWarning: string | null }>(
        `/visitor/quote-requests/${encodeURIComponent(reference)}/convert`,
        { method: 'POST', body: JSON.stringify(payload) }
      ),
    toQuote: (reference: string, payload: { clientId?: string | null; title?: string } = {}) =>
      request<{ quoteId: string; quoteReference: string; projectId: string; clientId: string; skippedLines: number; requesterAccess: RequesterAccess; requesterWarning: string | null }>(
        `/visitor/quote-requests/${encodeURIComponent(reference)}/quote`,
        { method: 'POST', body: JSON.stringify(payload) }
      ),
    updateStatus: (reference: string, status: string) =>
      request<{ reference: string; status: string }>(
        `/visitor/quote-requests/${encodeURIComponent(reference)}/status`,
        { method: 'PATCH', body: JSON.stringify({ status }) }
      ),
};
