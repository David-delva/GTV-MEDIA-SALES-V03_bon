// =============================================================================
// Nouveau devis sans projet : client, objet, lignes (grille tarifaire ou libres),
// calcul HT / TVA / TTC en direct. Le serveur recalcule et fait foi.
// =============================================================================

import React, { useEffect, useMemo, useState, type FormEvent } from 'react';
import { clientsApi, formatsApi, rateCardsApi, type ClientDto, type FormatDto, type RateCardLineDto } from '../../services/api';
import { quotesApi } from '../../services/salesApi';
import { useTva, vatTotals } from '../../hooks/useTva';
import { DAYPARTS, errorMessage, fcfa } from '../../utils/salesFormat';
import { Modal } from '../ui/Modal';
import { Alert, Field, Totals } from './SalesUi';
import { AdBreakSelect } from './AdBreakSelect';
import { confirmAction } from '../ui/ConfirmDialog';
import { Fcfa } from '../ui/FormInputs';

interface Line {
  key: number;
  /** Identifiant d'une ligne de la grille ; vide : ligne libre. */
  rateId: string;
  label: string;
  unitPrice: string;
  quantity: string;
  discount: string;
  startDate: string;
  endDate: string;
  adBreakId: string;
}

let nextKey = 1;
const emptyLine = (): Line => ({ key: nextKey++, rateId: '', label: '', unitPrice: '', quantity: '1', discount: '0', startDate: '', endDate: '', adBreakId: '' });

export function NewQuoteDialog({ initialClientId, onClose, onCreated }: {
  initialClientId?: string;
  onClose: () => void;
  onCreated: (quoteId: string) => void;
}) {
  const defaultRate = useTva();
  const [clients, setClients] = useState<ClientDto[]>([]);
  const [formats, setFormats] = useState<FormatDto[]>([]);
  const [rates, setRates] = useState<RateCardLineDto[]>([]);
  const [clientId, setClientId] = useState(initialClientId ?? '');
  const [subject, setSubject] = useState('');
  const [tvaInput, setTvaInput] = useState<string | null>(null);
  const [validity, setValidity] = useState('');
  const [conditions, setConditions] = useState('');
  const [lines, setLines] = useState<Line[]>(() => [emptyLine()]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    clientsApi.list().then(({ data }) => setClients(data)).catch((err) => setError(errorMessage(err, 'Clients indisponibles.')));
    // sans grille active, seules les lignes libres sont proposées
    Promise.all([formatsApi.list(), rateCardsApi.getActive()])
      .then(([f, card]) => { setFormats(f.data); setRates(card.data.lines); })
      .catch(() => undefined);
  }, []);

  const options = useMemo(() => {
    const seen = new Map<string, RateCardLineDto>();
    for (const rate of rates) {
      const key = `${rate.formatId}|${rate.daypart}|${rate.channel}`;
      if (!seen.has(key)) seen.set(key, rate);
    }
    return [...seen.values()];
  }, [rates]);

  const label = (rate: RateCardLineDto) =>
    `${formats.find((f) => f.id === rate.formatId)?.label ?? 'Format'} · ${DAYPARTS[rate.daypart] ?? rate.daypart} · ${rate.channel} — ${fcfa(rate.grossPrice, rate.currency)}`;

  const removeLine = async (key: Line['key']) => {
    if (await confirmAction({ message: 'Voulez-vous vraiment retirer cette ligne du devis ?', confirmLabel: 'Retirer' })) {
      setLines((c) => c.filter((l) => l.key !== key));
    }
  };

  const tvaText = tvaInput ?? (defaultRate === null ? '' : String(defaultRate));
  const rateOf = (line: Line) => options.find((r) => r.id === line.rateId);
  const lineTotal = (line: Line) => {
    const unit = rateOf(line)?.grossPrice ?? (Number(line.unitPrice) || 0);
    const gross = Math.round(unit * (Number(line.quantity) || 0) * 100) / 100;
    return Math.round(gross * (100 - (Number(line.discount) || 0))) / 100;
  };
  const totals = vatTotals(lines.reduce((sum, line) => sum + lineTotal(line), 0), Number(tvaText) || 0);

  const update = (key: number, patch: Partial<Line>) =>
    setLines((current) => current.map((line) => (line.key === key ? { ...line, ...patch } : line)));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const { data } = await quotesApi.create({
        clientId,
        subject: subject.trim(),
        ...(tvaText !== '' ? { tvaRate: Number(tvaText) } : {}),
        ...(validity ? { validityDays: Number(validity) } : {}),
        ...(conditions.trim() ? { conditions: conditions.trim() } : {}),
        lines: lines.map((line) => {
          const rate = rateOf(line);
          const common = {
            quantity: Number(line.quantity), discountPct: Number(line.discount) || 0,
            ...(rate && line.startDate ? { startDate: line.startDate, endDate: line.endDate || line.startDate } : {}),
            ...(rate && line.adBreakId ? { adBreakId: line.adBreakId } : {}),
          };
          return rate
            ? { ...common, formatId: rate.formatId, daypart: rate.daypart, channel: rate.channel }
            : { ...common, label: line.label.trim(), unitPriceHt: Number(line.unitPrice) };
        }),
      });
      onCreated(data.id);
    } catch (err) {
      setError(errorMessage(err, 'Le devis n’a pas pu être créé.'));
      setSaving(false);
    }
  };

  return (
    <Modal title="Nouveau devis" eyebrow="Sans projet" onClose={onClose} closeDisabled={saving}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Client">
          <select required value={clientId} onChange={(e) => setClientId(e.target.value)} className="form-control">
            <option value="">— Choisir un client —</option>
            {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <Field label="Objet du devis">
          <input required maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} className="form-control" placeholder="Ex. Campagne de fin d’année" />
        </Field>

        <div className="space-y-3">
          {lines.map((line, index) => {
            const rate = rateOf(line);
            return (
              <fieldset key={line.key} className="space-y-3 rounded-xl border border-slate-200 p-3">
                <legend className="px-1 text-xs font-semibold text-slate-500">Ligne {index + 1}</legend>
                <Field label="Prestation">
                  <select value={line.rateId} onChange={(e) => update(line.key, { rateId: e.target.value, discount: '0', adBreakId: '' })} className="form-control">
                    <option value="">Ligne libre (désignation et prix saisis)</option>
                    {options.map((r) => <option key={r.id} value={r.id}>{label(r)}</option>)}
                  </select>
                </Field>
                {!rate && (
                  <div className="grid gap-3 sm:grid-cols-[1fr_160px]">
                    <Field label="Désignation"><input required maxLength={200} value={line.label} onChange={(e) => update(line.key, { label: e.target.value })} className="form-control" /></Field>
                    <Field label="Prix unitaire HT"><Fcfa><input required type="number" min={0} step="0.01" value={line.unitPrice} onChange={(e) => update(line.key, { unitPrice: e.target.value })} className="form-control !pr-14" /></Fcfa></Field>
                  </div>
                )}
                <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-3">
                  <Field label="Quantité"><input required type="number" min={1} max={100000} step={1} value={line.quantity} onChange={(e) => update(line.key, { quantity: e.target.value })} className="form-control" /></Field>
                  <Field label={rate ? `Remise % (≤ ${rate.discountMaxPct})` : 'Remise %'}>
                    <input type="number" min={0} max={rate ? rate.discountMaxPct : 100} step="0.01" value={line.discount} onChange={(e) => update(line.key, { discount: e.target.value })} className="form-control" />
                  </Field>
                  <p className="pb-2 text-right text-sm font-semibold tabular-nums text-slate-800">{fcfa(lineTotal(line))} HT</p>
                </div>
                {rate && (
                  <div className="grid grid-cols-2 gap-3">
                    <Field label="Diffusion du">
                      <input type="date" value={line.startDate} onChange={(e) => update(line.key, { startDate: e.target.value })} className="form-control" />
                    </Field>
                    <Field label="au" hint="Vide : même jour">
                      <input type="date" value={line.endDate} min={line.startDate || undefined} required={false} onChange={(e) => update(line.key, { endDate: e.target.value })} className="form-control" />
                    </Field>
                  </div>
                )}
                {rate && (
                  <AdBreakSelect staff channel={rate.channel} daypart={rate.daypart} formatId={rate.formatId} quantity={Number(line.quantity)}
                    start={line.startDate} end={line.endDate} value={line.adBreakId} onChange={(adBreakId) => update(line.key, { adBreakId })} />
                )}
                {lines.length > 1 && (
                  <button type="button" className="text-xs font-semibold text-slate-500 hover:text-red-600" onClick={() => void removeLine(line.key)}>Retirer la ligne</button>
                )}
              </fieldset>
            );
          })}
          <button type="button" className="text-sm font-semibold text-brand-600 hover:underline" onClick={() => setLines((c) => [...c, emptyLine()])}>+ Ajouter une ligne</button>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="TVA (%)"><input type="number" min={0} max={100} step="0.01" value={tvaText} onChange={(e) => setTvaInput(e.target.value)} className="form-control" /></Field>
          <Field label="Validité (jours)" hint="Vide : durée par défaut"><input type="number" min={1} max={365} value={validity} onChange={(e) => setValidity(e.target.value)} className="form-control" /></Field>
        </div>
        <Field label="Conditions" hint="Vide : conditions par défaut">
          <textarea rows={2} maxLength={5000} value={conditions} onChange={(e) => setConditions(e.target.value)} className="form-control" />
        </Field>
        <Totals ht={totals.ht} tvaRate={Number(tvaText) || 0} tva={totals.tva} ttc={totals.ttc} currency="FCFA" />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Annuler</button>
          <button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Création…' : 'Créer le devis'}</button>
        </div>
      </form>
    </Modal>
  );
}
