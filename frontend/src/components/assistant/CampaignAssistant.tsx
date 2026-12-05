// =============================================================================
// GTV Media Sales — Composant : CampaignAssistant
// Module Star n°1 : affiche les options scorées et permet de les ajouter
// au simulateur budgétaire en un clic.
// =============================================================================

import React, { useMemo, useState } from 'react';
import { ScoreBadge } from '../ui/ScoreBadge';
import { lineKey, useSimulatorStore } from '../../store/simulatorStore';
import { confirmAction } from '../ui/ConfirmDialog';
import { OfferDialog, type OfferDraft } from './OfferDialog';
import { rateCardsApi, type FormatDto } from '../../services/api';
import { errorMessage } from '../../utils/salesFormat';
import type { ScoringResult, ScoringInput } from '../../types';

/** Nombre d'assistants affichés avant le bouton « Plus ». */
const VISIBLE = 3;

interface ScoredOption {
  option: Pick<ScoringInput, 'formatId' | 'daypart' | 'channel'>;
  formatLabel: string;
  grossPriceUnit: number;
  discountMaxPct: number;
  lineId: string;
  isNegotiable: boolean;
  scoring: ScoringResult;
}

interface CampaignAssistantProps {
  options: ScoredOption[];   // résultat de POST /api/scoring/batch
  isLoading: boolean;
  targetSegment: string;
  rateCardId: string;
  formats: FormatDto[];
  /** Création, modification et suppression des assistants (administrateur). */
  canManage: boolean;
  /** Le plan média du projet est modifiable : il suit les changements d'une offre. */
  canEditPlan: boolean;
  onChanged: () => Promise<void>;
}

const EMPTY_OFFER: OfferDraft = {
  formatId: '', daypart: 'PRIME', channel: '', grossPrice: '', discountMaxPct: '0', isNegotiable: true,
};

export function CampaignAssistant({
  options, isLoading, targetSegment, rateCardId, formats, canManage, canEditPlan, onChanged,
}: CampaignAssistantProps) {
  const { addLine, removeLine, lines } = useSimulatorStore();
  const [expanded, setExpanded] = useState(false);
  const [editing, setEditing] = useState<{ draft: OfferDraft; key?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  // « Ajouté » se déduit du plan lui-même : juste après une restauration ou une suppression
  const addedIds = useMemo(() => new Set(lines.map(lineKey)), [lines]);

  const handleAdd = (opt: ScoredOption) => {
    addLine({
      formatId:       opt.option.formatId,
      formatLabel:    opt.formatLabel,
      daypart:        opt.option.daypart,
      channel:        opt.option.channel,
      grossPriceUnit: opt.grossPriceUnit,
      discountMaxPct: opt.discountMaxPct,
      quantity:       1,
      discountPct:    0,
      isLocked:       false,
      scoring:        opt.scoring,
    });
  };

  const remove = async (opt: ScoredOption) => {
    const planned = canEditPlan && addedIds.has(lineKey(opt.option));
    if (!(await confirmAction({
      message: `Voulez-vous vraiment supprimer l’assistant « ${opt.formatLabel} · ${opt.option.channel} » ?`
        + `${planned ? ' Il sera aussi retiré du plan média.' : ''} Vous pourrez le restaurer depuis la corbeille.`,
    }))) return;
    setError(null);
    try {
      await rateCardsApi.deleteOffer(rateCardId, opt.lineId);
      const line = lines.find((l) => lineKey(l) === lineKey(opt.option));
      if (planned && line) removeLine(line.id);
      await onChanged();
    } catch (err) {
      setError(errorMessage(err, 'Suppression impossible.'));
    }
  };

  const saved = async (draft: OfferDraft) => {
    // L'offre modifiée figure peut-être dans le plan : sa ligne reprend le nouveau tarif.
    const line = canEditPlan && editing?.key ? lines.find((l) => lineKey(l) === editing.key) : undefined;
    if (line) {
      const { id, ...rest } = line;
      removeLine(id);
      addLine({
        ...rest,
        formatId: draft.formatId,
        formatLabel: formats.find((f) => f.id === draft.formatId)?.label ?? rest.formatLabel,
        daypart: draft.daypart as typeof rest.daypart,
        channel: draft.channel.trim(),
        grossPriceUnit: Number(draft.grossPrice),
        discountMaxPct: Number(draft.discountMaxPct || 0),
      });
    }
    setEditing(null);
    try {
      await onChanged();
    } catch (err) {
      setError(errorMessage(err, 'La liste n’a pas pu être actualisée.'));
    }
  };

  const edit = (opt: ScoredOption) => setEditing({
    key: lineKey(opt.option),
    draft: {
      lineId: opt.lineId,
      formatId: opt.option.formatId,
      daypart: opt.option.daypart,
      channel: opt.option.channel,
      grossPrice: String(opt.grossPriceUnit),
      discountMaxPct: String(opt.discountMaxPct),
      isNegotiable: opt.isNegotiable,
    },
  });

  if (isLoading) {
    return (
      <div className="space-y-3">
        {[1, 2, 3].map((i) => (
          <div key={i} className="h-20 animate-pulse rounded-xl bg-slate-100" />
        ))}
      </div>
    );
  }

  const noScore = options.length > 0 && options.every((opt) => opt.scoring.score === null);
  const shown = expanded ? options : options.slice(0, VISIBLE);
  const hidden = options.length - VISIBLE;

  return (
    <div className="space-y-3" aria-label="Options recommandées par l'assistant">
      {canManage && (
        <button type="button" className="btn-primary w-full !py-2 text-xs" onClick={() => setEditing({ draft: EMPTY_OFFER })}>
          + Nouvel assistant
        </button>
      )}
      {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</p>}

      {options.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-200 px-4 py-10 text-center">
          <p className="text-sm font-medium text-slate-500">Aucune offre à proposer</p>
          <p className="mt-1 text-xs text-slate-400">La grille tarifaire de ce projet ne contient aucune offre.</p>
        </div>
      ) : (
        <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-500">
          <strong className="text-slate-700">{targetSegment || 'Tous publics'}</strong>
          <span className="mx-1.5 text-slate-300">/</span>
          {options.length} options classées
        </p>
      )}

      {noScore && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3">
          <p className="text-sm font-bold text-amber-800">Aucune recommandation exploitable</p>
          <p className="mt-1 text-xs leading-5 text-amber-700">
            Vérifiez la disponibilité tarifaire ou choisissez un autre segment. Les données absentes ne sont pas remplacées par des valeurs fictives.
          </p>
        </div>
      )}

      {shown.map((opt) => {
        const isAdded = addedIds.has(lineKey(opt.option));

        return (
          <div
            key={opt.lineId}
            className="rounded-xl border border-slate-200 bg-white p-3 transition hover:border-slate-300 hover:shadow-[0_8px_24px_rgba(15,23,42,0.05)]"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <ScoreBadge scoring={opt.scoring} />
                <div className="min-w-0">
                  <div className="break-words text-sm font-bold text-slate-800">{opt.formatLabel}</div>
                  <div className="mt-0.5 break-words text-[11px] text-slate-500">
                    {opt.option.channel} · {opt.option.daypart} · {fmt(opt.grossPriceUnit)} FCFA/passage
                  </div>
                  {/* Transparence algorithmique : affichage du détail des critères */}
                  {opt.scoring.mode !== 'COMPLET' && (
                    <div className="mt-1 text-[11px] font-medium text-amber-700">
                      Données partielles
                    </div>
                  )}
                  {opt.scoring.reasons?.[0] && (
                    <div className="mt-1 max-w-[220px] text-[10px] leading-4 text-slate-400">
                      {opt.scoring.reasons[0]}
                    </div>
                  )}
                </div>
              </div>

              <button
                type="button"
                onClick={() => handleAdd(opt)}
                disabled={isAdded}
                aria-label={isAdded ? `${opt.formatLabel} déjà ajouté` : `Ajouter ${opt.formatLabel} au simulateur`}
                className={`shrink-0 rounded-lg px-3 py-2 text-xs font-bold transition-colors ${
                  isAdded
                    ? 'cursor-default bg-slate-100 text-slate-400'
                    : 'bg-[#0055B8] text-white hover:bg-[#00338D]'
                }`}
              >
                {isAdded ? '✓ Ajouté' : '+ Ajouter'}
              </button>
            </div>
            {canManage && (
              <div className="mt-2 flex justify-end gap-3 border-t border-slate-100 pt-2 text-[11px] font-bold">
                <button type="button" className="text-[#0055B8] hover:underline" onClick={() => edit(opt)}>Modifier</button>
                <button type="button" className="text-red-600 hover:underline" onClick={() => void remove(opt)}>Supprimer</button>
              </div>
            )}
          </div>
        );
      })}

      {hidden > 0 && (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}
          className="w-full rounded-lg border border-slate-200 bg-white py-2 text-xs font-bold text-[#0055B8] hover:bg-[#eef3fb]"
        >
          {expanded ? 'Moins' : `Plus (${hidden})`}
        </button>
      )}

      {editing && (
        <OfferDialog
          rateCardId={rateCardId}
          formats={formats}
          initial={editing.draft}
          onClose={() => setEditing(null)}
          onSaved={(draft) => void saved(draft)}
        />
      )}
    </div>
  );
}

const fmt = (n: number) =>
  new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 }).format(n);
