// =============================================================================
// GTV Media Sales — Store Zustand du Simulateur Budgétaire
//
// POURQUOI Zustand plutôt que Redux :
// - Moins de boilerplate pour un état complexe mais localisé
// - Pas de Provider à wrapper, accès direct depuis n'importe quel composant
// - Les actions sont co-localisées avec l'état → lisibilité pour la soutenance
//
// POURQUOI pas useState local :
// Le simulateur est partagé entre plusieurs composants (tableau, graphique,
// résumé budgétaire) et entre deux pages (espace de travail → récapitulatif).
//
// Persistance : le store est rattaché à UN projet (`projectId`). Le plan est
// enregistré côté serveur (POST /projects/:id/simulations) ; `isDirty` signale
// des modifications non enregistrées.
// =============================================================================

import { create } from 'zustand';
import { devtools } from 'zustand/middleware';
import { nanoid } from 'nanoid';
import {
  computeSimulator,
  rebalanceLines,
  validateDiscount,
} from '../engine/simulatorEngine';
import type {
  SimulatorState,
  SimulatorLine,
  SimulatorWarning,
} from '../types/simulator';

// État étendu avec les actions
interface SimulatorStore extends SimulatorState {
  /** Des modifications n'ont pas encore été enregistrées sur le serveur. */
  isDirty: boolean;
  /** Date ISO du dernier enregistrement (ou de la simulation restaurée). */
  lastSavedAt: string | null;

  // Actions
  /** Charge l'état d'un projet (restauration) : remplace tout, état « propre ». */
  load: (projectId: string, budgetTarget: number, lines: Omit<SimulatorLine, 'id'>[], savedAt?: string | null) => void;
  markSaved: (savedAt: string) => void;
  setBudgetTarget: (budget: number) => void;
  addLine: (line: Omit<SimulatorLine, 'id'>) => void;
  removeLine: (lineId: string) => void;
  updateQuantity: (lineId: string, quantity: number) => void;
  updateDiscount: (lineId: string, discountPct: number) => SimulatorWarning | null;
  toggleLock: (lineId: string) => void;
  rebalance: (lineId: string, targetNetBudget: number) => { success: boolean; warning?: SimulatorWarning };
  reset: () => void;
}

const INITIAL_STATE: SimulatorState & { isDirty: boolean; lastSavedAt: string | null } = {
  projectId: null,
  budgetTarget: 0,
  lines: [],
  computed: computeSimulator([], 0),
  isDirty: false,
  lastSavedAt: null,
};

/** Clé métier d'une ligne : une option (format × tranche × canal) ne figure qu'une fois. */
export const lineKey = (l: Pick<SimulatorLine, 'formatId' | 'daypart' | 'channel'>) =>
  `${l.formatId}|${l.daypart}|${l.channel}`;

/** Passages entiers, jamais négatifs (le serveur refuse les quantités décimales). */
const sanitizeQuantity = (q: number) => (Number.isFinite(q) ? Math.max(0, Math.floor(q)) : 0);

/** Remise entre 0 et le plafond de la ligne, 2 décimales. */
const sanitizeDiscount = (d: number, max: number) => {
  const safeMax = Number.isFinite(max) ? max : 0;
  const value = Number.isFinite(d) ? d : 0;
  return Math.round(Math.min(Math.max(0, value), safeMax) * 100) / 100;
};

const normalizeLine = (line: Omit<SimulatorLine, 'id'>): Omit<SimulatorLine, 'id'> => {
  const discountMaxPct = Number.isFinite(line.discountMaxPct) ? line.discountMaxPct : line.discountPct ?? 0;
  return {
    ...line,
    discountMaxPct,
    quantity: sanitizeQuantity(line.quantity),
    discountPct: sanitizeDiscount(line.discountPct, discountMaxPct),
    isLocked: Boolean(line.isLocked),
    scoring: line.scoring ?? null,
  };
};

export const useSimulatorStore = create<SimulatorStore>()(
  devtools(
    (set, get) => {
      /** Applique de nouvelles lignes, recalcule et marque l'état comme modifié. */
      const commit = (lines: SimulatorLine[]) =>
        set((state) => ({ lines, computed: computeSimulator(lines, state.budgetTarget), isDirty: true }));

      return {
        ...INITIAL_STATE,

        load: (projectId, budgetTarget, lines, savedAt = null) => {
          const unique = new Map<string, SimulatorLine>();
          for (const raw of lines) {
            const line = normalizeLine(raw);
            if (!unique.has(lineKey(line))) unique.set(lineKey(line), { ...line, id: nanoid() });
          }
          const loaded = [...unique.values()];
          set({
            projectId,
            budgetTarget,
            lines: loaded,
            computed: computeSimulator(loaded, budgetTarget),
            isDirty: false,
            lastSavedAt: savedAt,
          });
        },

        markSaved: (savedAt) => set({ isDirty: false, lastSavedAt: savedAt }),

        setBudgetTarget: (budget) =>
          set((state) => {
            const safe = Number.isFinite(budget) && budget > 0 ? budget : 0;
            if (safe === state.budgetTarget) return {};
            return { budgetTarget: safe, computed: computeSimulator(state.lines, safe), isDirty: true };
          }),

        addLine: (lineData) => {
          const line = normalizeLine(lineData);
          if (get().lines.some((l) => lineKey(l) === lineKey(line))) return; // déjà dans le plan
          commit([...get().lines, { ...line, id: nanoid() }]);
        },

        removeLine: (lineId) => commit(get().lines.filter((l) => l.id !== lineId)),

        updateQuantity: (lineId, quantity) =>
          commit(get().lines.map((l) => (l.id === lineId ? { ...l, quantity: sanitizeQuantity(quantity) } : l))),

        updateDiscount: (lineId, discountPct) => {
          const line = get().lines.find((l) => l.id === lineId);
          if (!line) return null;
          // Le plafond est appliqué ; l'avertissement est renvoyé au composant appelant.
          const warning = validateDiscount(line, discountPct);
          commit(get().lines.map((l) =>
            l.id === lineId ? { ...l, discountPct: sanitizeDiscount(discountPct, l.discountMaxPct) } : l
          ));
          return warning;
        },

        toggleLock: (lineId) =>
          commit(get().lines.map((l) => (l.id === lineId ? { ...l, isLocked: !l.isLocked } : l))),

        /**
         * Rééquilibrage : modifie le budget d'une ligne et redistribue le delta
         * sur les lignes libres. Retourne { success: false } si impossible.
         */
        rebalance: (lineId, targetNetBudget) => {
          const state = get();
          const result = rebalanceLines(state.lines, lineId, targetNetBudget, state.budgetTarget);

          if (result === null) {
            return {
              success: false,
              warning: {
                type: 'ALL_LOCKED',
                message: 'Rééquilibrage impossible : aucune ligne libre disponible ou budget insuffisant.',
              },
            };
          }

          commit(result);
          return { success: true };
        },

        reset: () => set(INITIAL_STATE),
      };
    },
    { name: 'SimulatorStore' } // nom visible dans Redux DevTools
  )
);
