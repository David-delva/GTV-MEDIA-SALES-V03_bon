// Choix communs au parcours visiteur et au catalogue de l’espace client.

export const OBJECTIVES = [
  ['NOTORIETE', 'Faire connaître ma marque'],
  ['TRAFIC', 'Générer du trafic'],
  ['LANCEMENT', 'Lancer un produit ou service'],
  ['PROMOTION', 'Communiquer sur une promotion'],
  ['IMAGE', 'Développer mon image de marque'],
  ['SENSIBILISATION', 'Sensibiliser le public'],
  ['RECRUTEMENT', 'Recruter ou mobiliser'],
  ['EVENEMENT', 'Promouvoir un événement'],
] as const;

export const CATEGORY_LABELS: Record<string, string> = {
  SPOT: 'Spots publicitaires',
  PARRAINAGE: 'Parrainage',
  HABILLAGE: 'Habillage antenne',
  AUTRE: 'Autres formats',
};
export const CATEGORY_ORDER = ['SPOT', 'PARRAINAGE', 'HABILLAGE', 'AUTRE'];
