import React, { useEffect, useState } from 'react';
import { adBreakApi, type AdBreakOptionDto } from '../../services/salesApi';

/** Choix de l'heure de passage (écran publicitaire) d'une offre. N'affiche rien si l'offre n'a
 *  pas d'écran. Les horaires complets sur la période choisie sont grisés. */
export function AdBreakSelect({ channel, daypart, formatId, quantity, start, end, value, onChange, staff = false, excludeQuote, className = '', title }: {
  channel: string;
  daypart: string;
  formatId: string;
  quantity: number;
  start: string;
  end: string;
  value: string;
  onChange: (id: string) => void;
  staff?: boolean;
  excludeQuote?: string;
  className?: string;
  /** Offre concernée, quand plusieurs choix se suivent. */
  title?: string;
}) {
  const [options, setOptions] = useState<AdBreakOptionDto[]>([]);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      adBreakApi.options({ channel, daypart, formatId, quantity: String(quantity || 1), start, end: end || start, excludeQuote }, staff)
        .then(({ data }) => { if (active) setOptions(data); })
        .catch(() => { if (active) setOptions([]); }); // le serveur contrôle de toute façon à l'envoi
    }, 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [channel, daypart, formatId, quantity, start, end, staff, excludeQuote]);

  if (options.length === 0) return null;
  const chosen = options.find((o) => o.id === value);

  return (
    <label className={`block text-xs font-semibold text-slate-600 ${className}`}>
      {title && <span className="mb-1 block text-sm text-slate-800">{title}</span>}
      Heure de passage (facultatif)
      <select value={value} onChange={(e) => onChange(e.target.value)} className="form-control mt-1">
        <option value="">Sans préférence d’horaire</option>
        {options.map((o) => (
          <option key={o.id} value={o.id} disabled={o.fits === false && o.id !== value}>
            {o.airTime} · {o.label}{o.fits === false ? ' — complet sur ces dates' : ''}
          </option>
        ))}
      </select>
      <span className={`mt-1 block text-2xs font-normal ${chosen?.fits === false ? 'text-red-600' : 'text-slate-400'}`}>
        {chosen?.fits === false ? 'Veuillez s’il vous plaît choisir un autre créneau.'
          : !start ? 'Choisissez les dates pour voir les horaires libres.' : 'Horaire indicatif.'}
      </span>
    </label>
  );
}
