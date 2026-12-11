// =============================================================================
// Graphiques du tableau de bord (SVG, sans dépendance).
// Règles appliquées : une seule échelle par graphique, marques fines à bouts arrondis
// posés sur la ligne de base, 2 px d'écart entre barres voisines, grille discrète,
// valeurs et libellés en encre de texte (jamais dans la couleur de la série),
// légende dès 2 séries, infobulle au survol, vue tableau.
// Palette catégorielle dérivée de la marque GTV : bleu, ocre (jaune GTV assombri), vert.
// =============================================================================

import React, { useLayoutEffect, useRef, useState } from 'react';
import { fcfa } from '../../utils/salesFormat';

export const SERIES = ['#0055B8', '#B47B07', '#008A3D'] as const;
export const GRID = '#E8EBF0';
export const AXIS_TEXT = '#636D80';
export const HOVER_FILL = '#F6F7F9';

export function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(640);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(260, Math.floor(entry.contentRect.width))));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

export function niceMax(value: number): number {
  if (value <= 0) return 1;
  const exp = Math.pow(10, Math.floor(Math.log10(value)));
  const steps = [1, 2, 2.5, 5, 10];
  for (const s of steps) if (s * exp >= value) return s * exp;
  return 10 * exp;
}

/** Barre verticale : coins arrondis (4 px) en haut seulement, posée sur la base. */
export function barPath(x: number, y: number, w: number, h: number): string {
  if (h <= 0) return '';
  const r = Math.min(4, w / 2, h);
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

/** Barres horizontales à une série, valeur affichée en clair à droite (lecture sans couleur). */
export function HBarList({ items, format = (v) => fcfa(v), color = SERIES[0], empty = 'Aucune donnée sur la période.', sub }: {
  items: Array<{ label: string; value: number; href?: string }>;
  format?: (value: number) => string;
  color?: string;
  empty?: string;
  sub?: (index: number) => string | null;
}) {
  if (items.length === 0 || items.every((i) => !i.value)) return <p className="py-6 text-center text-sm text-slate-400">{empty}</p>;
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <ul className="space-y-2.5">
      {items.map((item, index) => (
        <li key={`${item.label}-${index}`} title={`${item.label} : ${format(item.value)}`}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-xs">
            <span className="truncate font-semibold text-slate-700">{item.label}{sub?.(index) ? <span className="ml-1 font-normal text-slate-400">{sub(index)}</span> : null}</span>
            <span className="shrink-0 font-semibold tabular-nums text-slate-800">{format(item.value)}</span>
          </div>
          <div className="h-2 rounded-full bg-slate-100">
            <div className="h-2 rounded-full" style={{ width: `${Math.max(item.value > 0 ? 2 : 0, (item.value / max) * 100)}%`, background: color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

export function KpiTile({ label, value, hint, delta, tone = 'default' }: {
  label: string;
  value: string;
  hint?: string;
  delta?: number | null;
  tone?: 'default' | 'alert';
}) {
  return (
    <div className={`kpi-card py-4 pl-5 pr-4 ${tone === 'alert' ? 'alert' : ''}`}>
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={`mt-1.5 font-mono text-[1.375rem] font-semibold leading-tight tracking-tight stat-value ${tone === 'alert' ? 'text-danger-700' : 'text-slate-900'}`}>
        {value}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        {delta !== undefined && delta !== null && (
          <span className={`inline-flex items-center gap-1 font-mono text-2xs font-medium ${
            delta >= 0 ? 'text-success-700' : 'text-danger-700'
          }`}>
            <span aria-hidden="true">{delta >= 0 ? '▲' : '▼'}</span>{Math.abs(delta).toLocaleString('fr-FR')} %
          </span>
        )}
        {hint && <span>{hint}</span>}
      </div>
    </div>
  );
}
