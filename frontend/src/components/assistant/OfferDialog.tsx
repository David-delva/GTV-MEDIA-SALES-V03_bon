// Création / modification d'un Assistant de campagne (une offre de la grille du projet).

import React, { useState } from 'react';
import { Modal } from '../ui/Modal';
import { Fcfa } from '../ui/FormInputs';
import { Alert, Field } from '../sales/SalesUi';
import { rateCardsApi, type FormatDto } from '../../services/api';
import { DAYPARTS, errorMessage } from '../../utils/salesFormat';

export interface OfferDraft {
  lineId?: string;
  formatId: string;
  daypart: string;
  channel: string;
  grossPrice: string;
  discountMaxPct: string;
  isNegotiable: boolean;
}

export function OfferDialog({ rateCardId, formats, initial, onClose, onSaved }: {
  rateCardId: string;
  formats: FormatDto[];
  initial: OfferDraft;
  onClose: () => void;
  onSaved: (draft: OfferDraft) => void;
}) {
  const [draft, setDraft] = useState(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<OfferDraft>) => setDraft((current) => ({ ...current, ...patch }));

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    const payload = {
      formatId: draft.formatId,
      daypart: draft.daypart,
      channel: draft.channel.trim(),
      grossPrice: Number(draft.grossPrice),
      discountMaxPct: Number(draft.discountMaxPct || 0),
      currency: 'FCFA',
      isNegotiable: draft.isNegotiable,
    };
    try {
      if (draft.lineId) await rateCardsApi.updateOffer(rateCardId, draft.lineId, payload);
      else await rateCardsApi.addOffer(rateCardId, payload);
      onSaved(draft);
    } catch (err) {
      setError(errorMessage(err, 'Enregistrement impossible.'));
      setSaving(false);
    }
  };

  return (
    <Modal title={draft.lineId ? 'Modifier l’assistant' : 'Nouvel assistant'} eyebrow="Assistant de campagne" onClose={onClose} closeDisabled={saving}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Format" hint="Les formats se créent dans Administration › Formats.">
          <select required value={draft.formatId} onChange={(e) => set({ formatId: e.target.value })} className="form-control">
            <option value="">— Choisir un format —</option>
            {formats.map((format) => <option key={format.id} value={format.id}>{format.label}</option>)}
          </select>
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Période">
            <select value={draft.daypart} onChange={(e) => set({ daypart: e.target.value })} className="form-control">
              {Object.entries(DAYPARTS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </Field>
          <Field label="Chaîne / support">
            <input required maxLength={50} value={draft.channel} onChange={(e) => set({ channel: e.target.value })} className="form-control" />
          </Field>
          <Field label="Tarif brut par passage">
            <Fcfa>
              <input required type="number" min="0" step="0.01" value={draft.grossPrice} onChange={(e) => set({ grossPrice: e.target.value })} className="form-control !pr-14" />
            </Fcfa>
          </Field>
          <Field label="Remise maximale (%)">
            <input type="number" min="0" max="100" step="0.01" value={draft.discountMaxPct} onChange={(e) => set({ discountMaxPct: e.target.value })} className="form-control" />
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={draft.isNegotiable} onChange={(e) => set({ isNegotiable: e.target.checked })} />
          Tarif négociable
        </label>
        <p className="text-xs text-slate-500">La modification s’applique à la grille tarifaire de ce projet. Les devis déjà créés gardent leurs prix.</p>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Annuler</button>
          <button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Enregistrement…' : 'Enregistrer'}</button>
        </div>
      </form>
    </Modal>
  );
}
