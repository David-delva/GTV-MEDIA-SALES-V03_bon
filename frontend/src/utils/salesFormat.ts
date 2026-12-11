// Formatage partagé des écrans de vente (montants FCFA, dates, statuts).

const NUMBER = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 });
const NUMBER_2 = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 });
const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' });
const DATE_TIME = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' });

export function fcfa(value: number | null | undefined, currency = 'FCFA'): string {
  const amount = Number(value ?? 0);
  const unit = currency === 'XAF' ? 'FCFA' : currency;
  return `${Number.isInteger(amount) ? NUMBER.format(amount) : NUMBER_2.format(amount)} ${unit}`;
}

/** Nombre entier au format français, sans unité (ex. 1 250 000). */
export function fnum(value: number): string {
  return NUMBER.format(value);
}

/** Montant compact pour les axes et tuiles : 1,2 M ; 850 k. */
export function compactFcfa(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1e9) return `${NUMBER_2.format(value / 1e9)} Md`;
  if (abs >= 1e6) return `${new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 1 }).format(value / 1e6)} M`;
  if (abs >= 1e3) return `${NUMBER.format(value / 1e3)} k`;
  return NUMBER.format(value);
}

export function pct(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : `${NUMBER_2.format(value)} %`;
}

/** Date ISO ``AAAA-MM-JJ`` ou horodatage → « 3 déc. 2026 ». Les dates seules restent locales. */
export function fdate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T12:00:00`) : new Date(value);
  return Number.isNaN(date.getTime()) ? value : DATE.format(date);
}

export function fdatetime(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : DATE_TIME.format(date);
}

/** Date d'une pièce suivie de l'heure de son enregistrement (générée par le serveur).
 *  Si la date affichée n'est pas celle de l'enregistrement, aucune heure n'est inventée. */
export function fdateAt(date: string, timestamp: string | null | undefined): string {
  const moment = timestamp ? new Date(timestamp) : null;
  if (!moment || Number.isNaN(moment.getTime())) return fdate(date);
  const day = `${moment.getFullYear()}-${String(moment.getMonth() + 1).padStart(2, '0')}-${String(moment.getDate()).padStart(2, '0')}`;
  return day === date ? fdatetime(timestamp) : fdate(date);
}

export function airTimeLabel(airTime: string | null | undefined, label?: string | null): string {
  return airTime ? `Passage prévu vers ${airTime}${label ? ` · ${label}` : ''}` : '';
}

export function periodLabel(start: string | null, end: string | null): string {
  if (!start || !end) return '';
  return start === end ? `Diffusion le ${fdate(start)}` : `Diffusion du ${fdate(start)} au ${fdate(end)}`;
}

export function todayIso(): string {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}

type Tone = 'slate' | 'blue' | 'green' | 'amber' | 'red' | 'violet';

export const TONE_CLASSES: Record<Tone, string> = {
  slate: 'bg-ink-50 text-ink-700 ring-ink-200',
  blue: 'bg-brand-50 text-brand-800 ring-brand-200',
  green: 'bg-success-50 text-success-800 ring-success-200',
  amber: 'bg-warning-50 text-warning-800 ring-warning-200',
  red: 'bg-danger-50 text-danger-800 ring-danger-200',
  violet: 'bg-violet-50 text-violet-800 ring-violet-200',
};

export const QUOTE_STATUS: Record<string, [string, Tone]> = {
  DRAFT: ['Brouillon', 'slate'],
  SENT: ['Envoyé — en attente', 'blue'],
  ACCEPTED: ['Accepté', 'green'],
  REFUSED: ['Refusé', 'red'],
  EXPIRED: ['Expiré', 'amber'],
  REPLACED: ['Remplacé', 'slate'],
  CANCELLED: ['Annulé', 'red'],
};

export const INVOICE_STATUS: Record<string, [string, Tone]> = {
  ISSUED: ['À payer', 'blue'],
  PARTIALLY_PAID: ['Partiellement payée', 'amber'],
  PAID: ['Payée', 'green'],
  CANCELLED: ['Annulée (avoir)', 'slate'],
};

export const PROJECT_STATUS: Record<string, string> = {
  DRAFT: 'Brouillon',
  SUBMITTED: 'Soumis',
  NEGOTIATION: 'Négociation',
  CLOSED_WON: 'Gagné',
  CLOSED_LOST: 'Perdu',
};

export const DAYPARTS: Record<string, string> = { PRIME: 'Prime time', DAY: 'Journée', NUIT: 'Nuit', WEEKEND: 'Week-end' };

export function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}
