// Champs spécialisés : téléphone gabonais (+241) et montants en FCFA.

import React, { useEffect, useRef } from 'react';
import { showInputError } from '../../utils/inputRules';
import { MESSAGES, PHONE_DIGITS, PHONE_PREFIX, phoneDigits, phoneError } from '../../utils/validation';

/** Saisie des 8 chiffres ; la valeur échangée est le numéro complet `+241XXXXXXXX`. */
export function PhoneInput({ value, onChange, disabled, required }: {
  value: string;
  onChange: (next: string) => void;
  disabled?: boolean;
  required?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const digits = value.startsWith(PHONE_PREFIX) ? value.slice(PHONE_PREFIX.length) : phoneDigits(value);

  useEffect(() => { input.current?.setCustomValidity(phoneError(value) ?? ''); }, [value]);

  return (
    <span className="flex items-stretch">
      <span className="grid place-items-center rounded-l-lg border border-r-0 border-slate-200 bg-slate-50 px-3 text-sm font-semibold text-slate-600">
        {PHONE_PREFIX}
      </span>
      <input
        ref={input}
        type="tel"
        inputMode="numeric"
        autoComplete="tel-national"
        data-kind="phone"
        value={digits}
        disabled={disabled}
        required={required}
        placeholder="XXXXXXXX"
        aria-label={`Numéro de téléphone après ${PHONE_PREFIX}`}
        onChange={(event) => {
          const raw = event.target.value;
          // numéro complet collé ou rempli par le navigateur : l'indicatif et les espaces sont retirés
          let next = raw.length > PHONE_DIGITS ? phoneDigits(raw) : raw.replace(/\D/g, '');
          if (next.length > PHONE_DIGITS) {
            next = next.slice(0, PHONE_DIGITS);
            showInputError(event.target, MESSAGES.phone);
          }
          onChange(next ? `${PHONE_PREFIX}${next}` : '');
        }}
        onBlur={(event) => { if (phoneError(value)) showInputError(event.target, MESSAGES.phone); }}
        className="form-control !rounded-l-none"
      />
    </span>
  );
}

/** Ajoute « FCFA » dans le champ de saisie d'un montant (prévoir `!pr-14` sur le champ). */
export function Fcfa({ children, className = '' }: { children: React.ReactNode; className?: string }) {
  return (
    <span className={`relative block ${className}`}>
      {children}
      <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-3 flex items-center font-sans text-2xs font-semibold text-slate-400">
        FCFA
      </span>
    </span>
  );
}
