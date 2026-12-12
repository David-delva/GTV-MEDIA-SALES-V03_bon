// Briques communes des pages de liste (Clients, Devis, Commandes, Factures, Demandes) :
// indicateurs en tête, barre d'outils, filtres à compteurs et pastille d'initiales.
import type { ReactNode } from 'react';

type KpiTone = 'default' | 'warning' | 'danger' | 'success';
const KPI_VALUE: Record<KpiTone, string> = {
  default: 'text-slate-900',
  warning: 'text-warning-700',
  danger: 'text-danger-700',
  success: 'text-success-700',
};

/** Indicateur chiffré ; cliquable quand il sert de raccourci de filtre. */
export function Kpi({ label, value, hint, tone = 'default', onClick, active = false }: {
  label: string; value: ReactNode; hint?: ReactNode; tone?: KpiTone; onClick?: () => void; active?: boolean;
}) {
  const body = (
    <>
      <span className="block text-xs font-medium text-slate-500">{label}</span>
      <span className={`mt-1 block truncate font-mono text-xl font-semibold tabular-nums sm:text-2xl ${KPI_VALUE[tone]}`}>{value}</span>
      {hint && <span className="mt-0.5 block truncate text-xs text-slate-500">{hint}</span>}
    </>
  );
  return onClick ? (
    <button type="button" onClick={onClick} aria-pressed={active}
      className={`kpi-card px-4 py-3.5 text-left hover:border-brand-200 ${active ? 'border-brand-300 ring-1 ring-brand-200' : ''}`}>
      {body}
    </button>
  ) : <div className="kpi-card px-4 py-3.5">{body}</div>;
}

/** ``narrow`` : zone de contenu étroite (colonne de navigation à côté), 4 colonnes seulement en très grand écran. */
export function KpiGrid({ children, narrow = false }: { children: ReactNode; narrow?: boolean }) {
  return <div className={`stagger grid grid-cols-2 gap-3 ${narrow ? 'xl:grid-cols-4' : 'lg:grid-cols-4'}`}>{children}</div>;
}

/** Champ de recherche avec loupe. */
export function SearchField({ value, onChange, placeholder = 'Rechercher…', label, title }: {
  value: string; onChange: (value: string) => void; placeholder?: string; label: string; title?: string;
}) {
  return (
    <div className="relative min-w-[200px] flex-1 sm:max-w-sm">
      <svg viewBox="0 0 20 20" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <circle cx="9" cy="9" r="5.5" /><path d="M13.5 13.5 17 17" strokeLinecap="round" />
      </svg>
      <input type="search" aria-label={label} title={title} value={value} placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)} className="form-control !min-h-[38px] !py-1.5 !pl-9" />
    </div>
  );
}

/** Filtres exclusifs avec compteur, au style « segmented ». */
export function FilterTabs<T extends string>({ value, onChange, options, label }: {
  value: T; onChange: (value: T) => void; label: string;
  options: Array<{ id: T; label: string; count?: number }>;
}) {
  return (
    <div className="segmented max-w-full overflow-x-auto" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={value === o.id} onClick={() => onChange(o.id)} className="whitespace-nowrap">
          {o.label}
          {o.count !== undefined && <span className="ml-1 tabular-nums text-slate-400">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Carte qui regroupe barre d'outils, filtres et tableau. */
export function ListCard({ toolbar, filters, footer, children }: {
  toolbar?: ReactNode; filters?: ReactNode; footer?: ReactNode; children: ReactNode;
}) {
  return (
    <div className="surface-card">
      {toolbar && <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-4 py-3">{toolbar}</div>}
      {filters && <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">{filters}</div>}
      {children}
      {footer && <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-2.5 text-xs text-slate-500">{footer}</div>}
    </div>
  );
}

/** En-tête de tableau commun. */
export const TABLE_HEAD = 'bg-slate-50 text-left text-2xs font-semibold uppercase tracking-wide text-slate-500';

export const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';

const AVATAR_TONES = ['bg-brand-50 text-brand-700', 'bg-success-50 text-success-700', 'bg-warning-50 text-warning-800', 'bg-violet-50 text-violet-700', 'bg-ink-100 text-ink-700'];

/** Pastille d'initiales, couleur stable par nom. */
export function Avatar({ name, size = 'md' }: { name: string; size?: 'sm' | 'md' }) {
  const tone = AVATAR_TONES[[...name].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % AVATAR_TONES.length];
  return (
    <span aria-hidden="true" className={`grid shrink-0 place-items-center rounded-full font-semibold ${tone} ${size === 'sm' ? 'h-7 w-7 text-2xs' : 'h-9 w-9 text-xs'}`}>
      {initials(name)}
    </span>
  );
}
