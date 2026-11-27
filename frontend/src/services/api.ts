// =============================================================================
// GTV Media Sales — Couche service API (client HTTP centralisé)
// POURQUOI centraliser : un seul endroit pour gérer la session Django (cookie),
// le jeton CSRF, les erreurs réseau et le baseURL. Aucun composant ne fait de
// fetch direct.
// Authentification : cookie de session HttpOnly (`sessionid`) + en-tête
// `X-CSRFToken` sur les requêtes non sûres. Plus aucun JWT.
// =============================================================================

const BASE_URL = import.meta.env.VITE_API_URL ?? '/api';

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
const isAuthPath = (path: string) => path.startsWith('/auth/');

/** Demande au serveur de poser le cookie `csrftoken` (appelé au démarrage de l'app). */
export async function ensureCsrfCookie(): Promise<void> {
  await fetch(`${BASE_URL}/auth/csrf`, { credentials: 'include' });
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  retryCsrf = true
): Promise<{ data: T; status: number }> {
  const method = (options.method ?? 'GET').toUpperCase();
  const unsafe = !SAFE_METHODS.has(method);

  if (unsafe && !readCookie('csrftoken')) await ensureCsrfCookie();
  const csrf = unsafe ? readCookie('csrftoken') : null;

  const res = await fetch(`${BASE_URL}${path}`, {
    ...options,
    credentials: 'include',
    headers: {
      ...(options.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(csrf ? { 'X-CSRFToken': csrf } : {}),
      ...options.headers,
    },
  });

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

// ── Authentification (session Django) ────────────────────────────────────────

import type { AuthUser } from '../types/auth';

export const authApi = {
  login: (email: string, password: string) =>
    request<{ user: AuthUser }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  me: () => request<{ user: AuthUser }>('/auth/me'),
};

// ── Formats ──────────────────────────────────────────────────────────────────

export interface FormatDto {
  id: string;
  code: string;
  label: string;
  category: string;
  durationSec: number | null;
}

export const formatsApi = {
  list: () => request<FormatDto[]>('/formats'),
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

export const rateCardsApi = {
  getActive: () => request<ActiveRateCardDto>('/rate-cards/active'),
  listAdmin: () => request<AdminRateCardDto[]>('/admin/rate-cards'),
  create: (payload: { name: string; validFrom: string; validTo?: string }) =>
    request<{ id: string }>('/rate-cards', { method: 'POST', body: JSON.stringify(payload) }),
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
      `/audience/segments?formatId=${formatId}&daypart=${daypart}&channel=${channel}`
    ),

  // Segments disponibles tous formats confondus pour un projet
  allSegments: (rateCardId: string) =>
    request<string[]>(`/audience/segments/all?rateCardId=${rateCardId}`),
};

// ── Projects ──────────────────────────────────────────────────────────────────

export interface ClientDto {
  id: string;
  name: string;
  sector: string | null;
}

export const clientsApi = {
  list: () => request<ClientDto[]>('/clients'),
};

export interface ProjectDto {
  id: string;
  reference: string;
  title: string;
  clientId: string;
  status: string;
  campaignStart: string | null;
  campaignEnd: string | null;
  budgetTarget: number | null;
  rateCardId: string;
  scoringSnapshot: unknown | null;
}

export const projectsApi = {
  list:   ()           => request<ProjectDto[]>('/projects'),
  getOne: (id: string) => request<ProjectDto>(`/projects/${id}`),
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
}

export const adminUsersApi = {
  list: () => request<AdminUserDto[]>('/admin/users'),
  create: (payload: { email: string; name: string; role: AdminUserDto['role']; password: string }) =>
    request<AdminUserDto>('/admin/users', { method: 'POST', body: JSON.stringify(payload) }),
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
    }>;
    message: string | null;
}

export interface VisitorTrackedRequest {
    reference: string;
    status: string;
    submittedAt: string;
    brief: VisitorRequestPayload['brief'];
    plan: Array<VisitorRequestPayload['selections'][number] & {
      formatLabel: string;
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
    updateStatus: (reference: string, status: string) =>
      request<{ reference: string; status: string }>(
        `/visitor/quote-requests/${encodeURIComponent(reference)}/status`,
        { method: 'PATCH', body: JSON.stringify({ status }) }
      ),
};
