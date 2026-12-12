import React, { useState } from 'react';
import { Alert, Field } from '../sales/SalesUi';
import { portalApi } from '../../services/salesApi';
import { errorMessage } from '../../utils/salesFormat';
import { PasswordStrength } from './PasswordStrength';

const MIN_LENGTH = 10;

/** Mon compte : changer son mot de passe (les autres sessions sont alors fermées). */
export function PortalPasswordForm({ onChanged }: { onChanged?: () => void }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (next !== confirm) {
      setError('La confirmation ne correspond pas au nouveau mot de passe.');
      return;
    }
    setSaving(true);
    try {
      await portalApi.changePassword(current, next);
      setCurrent('');
      setNext('');
      setConfirm('');
      setNotice('Mot de passe modifié. Vos autres sessions ont été déconnectées.');
      onChanged?.();
    } catch (err) {
      setError(errorMessage(err, 'Le mot de passe n’a pas pu être modifié.'));
    } finally {
      setSaving(false);
    }
  };

  const input = (value: string, set: (v: string) => void, autoComplete: string, minLength?: number) => (
    <input autoCapitalize="none" autoCorrect="off" spellCheck={false} type="password" required autoComplete={autoComplete} minLength={minLength} maxLength={128}
      value={value} onChange={(e) => set(e.target.value)} className="form-control" />
  );

  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-4">
      {error && <Alert>{error}</Alert>}
      {notice && <Alert kind="success">{notice}</Alert>}
      <Field label="Mot de passe actuel">{input(current, setCurrent, 'current-password')}</Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <Field label="Nouveau mot de passe">{input(next, setNext, 'new-password', MIN_LENGTH)}</Field>
          <PasswordStrength password={next} />
        </div>
        <Field label="Confirmer">{input(confirm, setConfirm, 'new-password', MIN_LENGTH)}</Field>
      </div>
      <div className="flex justify-end"><button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Enregistrement…' : 'Changer le mot de passe'}</button></div>
    </form>
  );
}
