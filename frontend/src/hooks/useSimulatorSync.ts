// =============================================================================
// GTV Media Sales — Hook : useSimulatorSync
// Rattache le store du simulateur au projet affiché :
//   - même projet déjà en mémoire → on garde l'état (y compris les modifications
//     non enregistrées : passage espace de travail ⇄ récapitulatif) ;
//   - projet en BROUILLON → dernière simulation enregistrée sur le serveur ;
//   - projet soumis → plan figé dans `scoringSnapshot`.
// Un rafraîchissement de page ne fait donc plus perdre le plan média.
// =============================================================================

import { useEffect, useState } from 'react';
import { useSimulatorStore } from '../store/simulatorStore';
import { projectsApi, type ProjectDto, type SimulationLineDto } from '../services/api';
import type { SimulatorLine } from '../types/simulator';

type RestoredLine = Omit<SimulatorLine, 'id'>;

/** Lignes du plan figé à la soumission (format produit par useQuoteSubmit). */
export function snapshotLines(snapshot: unknown): RestoredLine[] {
  const lines = (snapshot as { lines?: unknown } | null)?.lines;
  if (!Array.isArray(lines)) return [];
  return lines
    .filter((l): l is Partial<RestoredLine> => typeof l === 'object' && l !== null && 'formatId' in l)
    .map((l) => ({
      formatId: String(l.formatId),
      formatLabel: l.formatLabel ?? String(l.formatId),
      daypart: l.daypart ?? 'DAY',
      channel: l.channel ?? '',
      grossPriceUnit: Number(l.grossPriceUnit ?? 0),
      quantity: Number(l.quantity ?? 0),
      discountPct: Number(l.discountPct ?? 0),
      // anciens snapshots : le plafond n'était pas figé → la remise appliquée sert de plafond
      discountMaxPct: Number(l.discountMaxPct ?? l.discountPct ?? 0),
      isLocked: Boolean(l.isLocked),
      scoring: l.scoring ?? null,
    }));
}

export function simulationLines(lines: SimulationLineDto[]): RestoredLine[] {
  return lines.map(({ grossTotal: _g, netTotal: _n, ...line }) => line);
}

export function useSimulatorSync(project: ProjectDto | null) {
  const [isRestoring, setRestoring] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  useEffect(() => {
    if (!project) return;
    const { projectId, load } = useSimulatorStore.getState();
    if (projectId === project.id) return;

    const budget = project.budgetTarget ?? 0;
    const frozen = snapshotLines(project.scoringSnapshot);
    if (project.status !== 'DRAFT') {
      load(project.id, budget, frozen);
      return;
    }

    let cancelled = false;
    setRestoring(true);
    setRestoreError(null);
    projectsApi.listSimulations(project.id)
      .then(({ data }) => {
        if (cancelled) return;
        const latest = data[0];
        if (latest) load(project.id, budget, simulationLines(latest.lines), latest.createdAt);
        else load(project.id, budget, frozen);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setRestoreError(err instanceof Error ? err.message : 'Impossible de restaurer le plan enregistré.');
        load(project.id, budget, frozen);
      })
      .finally(() => { if (!cancelled) setRestoring(false); });

    return () => { cancelled = true; };
  }, [project?.id, project?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  return { isRestoring, restoreError };
}
