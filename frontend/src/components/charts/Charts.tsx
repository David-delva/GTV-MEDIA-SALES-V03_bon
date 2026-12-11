// =============================================================================
// Graphiques du tableau de bord (SVG, sans dépendance).
// Règles appliquées : une seule échelle par graphique, marques fines à bouts arrondis
// posés sur la ligne de base, 2 px d'écart entre barres voisines, grille discrète,
// valeurs et libellés en encre de texte (jamais dans la couleur de la série),
// légende dès 2 séries, infobulle au survol, vue tableau.
// Palette catégorielle dérivée de la marque GTV : bleu, ocre (jaune GTV assombri), vert.
// =============================================================================

import React, { useLayoutEffect, useRef, useState } from 'react';
import { ExportButtons, type ExportColumn } from '../ui/TableTools';
import { compactFcfa, fcfa } from '../../utils/salesFormat';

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

export function Legend({ items }: { items: Array<{ label: string; color: string }> }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600" aria-label="Légende">
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: item.color }} aria-hidden="true" />
          {item.label}
        </li>
      ))}
    </ul>
  );
}

export interface GroupedSeries { key: string; label: string; color: string }

/** Barres groupées par catégorie (ex. mois) — une seule échelle en FCFA. */
export function GroupedBarChart<T extends Record<string, number | string>>({
  data, categoryKey, categoryLabel, series, height = 240, ariaLabel,
}: {
  data: T[];
  categoryKey: keyof T;
  categoryLabel: (value: string) => string;
  series: GroupedSeries[];
  height?: number;
  ariaLabel: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const pad = { top: 12, right: 8, bottom: 26, left: 52 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const max = niceMax(Math.max(0, ...data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0))));
  const band = innerW / Math.max(1, data.length);
  const groupW = Math.min(band * 0.72, 56);
  const barW = Math.max(3, (groupW - 2 * (series.length - 1)) / series.length);
  const y = (v: number) => pad.top + innerH - (v / max) * innerH;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * max);
  const showEvery = band < 34 ? 2 : 1;

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <Legend items={series.map((s) => ({ label: s.label, color: s.color }))} />
        <button type="button" onClick={() => setTable(!table)} className="text-xs font-semibold text-brand-600 hover:underline">
          {table ? 'Voir le graphique' : 'Voir le tableau'}
        </button>
      </div>
      {table ? (
        <div className="overflow-x-auto">
          <ExportButtons title={ariaLabel.slice(0, 100)} rows={data} className="mb-2" columns={[
            ['Période', (d: T) => categoryLabel(String(d[categoryKey]))],
            ...series.map((s): ExportColumn<T> => [s.label, (d) => Number(d[s.key]) || 0]),
          ]} />
          <table className="w-full text-xs">
            <thead><tr className="text-left text-slate-500"><th className="py-1 pr-3">Période</th>{series.map((s) => <th key={s.key} className="py-1 pr-3 text-right">{s.label}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.map((d) => (
                <tr key={String(d[categoryKey])}>
                  <td className="py-1 pr-3">{categoryLabel(String(d[categoryKey]))}</td>
                  {series.map((s) => <td key={s.key} className="py-1 pr-3 text-right tabular-nums">{fcfa(Number(d[s.key]) || 0)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div ref={ref} className="relative" onMouseLeave={() => setHover(null)}>
          <svg width={width} height={height} role="img" aria-label={ariaLabel} className="block">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} stroke={GRID} strokeDasharray={t === 0 ? undefined : '3 4'} />
                <text x={pad.left - 8} y={y(t)} dy="0.32em" textAnchor="end" fontSize="11" fill={AXIS_TEXT}>{compactFcfa(t)}</text>
              </g>
            ))}
            {data.map((d, i) => {
              const x0 = pad.left + i * band + (band - groupW) / 2;
              return (
                <g key={String(d[categoryKey])}>
                  {hover === i && <rect x={pad.left + i * band} y={pad.top} width={band} height={innerH} fill={HOVER_FILL} />}
                  {series.map((s, j) => {
                    const v = Number(d[s.key]) || 0;
                    return <path key={s.key} d={barPath(x0 + j * (barW + 2), y(v), barW, pad.top + innerH - y(v))} fill={s.color} />;
                  })}
                  {i % showEvery === 0 && (
                    <text x={pad.left + i * band + band / 2} y={height - 8} textAnchor="middle" fontSize="11" fill={AXIS_TEXT}>
                      {categoryLabel(String(d[categoryKey]))}
                    </text>
                  )}
                  <rect x={pad.left + i * band} y={pad.top} width={band} height={innerH} fill="transparent"
                    onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={0}
                    aria-label={`${categoryLabel(String(d[categoryKey]))} : ${series.map((s) => `${s.label} ${fcfa(Number(d[s.key]) || 0)}`).join(', ')}`} />
                </g>
              );
            })}
          </svg>
          {hover !== null && data[hover] && (
            <div className="pointer-events-none absolute top-1 z-10 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg"
              style={{ left: Math.min(Math.max(pad.left + hover * band + band / 2 - 90, 0), width - 190), width: 180 }}>
              <p className="mb-1 font-semibold text-slate-800">{categoryLabel(String(data[hover][categoryKey]))}</p>
              {series.map((s) => (
                <p key={s.key} className="flex items-center justify-between gap-2 text-slate-600">
                  <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}</span>
                  <span className="font-semibold tabular-nums text-slate-800">{compactFcfa(Number(data[hover][s.key]) || 0)}</span>
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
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
