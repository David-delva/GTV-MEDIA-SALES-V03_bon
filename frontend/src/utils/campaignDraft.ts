// =============================================================================
// Brouillon du parcours annonceur (/campagne) : sélection, écrans choisis et brief.
// Conservé dans l'onglet (sessionStorage) pour survivre à un rechargement et à
// l'aller-retour par la connexion ; l'espace client le reprend dans son panier.
// Clés des offres : `formatId|daypart|channel`, identiques au panier du portail.
// =============================================================================

const KEY = 'gtv_campaign_draft';
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

export interface CampaignDraftBrief {
  objective: string;
  targetSegment: string;
  budgetHT: string;
  periodStart: string;
  periodEnd: string;
  sectorCode: string;
}

export interface CampaignDraft {
  quantities: Record<string, number>;
  breaks: Record<string, string>;
  brief: CampaignDraftBrief;
  message: string;
  savedAt: number;
}

export function loadDraft(): CampaignDraft | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const draft = JSON.parse(raw) as CampaignDraft;
    if (!draft || typeof draft.savedAt !== 'number' || Date.now() - draft.savedAt > MAX_AGE_MS) {
      sessionStorage.removeItem(KEY);
      return null;
    }
    return draft;
  } catch {
    return null;
  }
}

export function saveDraft(draft: Omit<CampaignDraft, 'savedAt'>): void {
  try {
    const empty = Object.keys(draft.quantities).length === 0 && !draft.brief.objective && !draft.message.trim();
    if (empty) sessionStorage.removeItem(KEY);
    else sessionStorage.setItem(KEY, JSON.stringify({ ...draft, savedAt: Date.now() }));
  } catch {
    // stockage indisponible (navigation privée stricte) : le parcours fonctionne sans brouillon
  }
}

export function clearDraft(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // ignoré
  }
}

export function hasDraftSelection(draft: CampaignDraft | null): boolean {
  return !!draft && Object.keys(draft.quantities).length > 0;
}
