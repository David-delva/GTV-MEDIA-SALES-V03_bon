// Règles de saisie (mêmes règles que `backend/core/validators.py`).

export const FULL_NAME_MIN = 8;
export const PHONE_PREFIX = '+241';
export const PHONE_DIGITS = 8;

export const MESSAGES = {
  noDigits: 'Les chiffres ne sont pas autorisés dans ce champ.',
  digitsOnly: 'Seuls les chiffres sont autorisés dans ce champ.',
  fullName: `Le nom complet doit comporter au moins ${FULL_NAME_MIN} caractères.`,
  phone: `Saisissez exactement ${PHONE_DIGITS} chiffres après ${PHONE_PREFIX}.`,
};

/** Chiffres saisis après l'indicatif, quel que soit le format d'origine (« +241 77 12 34 56 », « 077123456 »). */
export function phoneDigits(value: string): string {
  let digits = value.replace(/\D/g, '');
  if (value.trim().startsWith('+241') || (digits.startsWith('241') && digits.length > PHONE_DIGITS + 1)) {
    digits = digits.slice(3);
  }
  if (digits.length === PHONE_DIGITS + 1 && digits.startsWith('0')) digits = digits.slice(1);
  return digits;
}

export function normalizePhone(value: string): string {
  const digits = phoneDigits(value);
  return digits ? `${PHONE_PREFIX}${digits}` : '';
}

/** Message d'erreur, ou `null` si la valeur convient (un champ vide relève de `required`). */
export function fullNameError(value: string): string | null {
  if (!value.trim()) return null;
  if (/\d/.test(value)) return MESSAGES.noDigits;
  return value.trim().length < FULL_NAME_MIN ? MESSAGES.fullName : null;
}

export function phoneError(value: string): string | null {
  if (!value) return null;
  return phoneDigits(value).length === PHONE_DIGITS ? null : MESSAGES.phone;
}
