// Champs d'une fiche client : listes de choix et colonnes du tableau (affichage, export, modèle).

import type { ClientBillingFields } from '../services/salesApi';

export const CIVILITIES = ['M.', 'Mme', 'Mlle'];
export const CLIENT_TYPES = ['Particulier', 'Entreprise', 'Administration', 'Association', 'Agence', 'Institution'];
export const LEGAL_FORMS = ['Entreprise individuelle', 'SARL', 'SARLU', 'SA', 'SAS', 'SASU', 'SNC', 'GIE', 'Établissement public', 'Association', 'ONG'];

/** Mêmes en-têtes que ceux reconnus par l'import Excel du serveur. */
export const CLIENT_COLUMNS: Array<[keyof ClientBillingFields, string]> = [
  ['fullName', 'Nom complet'],
  ['sector', 'Secteur d’activité'],
  ['legalName', 'Raison sociale'],
  ['phone', 'Téléphone'],
  ['email', 'E-mail'],
  ['address', 'Adresse'],
  ['civility', 'Civilité'],
  ['clientType', 'Type de client'],
  ['postalCode', 'Code postal'],
  ['city', 'Ville'],
  ['country', 'Pays'],
  ['rccm', 'RCCM'],
  ['taxId', 'NIF'],
  ['vatNumber', 'Numéro TVA'],
  ['legalForm', 'Forme juridique'],
];
