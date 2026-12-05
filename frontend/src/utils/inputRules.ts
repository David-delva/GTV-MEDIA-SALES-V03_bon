// =============================================================================
// Règles appliquées à TOUS les champs de saisie de l'application :
//   - la première lettre d'un texte est mise en majuscule (sauf e-mail, mot de passe,
//     nombres, et champs marqués `data-raw`) ;
//   - `data-kind="letters"` ou "fullname" : les chiffres sont refusés avec un message ;
//   - champs numériques (`type="number"`, `data-kind="number"` ou "phone") : les lettres
//     sont refusées avec un message ;
//   - les autres champs (organisation, adresse, références…) acceptent lettres et chiffres.
//
// Les écouteurs sont posés sur `document` en phase de capture : ils passent avant React,
// qui lit donc la valeur déjà corrigée.
// =============================================================================

import { fullNameError, MESSAGES } from './validation';

type TextField = HTMLInputElement | HTMLTextAreaElement;

let bubble: HTMLDivElement | null = null;
let timer: number | undefined;

/** Affiche un message d'erreur juste sous le champ, quelques secondes. */
export function showInputError(field: HTMLElement, message: string): void {
  hideInputError();
  const rect = field.getBoundingClientRect();
  bubble = document.createElement('div');
  bubble.setAttribute('role', 'alert');
  bubble.className = 'input-error';
  bubble.textContent = message;
  bubble.style.top = `${rect.bottom + 4}px`;
  bubble.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - 288))}px`;
  document.body.appendChild(bubble);
  timer = window.setTimeout(hideInputError, 3500);
}

function hideInputError(): void {
  window.clearTimeout(timer);
  bubble?.remove();
  bubble = null;
}

function textField(target: EventTarget | null): TextField | null {
  return target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement ? target : null;
}

const kindOf = (field: TextField) => field.dataset.kind ?? (field.type === 'number' ? 'number' : '');

/** Message si le texte inséré n'est pas permis dans ce champ. */
function rejection(field: TextField, text: string): string | null {
  switch (kindOf(field)) {
    case 'letters':
    case 'fullname':
      return /\d/.test(text) ? MESSAGES.noDigits : null;
    case 'number':
      return /[^0-9.,\s-]/.test(text) ? MESSAGES.digitsOnly : null;
    case 'phone':
      return /[^0-9+\s.-]/.test(text) ? MESSAGES.digitsOnly : null;
    default:
      return null;
  }
}

function capitalizable(field: TextField): boolean {
  if (field.dataset.raw !== undefined) return false;
  if (field instanceof HTMLTextAreaElement) return true;
  if (!['text', 'search'].includes(field.type)) return false;
  return !['number', 'phone'].includes(kindOf(field)) && field.autocomplete !== 'username';
}

/** Écrit la valeur par le « setter » natif pour que React détecte le changement. */
function overwrite(field: TextField, value: string): void {
  const { selectionStart, selectionEnd } = field;
  const prototype = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const removed = field.value.length - value.length;
  Object.getOwnPropertyDescriptor(prototype, 'value')!.set!.call(field, value);
  if (selectionStart !== null && selectionEnd !== null) {
    field.setSelectionRange(Math.max(0, selectionStart - removed), Math.max(0, selectionEnd - removed));
  }
}

function checkFullName(field: TextField): void {
  if (field.dataset.kind === 'fullname') field.setCustomValidity(fullNameError(field.value) ?? '');
}

export function installInputRules(): void {
  document.addEventListener('beforeinput', (event) => {
    const field = textField(event.target);
    if (!field) return;
    const text = event.data ?? event.dataTransfer?.getData('text/plain') ?? '';
    const message = text ? rejection(field, text) : null;
    if (message) {
      event.preventDefault();
      showInputError(field, message);
    }
  }, true);

  // `type="number"` : le navigateur ignore les lettres sans rien dire, on l'explique.
  document.addEventListener('keydown', (event) => {
    const field = textField(event.target);
    if (!field || field.type !== 'number' || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key.length === 1 && !/[0-9.,-]/.test(event.key)) {
      event.preventDefault();
      showInputError(field, MESSAGES.digitsOnly);
    }
  }, true);

  document.addEventListener('paste', (event) => {
    const field = textField(event.target);
    if (!field || field.type !== 'number') return;
    const message = rejection(field, event.clipboardData?.getData('text/plain') ?? '');
    if (message) {
      event.preventDefault();
      showInputError(field, message);
    }
  }, true);

  document.addEventListener('input', (event) => {
    const field = textField(event.target);
    if (!field || ['checkbox', 'radio', 'file'].includes(field.type)) return;
    let value = field.value;
    const kind = kindOf(field);
    if ((kind === 'letters' || kind === 'fullname') && /\d/.test(value)) { // saisie automatique du navigateur
      value = value.replace(/\d/g, '');
      showInputError(field, MESSAGES.noDigits);
    }
    if (capitalizable(field)) {
      value = value.replace(/^(\s*)(\p{Ll})/u, (_, space: string, letter: string) => space + letter.toLocaleUpperCase('fr'));
    }
    if (value !== field.value) overwrite(field, value);
    checkFullName(field);
  }, true);

  document.addEventListener('focusin', (event) => {
    const field = textField(event.target);
    if (field) checkFullName(field);
  });
  document.addEventListener('focusout', (event) => {
    const field = textField(event.target);
    if (!field || field.dataset.kind !== 'fullname') return;
    const message = fullNameError(field.value);
    if (message) showInputError(field, message);
  });
  document.addEventListener('scroll', hideInputError, true);
}
