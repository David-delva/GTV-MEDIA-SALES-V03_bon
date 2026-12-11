import React from 'react';

/** Avoir : la facture sera refaite (commande maintenue) ou la commande est abandonnée. */
export function OrderFateChoice({ cancel, onChange }: { cancel: boolean; onChange: (cancel: boolean) => void }) {
  const options: Array<[boolean, string, string]> = [
    [false, 'La commande est maintenue', 'La facture pourra être refaite. Les places restent réservées.'],
    [true, 'La commande est annulée', 'Les places réservées sont libérées. Le devis ne pourra plus être facturé.'],
  ];
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1 text-xs font-semibold text-slate-600">Que devient la commande ?</legend>
      {options.map(([value, title, detail]) => (
        <label key={title} className={`flex cursor-pointer gap-2 rounded-lg border p-3 ${cancel === value ? 'border-brand-600 bg-blue-50/50' : 'border-slate-200'}`}>
          <input type="radio" name="order-fate" checked={cancel === value} onChange={() => onChange(value)} className="mt-0.5" />
          <span>
            <span className="block text-sm font-semibold text-slate-800">{title}</span>
            <span className="block text-xs text-slate-500">{detail}</span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}
