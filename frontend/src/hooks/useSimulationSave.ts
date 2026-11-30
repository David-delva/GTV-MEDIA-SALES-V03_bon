// =============================================================================
// GTV Media Sales — Hook : useSimulationSave
// Enregistre l'état du simulateur sur le serveur :
//   1. budget cible modifié dans le simulateur → PATCH /projects/:id
//   2. plan média → POST /projects/:id/simulations (prix relus dans la grille)
// Utilisé par l'espace de travail (bouton « Enregistrer ») et avant la soumission.
// =============================================================================

import { useCallback, useState } from 'react';
import { projectsApi, type ProjectDto } from '../services/api';
import { useSimulatorStore } from '../store/simulatorStore';

/** Enregistre le plan ; renvoie le projet à jour (budget éventuellement modifié). */
export async function persistSimulator(project: ProjectDto, label?: string): Promise<ProjectDto> {
  const { lines, budgetTarget, markSaved } = useSimulatorStore.getState();

  let current = project;
  const storedBudget = project.budgetTarget ?? 0;
  if (budgetTarget !== storedBudget) {
    const { data } = await projectsApi.update(project.id, {
      budgetTarget: budgetTarget > 0 ? budgetTarget : null,
    });
    current = data;
  }

  const { data: simulation } = await projectsApi.saveSimulation(
    project.id,
    lines.map((l) => ({
      formatId: l.formatId,
      daypart: l.daypart,
      channel: l.channel,
      quantity: l.quantity,
      discountPct: l.discountPct,
      isLocked: l.isLocked,
      scoring: l.scoring,
    })),
    label
  );
  markSaved(simulation.createdAt);
  return current;
}

export function useSimulationSave() {
  const [isSaving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = useCallback(async (project: ProjectDto, label?: string): Promise<ProjectDto | null> => {
    setSaving(true);
    setError(null);
    try {
      return await persistSimulator(project, label);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "L'enregistrement du plan a échoué.");
      return null;
    } finally {
      setSaving(false);
    }
  }, []);

  return { save, isSaving, error, clearError: () => setError(null) };
}
