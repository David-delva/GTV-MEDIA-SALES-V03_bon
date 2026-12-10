// Petits composants partagés des écrans de vente.

import React from 'react';
import { INVOICE_STATUS, QUOTE_STATUS, TONE_CLASSES } from '../../utils/salesFormat';

export function Badge({ label, tone }: { label: string; tone: keyof typeof TONE_CLASSES }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-bold ring-1 ring-inset ${TONE_CLASSES[tone]}`}>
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
  const styles = {
    error: 'border-red-200 bg-red-50 text-red-700',
    success: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    info: 'border-blue-200 bg-blue-50 text-blue-800',
    warning: 'border-amber-200 bg-amber-50 text-amber-800',
  }[kind];
  return (
    <div role={kind === 'error' ? 'alert' : 'status'} className={`rounded-lg border px-4 py-3 text-sm ${styles}`}>
      {children}
    </div>
  );
}

export function Loading({ label = 'Chargement…' }: { label?: string }) {
  return <div className="surface-card px-5 py-12 text-center text-sm text-slate-500">{label}</div>;
}

export function Empty({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="surface-card px-5 py-14 text-center">
      <p className="font-semibold text-slate-700">{title}</p>
      {hint && <p className="mt-1 text-sm text-slate-400">{hint}</p>}
    </div>
  );
}

export function PdfLink({ href, label = 'PDF' }: { href: string; label?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700 transition hover:border-[#0055B8] hover:text-[#0055B8]"
    >
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M4 1.5h5.5L13 5v9.5H4z" /><path d="M9.5 1.5V5H13" /><path d="M6.5 10.5 8.5 12.5 10.5 10.5M8.5 7.5v5" />
      </svg>
      {label}
    </a>
  );
}

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-bold text-slate-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-slate-400">{hint}</span>}
    </label>
  );
}

export function SectionTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-sm font-bold uppercase tracking-wide text-slate-500">{children}</h2>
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
    <dl className="ml-auto w-full max-w-xs space-y-1 text-sm">
      {rows.map(([label, value, strong]) => (
        <div key={label} className={`flex justify-between gap-4 ${strong ? 'border-t border-slate-200 pt-1.5 text-base font-bold text-[#0055B8]' : 'text-slate-600'}`}>
          <dt>{label}</dt>
          <dd className="tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
