// =============================================================================
// GTV Media Sales — Hook : useWorkspaceData
// Charge toutes les données nécessaires à la page ProjectWorkspace :
//   1. Grille tarifaire DU PROJET (formats + lignes tarifaires) : un projet garde
//      sa grille même après l'activation d'une nouvelle grille
//   2. Segments d'audience disponibles
//   3. Déclenche le scoring batch quand le segment change
//
// POURQUOI un hook dédié et non du fetch dans le composant :
// Sépare la logique de chargement de la logique d'affichage.
// Le composant reste déclaratif, le hook gère l'async.
// =============================================================================

import { useState, useEffect, useCallback } from 'react';
import {
  rateCardsApi,
  audienceApi,
  scoringApi,
  type RateCardDetailDto,
  type ScoredOptionDto,
  type RateCardLineDto,
  type FormatDto,
} from '../services/api';
import { formatsApi } from '../services/api';

interface WorkspaceData {
  rateCard: RateCardDetailDto | null;
  formats: FormatDto[];
  availableSegments: string[];
  scoredOptions: EnrichedScoredOption[];
  isLoadingRateCard: boolean;
  isLoadingOptions: boolean;
  error: string | null;
  /** Erreur du scoring : n'empêche pas d'utiliser l'espace de travail. */
  optionsError: string | null;
  fetchOptionsForSegment: (segment: string) => Promise<void>;
  /** Crée un segment cible, l'ajoute au menu et retourne son nom. */
  createSegment: (name: string) => Promise<string>;
  /** Relit la grille après l'ajout, la modification ou la suppression d'un assistant. */
  reloadRateCard: () => Promise<void>;
}

// Option scorée enrichie avec les données tarifaires et le label format
export interface EnrichedScoredOption extends ScoredOptionDto {
  formatLabel: string;
  grossPriceUnit: number;
  discountMaxPct: number;
  lineId: string;
  isNegotiable: boolean;
}

export function useWorkspaceData(projectRateCardId?: string): WorkspaceData {
  const [rateCard, setRateCard]               = useState<RateCardDetailDto | null>(null);
  const [formats, setFormats]                 = useState<FormatDto[]>([]);
  const [availableSegments, setSegments]      = useState<string[]>([]);
  const [scoredOptions, setScoredOptions]     = useState<EnrichedScoredOption[]>([]);
  const [isLoadingRateCard, setLoadingCard]   = useState(true);
  const [isLoadingOptions, setLoadingOptions] = useState(false);
  const [error, setError]                     = useState<string | null>(null);
  const [optionsError, setOptionsError]       = useState<string | null>(null);

  // Chargement initial : grille tarifaire + formats + segments disponibles
  useEffect(() => {
    if (!projectRateCardId) return; // projet pas encore chargé
    let cancelled = false;

    async function load(rateCardId: string) {
      setLoadingCard(true);
      setError(null);
      setScoredOptions([]);
      try {
        // Chargement parallèle pour minimiser la latence perçue
        const [cardResult, formatsResult, segResult] = await Promise.all([
          rateCardsApi.getOne(rateCardId),
          formatsApi.list(),
          audienceApi.allSegments(rateCardId),
        ]);

        if (cancelled) return;

        setRateCard(cardResult.data);
        setFormats(formatsResult.data);
        setSegments(segResult.data);
      } catch (err: unknown) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Erreur de chargement');
      } finally {
        if (!cancelled) setLoadingCard(false);
      }
    }

    load(projectRateCardId);
    return () => { cancelled = true; };
  }, [projectRateCardId]);

  const createSegment = useCallback(async (name: string) => {
    const { data } = await audienceApi.create(name);
    setSegments((current) => (current.includes(data.name)
      ? current
      : [...current, data.name].sort((a, b) => a.localeCompare(b, 'fr'))));
    return data.name;
  }, []);

  // Classement des offres de la grille ; sans segment, elles sont proposées sans critère d'audience
  const fetchOptionsForSegment = useCallback(async (segment: string) => {
    if (!rateCard) return;
    if (rateCard.lines.length === 0) {
      setScoredOptions([]);
      return;
    }

    setLoadingOptions(true);
    setOptionsError(null);
    try {
      // Construction des options à scorer depuis les lignes de la grille active
      const optionsToScore = rateCard.lines.map((line) => ({
        formatId: line.formatId,
        daypart:  line.daypart as import('../types').Daypart,
        channel:  line.channel,
      }));

      const result = await scoringApi.batch(optionsToScore, segment, rateCard.id);

      // Enrichissement : on joint les données tarifaires et le label format
      const enriched: EnrichedScoredOption[] = result.data
        .map((scored) => {
          const rateLine = findRateLine(rateCard.lines, scored.option);
          const format   = formats.find((f) => f.id === scored.option.formatId);
          if (!rateLine || !format) return null;

          return {
            ...scored,
            formatLabel:    format.label,
            grossPriceUnit: rateLine.grossPrice,
            discountMaxPct: rateLine.discountMaxPct,
            lineId:         rateLine.id,
            isNegotiable:   rateLine.isNegotiable,
          } as EnrichedScoredOption;
        })
        .filter((o): o is EnrichedScoredOption => o !== null);

      setScoredOptions(enriched);
    } catch (err: unknown) {
      setScoredOptions([]);
      setOptionsError(err instanceof Error ? err.message : 'Erreur de scoring');
    } finally {
      setLoadingOptions(false);
    }
  }, [rateCard, formats]);

  const reloadRateCard = useCallback(async () => {
    if (!projectRateCardId) return;
    const [card, list] = await Promise.all([rateCardsApi.getOne(projectRateCardId), formatsApi.list()]);
    setFormats(list.data);
    setRateCard(card.data);
  }, [projectRateCardId]);

  return {
    reloadRateCard,
    rateCard,
    formats,
    availableSegments,
    scoredOptions,
    isLoadingRateCard,
    isLoadingOptions,
    error,
    optionsError,
    fetchOptionsForSegment,
    createSegment,
  };
}

// Recherche d'une ligne tarifaire par clé composite
function findRateLine(
  lines: RateCardLineDto[],
  option: { formatId: string; daypart: string; channel: string }
): RateCardLineDto | undefined {
  return lines.find(
    (l) =>
      l.formatId === option.formatId &&
      l.daypart  === option.daypart  &&
      l.channel  === option.channel
  );
}
