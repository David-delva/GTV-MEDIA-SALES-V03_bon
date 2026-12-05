// =============================================================================
// GTV Media Sales — Hook : useQuoteSubmit
// « Créer le devis » en une seule action :
//   1. Enregistre d'abord le plan s'il a des modifications non enregistrées
//   2. Construit le scoring_snapshot depuis l'état du simulateur
//   3. Soumet le projet (POST /api/projects/:id/submit) : le plan est figé
//   4. Génère le devis officiel (POST /api/projects/:id/quotes)
// Si l'étape 4 échoue, un nouvel essai ne rejoue pas la soumission.
//
// POURQUOI un hook dédié : la page de soumission reste déclarative,
// toute la logique async est isolée et testable indépendamment.
// =============================================================================

import { useState, useCallback, useRef } from 'react';
import { projectsApi, type ProjectDto } from '../services/api';
import { quotesApi } from '../services/salesApi';
import { useSimulatorStore } from '../store/simulatorStore';
import { persistSimulator } from './useSimulationSave';

type SubmitStatus = 'idle' | 'loading' | 'success' | 'error';

interface UseQuoteSubmitReturn {
  status: SubmitStatus;
  error: string | null;
  quoteId: string | null;
  submit: (project: ProjectDto) => Promise<void>;
}

export function useQuoteSubmit(): UseQuoteSubmitReturn {
  const [status, setStatus] = useState<SubmitStatus>('idle');
  const [error, setError]   = useState<string | null>(null);

  const [quoteId, setQuoteId] = useState<string | null>(null);
  const submitted = useRef(false);

  const submit = useCallback(async (project: ProjectDto) => {
    setStatus('loading');
    setError(null);

    try {
      if (!submitted.current) {
        // Budget et plan enregistrés côté serveur avant d'être figés
        if (useSimulatorStore.getState().isDirty) await persistSimulator(project);

        // POURQUOI on sérialise les lignes ET le computed :
        // Le computed est recalculable, mais le figer évite toute ambiguïté
        // si les formules de calcul évoluent après la soumission.
        const { lines, computed, budgetTarget } = useSimulatorStore.getState();
        const scoringSnapshot = {
          capturedAt:   new Date().toISOString(),
          budgetTarget,
          lines: lines.map((l) => ({
            formatId:       l.formatId,
            formatLabel:    l.formatLabel,
            daypart:        l.daypart,
            channel:        l.channel,
            grossPriceUnit: l.grossPriceUnit,
            quantity:       l.quantity,
            discountPct:    l.discountPct,
            discountMaxPct: l.discountMaxPct,
            isLocked:       l.isLocked,
            scoring:        l.scoring,
          })),
          totals: {
            totalGross:  computed.totalGross,
            totalNet:    computed.totalNet,
            budgetUsagePct: computed.budgetUsagePct,
          },
        };

        await projectsApi.submit(project.id, scoringSnapshot);
        submitted.current = true;
      }

      const { data } = await quotesApi.generate(project.id);
      setQuoteId(data.id);
      setStatus('success');
      // Le projet est figé : la prochaine ouverture rechargera le plan depuis le snapshot.
      useSimulatorStore.getState().reset();
    } catch (err: unknown) {
      setStatus('error');
      const message = err instanceof Error ? err.message : 'Erreur lors de la création du devis';
      setError(submitted.current ? `Le plan est figé, mais le devis n’a pas été généré : ${message}` : message);
    }
  }, []);

  return { status, error, quoteId, submit };
}
