// Petits composants partagés des écrans de vente.

import React from 'react';
import { INVOICE_STATUS, QUOTE_STATUS, TONE_CLASSES } from '../../utils/salesFormat';

export function Badge({ label, tone }: { label: string; tone: keyof typeof TONE_CLASSES }) {
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-2xs font-medium ring-1 ring-inset ${TONE_CLASSES[tone]}`}>
      <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-current opacity-80" />
      {label}
    </span>
  );
}

export function QuoteStatusBadge({ status }: { status: string }) {
  const [label, tone] = QUOTE_STATUS[status] ?? [status, 'slate'];
  return <Badge label={label} tone={tone} />;
}

export function InvoiceStatusBadge({ status, overdueDays = 0 }: { status: string; overdueDays?: number }) {
  if (overdueDays > 0) return <Badge label={`En retard · ${overdueDays} j`} tone="red" />;
  const [label, tone] = INVOICE_STATUS[status] ?? [status, 'slate'];
  return <Badge label={label} tone={tone} />;
}

const PAYMENT_STATUS: Record<string, [string, keyof typeof TONE_CLASSES]> = {
  PENDING: ['En attente de validation', 'amber'],
  CONFIRMED: ['Validé', 'green'],
  CANCELLED: ['Annulé', 'slate'],
};

export function PaymentStatusBadge({ status, cancelledAt }: { status: string; cancelledAt?: string | null }) {
  const [label, tone] = PAYMENT_STATUS[cancelledAt ? 'CANCELLED' : status] ?? [status, 'slate'];
  return <Badge label={label} tone={tone} />;
}

export function Alert({ kind = 'error', children }: { kind?: 'error' | 'success' | 'info' | 'warning'; children: React.ReactNode }) {
  const cfg = {
    error:   { cls: 'border-danger-200 bg-danger-50 text-danger-800', icon: 'M10 3L18 17H2L10 3z', stroke: 'var(--danger)' },
    success: { cls: 'border-success-200 bg-success-50 text-success-800', icon: 'M2 10l5 5 9-9', stroke: 'var(--success)' },
    info:    { cls: 'border-brand-200 bg-brand-50 text-brand-900', icon: 'M10 9v6M10 6v.5', stroke: 'var(--gtv-blue)' },
    warning: { cls: 'border-warning-200 bg-warning-50 text-warning-800', icon: 'M10 9v4M10 15v.5', stroke: 'var(--warning)' },
  }[kind];
  return (
    <div role={kind === 'error' ? 'alert' : 'status'} className={`flex items-start gap-3 rounded-lg border px-4 py-3 text-sm animate-slide-down ${cfg.cls}`}>
      <svg viewBox="0 0 20 20" className="mt-0.5 h-4 w-4 shrink-0" fill="none" stroke={cfg.stroke} strokeWidth="2">
        <path d={cfg.icon} strokeLinecap="round" strokeLinejoin="round"/>
      </svg>
      <div className="flex-1">{children}</div>
    </div>
  );
}

export function Loading({ label = 'Chargement…' }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="surface-card p-5 animate-fade-only">
      <div className="mb-5 flex items-center gap-2.5 text-sm text-slate-500">
        <span className="h-3.5 w-3.5 rounded-full border-2 border-slate-200 border-t-brand-600 animate-spin" aria-hidden="true" />
        {label}
      </div>
      <div className="space-y-3" aria-hidden="true">
        <span className="skeleton h-3 w-1/3" />
        <span className="skeleton h-3 w-full" />
        <span className="skeleton h-3 w-11/12" />
        <span className="skeleton h-3 w-2/3" />
      </div>
    </div>
  );
}

export function Empty({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="surface-card px-5 py-16 text-center animate-fade-in">
      <div className="mx-auto mb-4 grid h-11 w-11 place-items-center rounded-full border border-slate-200 bg-slate-50">
        <svg viewBox="0 0 24 24" className="h-5 w-5 text-slate-500" fill="none" stroke="currentColor" strokeWidth="1.6">
          <path d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" strokeLinecap="round" strokeLinejoin="round"/>
        </svg>
      </div>
      <p className="font-semibold text-slate-800">{title}</p>
      {hint && <p className="mt-1.5 text-sm text-slate-500 max-w-sm mx-auto leading-relaxed">{hint}</p>}
    </div>
  );
}

export function PdfLink({ href, label = 'PDF' }: { href: string; label?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm transition-colors hover:border-brand-600 hover:text-brand-700"
    >
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M4 1.5h5.5L13 5v9.5H4z"/><path d="M9.5 1.5V5H13"/><path d="M6.5 10.5 8.5 12.5 10.5 10.5M8.5 7.5v5"/>
      </svg>
      {label}
    </a>
  );
}

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-slate-700">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-2xs text-slate-500">{hint}</span>}
    </label>
  );
}

export function SectionTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-sm font-semibold text-slate-900">{children}</h2>
      {action}
    </div>
  );
}

export function Totals({ ht, tvaRate, tva, ttc, currency, extra }: {
  ht: number; tvaRate: number; tva: number; ttc: number; currency: string;
  extra?: Array<[string, string, boolean?]>;
}) {
  const fmt = (v: number) => `${new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 }).format(v)} ${currency === 'XAF' ? 'FCFA' : currency}`;
  const rows: Array<[string, string, boolean?]> = [
    ['Total HT', fmt(ht)],
    [`TVA (${new Intl.NumberFormat('fr-FR').format(tvaRate)} %)`, fmt(tva)],
    ['Total TTC', fmt(ttc), true],
    ...(extra ?? []),
  ];
  return (
    <dl className="ml-auto w-full max-w-xs space-y-1.5 text-sm">
      {rows.map(([label, value, strong]) => (
        <div key={label} className={`flex justify-between gap-4 px-3 py-1.5 ${
          strong
            ? 'mt-1 border-t border-slate-200 pt-2.5 text-base font-semibold text-slate-900'
            : 'text-slate-600'
        }`}>
          <dt>{label}</dt>
          <dd className="font-mono tabular-nums font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
