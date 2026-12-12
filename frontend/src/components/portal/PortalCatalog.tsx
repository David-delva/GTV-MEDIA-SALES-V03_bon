// =============================================================================
// Espace client — catalogue (grille tarifaire en vigueur), panier et demande de devis.
// Panier → « Continuer vers ma demande » → fenêtre avec le formulaire et la sélection.
// La demande arrive dans « Demandes » côté GTV, où elle se transforme en devis.
// =============================================================================

import React, { useEffect, useState } from 'react';
import { Modal } from '../ui/Modal';
import { Alert, Empty, Field, Loading } from '../sales/SalesUi';
import { AdBreakSelect } from '../sales/AdBreakSelect';
import type { VisitorCatalogDto, VisitorCatalogLine } from '../../services/api';
import { portalApi } from '../../services/salesApi';
import { CATEGORY_LABELS, CATEGORY_ORDER, OBJECTIVES } from '../../utils/campaignOptions';
import { catalogChannelName, catalogDaypartName, catalogProductName } from '../../utils/catalogDisplay';
import { mediaImageForFormat } from '../../utils/mediaAssets';
import { needsPeriod } from '../../utils/slots';
import { errorMessage, fcfa } from '../../utils/salesFormat';
import { confirmAction } from '../ui/ConfirmDialog';
import { Fcfa } from '../ui/FormInputs';

const EMPTY_FORM = { objective: '', targetSegment: '', budgetHT: '', periodStart: '', periodEnd: '', message: '' };

/** Panier et saisie en cours : conservés par la page pour survivre au changement d'onglet. */
export interface PortalCart {
  quantities: Record<string, number>;
  form: typeof EMPTY_FORM;
  /** Écran (heure de passage) choisi par offre. */
  breaks: Record<string, string>;
}
export const EMPTY_CART: PortalCart = { quantities: {}, form: EMPTY_FORM, breaks: {} };

const keyOf = (l: VisitorCatalogLine) => `${l.formatId}|${l.daypart}|${l.channel}`;
const details = (l: VisitorCatalogLine) =>
  `${catalogChannelName(l.channel)} · ${catalogDaypartName(l.daypart)}${l.durationSec ? ` · ${l.durationSec} s` : ''}`;

export function PortalCatalog({ cart, onChange, onSent }: {
  cart: PortalCart;
  onChange: React.Dispatch<React.SetStateAction<PortalCart>>;
  onSent: (reference: string) => void;
}) {
  const [catalog, setCatalog] = useState<VisitorCatalogDto | null>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    portalApi.catalog().then(({ data }) => setCatalog(data))
      .catch((err) => setError(errorMessage(err, 'Catalogue indisponible.')));
  }, []);

  if (!catalog) return error ? <Alert>{error}</Alert> : <Loading />;
  if (!catalog.rateCard || catalog.lines.length === 0) {
    return <Empty title="Aucune offre disponible" hint="La grille tarifaire n’est pas encore publiée." />;
  }

  const { quantities, form, breaks } = cart;
  const lines = [...catalog.lines].sort((a, b) => CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category));
  // Une offre retirée de la grille depuis son ajout ne figure plus au panier.
  const selected = lines.filter((l) => keyOf(l) in quantities);
  const total = selected.reduce((sum, l) => sum + l.grossPrice * quantities[keyOf(l)], 0);
  const incomplete = selected.some((l) => quantities[keyOf(l)] < 1);
  const dated = needsPeriod(catalog, selected);

  const setQuantity = (line: VisitorCatalogLine, value: number) => {
    const quantity = Number.isInteger(value) && value > 0 ? Math.min(value, 100000) : 0; // 0 : saisie en cours
    onChange((current) => ({ ...current, quantities: { ...current.quantities, [keyOf(line)]: quantity } }));
  };

  const remove = async (line: VisitorCatalogLine) => {
    if (!(await confirmAction({
      message: `Voulez-vous vraiment retirer « ${catalogProductName(line.formatLabel)} » de votre panier ?`,
      confirmLabel: 'Retirer',
    }))) return;
    onChange((current) => {
      const next = { ...current.quantities };
      const screens = { ...current.breaks };
      delete next[keyOf(line)];
      delete screens[keyOf(line)];
      return { ...current, quantities: next, breaks: screens };
    });
    if (selected.length === 1) setOpen(false);
  };

  const set = (key: keyof typeof EMPTY_FORM) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    const { value } = e.target;
    onChange((current) => ({ ...current, form: { ...current.form, [key]: value } }));
  };

  const cancel = () => {
    onChange(EMPTY_CART);
    setError(null);
    setOpen(false);
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy || selected.length === 0 || incomplete) return;
    setBusy(true);
    setError(null);
    try {
      const { data } = await portalApi.createRequest({
        rateCardId: catalog.rateCard!.id,
        brief: {
          objective: form.objective,
          targetSegment: form.targetSegment || null,
          budgetHT: form.budgetHT ? Number(form.budgetHT) : null,
          periodStart: form.periodStart || null,
          periodEnd: form.periodEnd || null,
          sectorCode: null,
        },
        selections: selected.map((l) => ({
          formatId: l.formatId, daypart: l.daypart, channel: l.channel, quantity: quantities[keyOf(l)],
          ...(breaks[keyOf(l)] ? { adBreakId: breaks[keyOf(l)] } : {}),
        })),
        message: form.message.trim() || null,
      });
      onChange(EMPTY_CART);
      setOpen(false);
      onSent(data.reference);
    } catch (err) {
      setError(errorMessage(err, 'La demande n’a pas pu être envoyée.'));
    } finally {
      setBusy(false);
    }
  };

  const quantityInput = (l: VisitorCatalogLine) => (
    <input type="number" required min="1" max="100000" step="1" value={quantities[keyOf(l)] || ''}
      aria-label={`Diffusions : ${catalogProductName(l.formatLabel)}, ${details(l)}`}
      onChange={(e) => setQuantity(l, Number(e.target.value))} className="form-control !w-24 text-right" />
  );

  return (
    <div className="space-y-4">
      <p className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600"><span className="h-1.5 w-1.5 rounded-full bg-gtv-green" aria-hidden="true" />Grille « {catalog.rateCard.name} » · tarifs indicatifs HT, par diffusion</p>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="grid gap-4 sm:grid-cols-2">
          {lines.map((l) => {
            const added = keyOf(l) in quantities;
            const label = catalogProductName(l.formatLabel);
            const image = mediaImageForFormat({ ...l, formatLabel: label });
            return (
              <article key={keyOf(l)} className={`surface-card overflow-hidden transition-shadow hover:shadow-md ${added ? 'ring-2 ring-brand-600/40' : ''}`}>
                <img src={image.src} alt={image.alt} loading="lazy" className="h-28 w-full object-cover" />
                <div className="space-y-2 p-4">
                  <p className="text-2xs font-semibold uppercase tracking-wide text-gtv-green">{CATEGORY_LABELS[l.category] ?? l.category}</p>
                  <h3 className="font-semibold text-slate-900">{label}</h3>
                  <p className="text-xs text-slate-500">{details(l)}</p>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="whitespace-nowrap font-mono font-semibold tabular-nums text-brand-700">{fcfa(l.grossPrice, l.currency)}</p>
                    {added ? (
                      <button type="button" className="btn-secondary !py-1.5 text-xs" onClick={() => void remove(l)}>Retirer</button>
                    ) : (
                      <button type="button" className="btn-primary !py-1.5 text-xs" onClick={() => setQuantity(l, 1)}>Ajouter au panier</button>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>

        <aside className="surface-card space-y-3 p-4 lg:sticky lg:top-24" aria-label="Mon panier">
          <h2 className="text-sm font-semibold text-slate-900">Mon panier <span className="ml-1 font-mono text-slate-400">{selected.length}</span></h2>
          {selected.length === 0 ? (
            <p className="text-sm text-slate-500">Votre panier est vide. Ajoutez des offres du catalogue.</p>
          ) : (
            <>
              <ul className="divide-y divide-slate-100">
                {selected.map((l) => (
                  <li key={keyOf(l)} className="space-y-1 py-2">
                    <p className="text-sm font-semibold text-slate-800">{catalogProductName(l.formatLabel)}</p>
                    <p className="text-xs text-slate-500">{details(l)}</p>
                    <div className="flex items-center justify-between gap-2">
                      <label className="flex items-center gap-2 text-xs text-slate-500">Diffusions {quantityInput(l)}</label>
                      <button type="button" className="text-xs font-semibold text-slate-500 hover:text-red-600" onClick={() => void remove(l)}>Retirer</button>
                    </div>
                  </li>
                ))}
              </ul>
              <p className="flex justify-between border-t border-slate-100 pt-3 text-sm text-slate-600">Total indicatif HT <span className="font-mono font-semibold tabular-nums text-slate-900">{fcfa(total)}</span></p>
              <button type="button" className="btn-primary w-full" disabled={incomplete} onClick={() => { setError(null); setOpen(true); }}>
                Continuer vers ma demande
              </button>
            </>
          )}
        </aside>
      </div>

      {open && (
        <Modal title="Ma demande de devis" eyebrow="Espace client" description="Vérifiez votre sélection puis complétez le formulaire."
          onClose={() => setOpen(false)} closeDisabled={busy}>
          <form onSubmit={(e) => void submit(e)} className="space-y-4">
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 px-3">
              {selected.map((l) => (
                <li key={keyOf(l)} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-semibold text-slate-800">{catalogProductName(l.formatLabel)}</p>
                    <p className="text-xs text-slate-500">{details(l)} · {fcfa(l.grossPrice, l.currency)}</p>
                  </div>
                  {quantityInput(l)}
                  <button type="button" className="text-xs font-semibold text-slate-500 hover:text-red-600" onClick={() => void remove(l)}>Retirer</button>
                </li>
              ))}
              <li className="flex justify-between py-2 text-sm text-slate-600">Total indicatif <span className="font-semibold tabular-nums">{fcfa(total)}</span></li>
            </ul>
            <Field label="Objectif de campagne">
              <select required value={form.objective} onChange={set('objective')} className="form-control">
                <option value="">Choisir un objectif</option>
                {OBJECTIVES.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
              </select>
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Audience recherchée">
                <select value={form.targetSegment} onChange={set('targetSegment')} className="form-control">
                  <option value="">Je ne sais pas / non communiqué</option>
                  {catalog.segments.map((segment) => <option key={segment} value={segment}>{segment}</option>)}
                </select>
              </Field>
              <Field label="Budget indicatif"><Fcfa><input type="number" min="1" value={form.budgetHT} onChange={set('budgetHT')} className="form-control !pr-14" /></Fcfa></Field>
              <Field label="Début souhaité" hint={dated ? 'Obligatoire : places limitées' : undefined}>
                <input type="date" required={dated} value={form.periodStart} onChange={set('periodStart')} className="form-control" />
              </Field>
              <Field label="Fin souhaitée">
                <input type="date" required={dated} min={form.periodStart || undefined} value={form.periodEnd} onChange={set('periodEnd')} className="form-control" />
              </Field>
            </div>
            {selected.map((l) => (
              <div key={keyOf(l)} className="empty:hidden">
                <AdBreakSelect channel={l.channel} daypart={l.daypart} formatId={l.formatId} quantity={quantities[keyOf(l)]}
                  start={form.periodStart} end={form.periodEnd} value={breaks[keyOf(l)] ?? ''}
                  title={`${catalogProductName(l.formatLabel)} · ${details(l)}`} className="rounded-lg border border-slate-200 p-3"
                  onChange={(id) => onChange((current) => ({ ...current, breaks: { ...current.breaks, [keyOf(l)]: id } }))} />
              </div>
            ))}
            <Field label="Message (facultatif)"><textarea rows={3} maxLength={5000} value={form.message} onChange={set('message')} className="form-control" /></Field>
            {error && <Alert>{error}</Alert>}
            <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row sm:justify-end">
              <button type="button" className="btn-secondary" disabled={busy} onClick={cancel}>Annuler la demande</button>
              <button type="button" className="btn-secondary" disabled={busy} onClick={() => setOpen(false)}>Modifier ma sélection</button>
              <button type="submit" className="btn-primary" disabled={busy || incomplete}>{busy ? 'Envoi…' : 'Envoyer ma demande'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
