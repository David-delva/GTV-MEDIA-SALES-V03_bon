// =============================================================================
// Graphiques interactifs du tableau de bord (SVG, sans dépendance) :
// tendance (barres ↔ courbes), anneau et tunnel de vente.
// =============================================================================

import React, { useState } from 'react';
import { compactFcfa, fcfa } from '../../utils/salesFormat';
import { AXIS_TEXT, barPath, GRID, HOVER_FILL, niceMax, useWidth } from './Charts';

export const CATEGORICAL = ['#0055B8', '#B47B07', '#008A3D', '#7A5DB0', '#C0532F', '#2F7A8C', '#8C95A6'] as const;

export interface TrendSeries { key: string; label: string; color: string }

/**
 * Tendance multi-séries : bascule barres / courbes, séries masquables en cliquant la légende,
 * repère vertical + infobulle qui suit la souris (ou le clavier : flèches gauche/droite).
 */
export function TrendChart<T extends { key: string }>({ data, series, label, formatValue = compactFcfa, height = 280, ariaLabel }: {
  data: T[];
  series: TrendSeries[];
  label: (point: T) => string;
  formatValue?: (value: number) => string;
  height?: number;
  ariaLabel: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [mode, setMode] = useState<'bars' | 'lines'>('bars');
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [hover, setHover] = useState<number | null>(null);
  const visible = series.filter((s) => !hidden.has(s.key));
  const pad = { top: 12, right: 12, bottom: 28, left: 52 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const value = (d: T, key: string) => Number((d as unknown as Record<string, number>)[key]) || 0;
  const max = niceMax(Math.max(0, ...data.flatMap((d) => visible.map((s) => value(d, s.key)))));
  const y = (v: number) => pad.top + innerH - (Math.max(0, v) / max) * innerH;
  const band = data.length ? innerW / data.length : innerW;
  const xc = (i: number) => pad.left + i * band + band / 2;
  const ticks = [0, max / 4, max / 2, (max * 3) / 4, max];
  const showEvery = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(innerW / 64))));
  const groupW = Math.min(band * 0.78, 48 * Math.max(1, visible.length));
  const barW = Math.max(3, groupW / Math.max(1, visible.length) - 2);

  const toggle = (key: string) => setHidden((cur) => {
    const next = new Set(cur);
    if (next.has(key)) next.delete(key);
    else if (next.size < series.length - 1) next.add(key); // garde toujours une série visible
    return next;
  });
  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setHover(Math.min(data.length - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * data.length))));
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowRight') { e.preventDefault(); setHover((h) => Math.min(data.length - 1, (h ?? -1) + 1)); }
    if (e.key === 'ArrowLeft') { e.preventDefault(); setHover((h) => Math.max(0, (h ?? data.length) - 1)); }
    if (e.key === 'Escape') setHover(null);
  };

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Séries affichées">
          {series.map((s) => {
            const off = hidden.has(s.key);
            return (
              <button key={s.key} type="button" aria-pressed={!off} onClick={() => toggle(s.key)}
                className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ring-1 transition ${off ? 'text-slate-400 ring-slate-200' : 'text-slate-700 ring-slate-300 hover:bg-slate-50'}`}>
                <span className="h-2.5 w-2.5 rounded-sm" style={{ background: off ? '#C5CBD6' : s.color }} />{s.label}
              </button>
            );
          })}
        </div>
        <div className="ml-auto flex rounded-md bg-slate-100 p-0.5" role="group" aria-label="Type de graphique">
          {(['bars', 'lines'] as const).map((m) => (
            <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}
              className={`rounded px-2.5 py-1 text-xs font-semibold ${mode === m ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}`}>
              {m === 'bars' ? 'Barres' : 'Courbes'}
            </button>
          ))}
        </div>
      </div>
      <div ref={ref} className="relative" onMouseLeave={() => setHover(null)}>
        <svg width={width} height={height} role="img" aria-label={ariaLabel} className="block" tabIndex={0} onKeyDown={onKey} onBlur={() => setHover(null)}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} stroke={GRID} strokeDasharray={t === 0 ? undefined : '3 4'} />
              <text x={pad.left - 8} y={y(t)} dy="0.32em" textAnchor="end" fontSize="11" fill={AXIS_TEXT}>{formatValue(t)}</text>
            </g>
          ))}
          {hover !== null && <rect x={pad.left + hover * band} y={pad.top} width={band} height={innerH} fill={HOVER_FILL} />}
          {mode === 'bars' && data.map((d, i) => (
            <g key={d.key}>
              {visible.map((s, j) => {
                const x0 = xc(i) - groupW / 2 + j * (groupW / visible.length);
                const v = value(d, s.key);
                return <path key={s.key} d={barPath(x0 + 1, y(v), barW, pad.top + innerH - y(v))} fill={s.color} opacity={hover === null || hover === i ? 1 : 0.55} />;
              })}
            </g>
          ))}
          {mode === 'lines' && visible.map((s) => {
            const pts = data.map((d, i) => `${xc(i)},${y(value(d, s.key))}`).join(' ');
            return (
              <g key={s.key}>
                <polygon points={`${xc(0)},${y(0)} ${pts} ${xc(data.length - 1)},${y(0)}`} fill={s.color} opacity={0.08} />
                <polyline points={pts} fill="none" stroke={s.color} strokeWidth={2.25} strokeLinejoin="round" strokeLinecap="round" />
                {data.map((d, i) => (hover === i || data.length <= 14) && (
                  <circle key={d.key} cx={xc(i)} cy={y(value(d, s.key))} r={hover === i ? 5 : 3} fill="#fff" stroke={s.color} strokeWidth={2} />
                ))}
              </g>
            );
          })}
          {data.map((d, i) => i % showEvery === 0 && (
            <text key={d.key} x={xc(i)} y={height - 8} textAnchor="middle" fontSize="11" fill={AXIS_TEXT}>{label(d)}</text>
          ))}
          <rect x={pad.left} y={pad.top} width={innerW} height={innerH} fill="transparent" onMouseMove={onMove} onMouseEnter={onMove} />
        </svg>
        {hover !== null && data[hover] && (
          <div className="pointer-events-none absolute top-1 z-10 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg"
            style={{ left: Math.min(Math.max(xc(hover) - 95, 0), width - 200), width: 190 }}>
            <p className="mb-1 font-semibold text-slate-800">{label(data[hover])}</p>
            {visible.map((s) => (
              <p key={s.key} className="flex items-center justify-between gap-2 text-slate-600">
                <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}</span>
                <span className="font-semibold tabular-nums text-slate-800">{formatValue(value(data[hover], s.key))}</span>
              </p>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** Anneau interactif : survol d'une part ou de sa ligne de légende, total ou part survolée au centre. */
export function DonutChart({ items, format = (v) => fcfa(v), empty = 'Aucune donnée.', centerLabel = 'Total' }: {
  items: Array<{ label: string; value: number }>;
  format?: (value: number) => string;
  empty?: string;
  centerLabel?: string;
}) {
  const [active, setActive] = useState<number | null>(null);
  const total = items.reduce((a, i) => a + i.value, 0);
  if (total <= 0) return <p className="py-6 text-center text-sm text-slate-400">{empty}</p>;
  const R = 62, r = 40, C = 80;
  let angle = -Math.PI / 2;
  const arcs = items.map((item, i) => {
    const sweep = (item.value / total) * Math.PI * 2;
    const a0 = angle;
    const a1 = angle + Math.min(sweep, Math.PI * 2 - 0.0001);
    angle += sweep;
    const grow = active === i ? 5 : 0;
    const p = (rad: number, a: number) => `${C + rad * Math.cos(a)},${C + rad * Math.sin(a)}`;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const d = `M${p(R + grow, a0)} A${R + grow},${R + grow} 0 ${large} 1 ${p(R + grow, a1)} L${p(r, a1)} A${r},${r} 0 ${large} 0 ${p(r, a0)} Z`;
    return { d, color: CATEGORICAL[i % CATEGORICAL.length] };
  });
  const shown = active !== null ? items[active] : null;
  return (
    <div className="flex flex-wrap items-center gap-5">
      <svg width={160} height={160} role="img" aria-label={`Répartition : ${items.map((i) => `${i.label} ${format(i.value)}`).join(', ')}`}
        className="shrink-0" onMouseLeave={() => setActive(null)}>
        {arcs.map((a, i) => (
          <path key={items[i].label} d={a.d} fill={a.color} stroke="#fff" strokeWidth={1.5} opacity={active === null || active === i ? 1 : 0.45}
            onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} tabIndex={0} style={{ cursor: 'pointer', transition: 'opacity .15s' }} />
        ))}
        <text x={C} y={C - 6} textAnchor="middle" fontSize="10" fill={AXIS_TEXT}>{shown ? `${Math.round((shown.value / total) * 100)} %` : centerLabel}</text>
        <text x={C} y={C + 10} textAnchor="middle" fontSize="12" fontWeight="700" fill="#151A24">{compactFcfa(shown ? shown.value : total)}</text>
      </svg>
      <ul className="min-w-[150px] flex-1 space-y-1.5 text-xs">
        {items.map((item, i) => (
          <li key={item.label} onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)}
            className={`flex items-center gap-2 rounded px-1.5 py-1 ${active === i ? 'bg-slate-100' : ''}`}>
            <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: CATEGORICAL[i % CATEGORICAL.length] }} />
            <span className="min-w-0 flex-1 truncate font-semibold text-slate-700">{item.label}</span>
            <span className="tabular-nums text-slate-800">{format(item.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Tunnel de vente : largeur proportionnelle à la plus grande étape, taux de passage entre étapes. */
export function FunnelChart({ steps }: { steps: Array<{ key: string; label: string; count: number; amount: number }> }) {
  const [active, setActive] = useState<string | null>(null);
  const top = Math.max(1, ...steps.map((s) => s.count));
  return (
    <ul className="space-y-2">
      {steps.map((s, i) => {
        const prev = i > 0 ? steps[i - 1].count : 0;
        const rate = i > 0 && prev > 0 ? Math.round((s.count / prev) * 100) : null;
        return (
          <li key={s.key} onMouseEnter={() => setActive(s.key)} onMouseLeave={() => setActive(null)}>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-xs">
              <span className="font-semibold text-slate-700">{s.label}</span>
              <span className="tabular-nums text-slate-500">
                {rate !== null && <span className="mr-2 text-2xs text-slate-400">{rate} % de l’étape précédente</span>}
                <span className="font-semibold text-slate-800">{s.count}</span>
                {s.amount > 0 && <span className="ml-2">{compactFcfa(s.amount)}</span>}
              </span>
            </div>
            <div className="h-6 rounded bg-slate-100">
              <div className="h-6 rounded transition-all" style={{
                width: `${Math.max(s.count > 0 ? 3 : 0, (s.count / top) * 100)}%`,
                background: CATEGORICAL[i % CATEGORICAL.length], opacity: active === null || active === s.key ? 1 : 0.5,
              }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
