import React from 'react';
import type { ClientBillingFields } from '../../services/salesApi';
import { CLIENT_TYPES, CIVILITIES, LEGAL_FORMS } from '../../utils/clientFields';
import { Field } from './SalesUi';
import { PhoneInput } from '../ui/FormInputs';
import { FULL_NAME_MIN, normalizePhone, PHONE_DIGITS, phoneDigits } from '../../utils/validation';

/** Attribut lu par les règles de saisie (utils/inputRules.ts). */
const kind = (value: string) => ({ 'data-kind': value }) as React.InputHTMLAttributes<HTMLInputElement>;

export type BillingForm = Record<keyof ClientBillingFields, string>;

export const EMPTY_BILLING: BillingForm = {
  fullName: '', sector: '', legalName: '', phone: '', email: '', address: '', civility: '', clientType: '',
  postalCode: '', city: '', country: 'Gabon', rccm: '', taxId: '', vatNumber: '', legalForm: '',
};

export function toBillingForm(source: Partial<ClientBillingFields>): BillingForm {
  return Object.fromEntries(
    Object.keys(EMPTY_BILLING).map((key) => [key, (source[key as keyof ClientBillingFields] ?? '') || (key === 'country' ? 'Gabon' : '')])
      .map(([key, text]) => [key, key === 'phone' && phoneDigits(text).length === PHONE_DIGITS ? normalizePhone(text) : text])
  ) as BillingForm;
}

/** Tous les champs d'une fiche client (tableau des clients, fiche entreprise, espace client). */
export function BillingFieldsForm({ value, onChange, disabled = false }: {
  value: BillingForm;
  onChange: (next: BillingForm) => void;
  disabled?: boolean;
}) {
  const set = (key: keyof BillingForm, next: string) => onChange({ ...value, [key]: next });
  const input = (key: keyof BillingForm, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <input value={value[key]} disabled={disabled} onChange={(e) => set(key, e.target.value)} className="form-control" {...props} />
  );
  const select = (key: keyof BillingForm, options: string[]) => (
    <select value={value[key]} disabled={disabled} onChange={(e) => set(key, e.target.value)} className="form-control">
      <option value="">— Choisir —</option>
      {/* une valeur importée hors liste reste visible */}
      {value[key] && !options.includes(value[key]) && <option value={value[key]}>{value[key]}</option>}
      {options.map((option) => <option key={option} value={option}>{option}</option>)}
    </select>
  );
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Civilité">{select('civility', CIVILITIES)}</Field>
      <Field label="Nom complet">{input('fullName', { maxLength: 150, minLength: FULL_NAME_MIN, ...kind('fullname') })}</Field>
      <Field label="Type de client">{select('clientType', CLIENT_TYPES)}</Field>
      <Field label="Raison sociale">{input('legalName', { maxLength: 200, placeholder: 'Ex. Société Exemple SA' })}</Field>
      <Field label="Forme juridique">{select('legalForm', LEGAL_FORMS)}</Field>
      <Field label="Secteur d’activité">{input('sector', { maxLength: 50, ...kind('letters') })}</Field>
      <Field label="Téléphone"><PhoneInput value={value.phone} disabled={disabled} onChange={(next) => set('phone', next)} /></Field>
      <Field label="E-mail" hint="Reçoit devis, factures, reçus et le lien de l’espace client">
        {input('email', { type: 'email', maxLength: 150 })}
      </Field>
      <Field label="Adresse (obligatoire pour facturer)">{input('address', { maxLength: 255 })}</Field>
      <Field label="Code postal">{input('postalCode', { maxLength: 20 })}</Field>
      <Field label="Ville (obligatoire pour facturer)">{input('city', { maxLength: 100, ...kind('letters') })}</Field>
      <Field label="Pays">{input('country', { maxLength: 100, ...kind('letters') })}</Field>
      <Field label="RCCM">{input('rccm', { maxLength: 50 })}</Field>
      <Field label="NIF">{input('taxId', { maxLength: 50 })}</Field>
      <Field label="Numéro TVA">{input('vatNumber', { maxLength: 50 })}</Field>
    </div>
  );
}
