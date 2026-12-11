import React, { useState } from 'react';
import { Alert, Field } from '../sales/SalesUi';
import { portalApi } from '../../services/salesApi';
import { errorMessage } from '../../utils/salesFormat';

const MIN_LENGTH = 10;

/** Espace client : définir ou changer son mot de passe de connexion. */
export function PortalPasswordForm({ hasPassword, onChanged }: { hasPassword: boolean; onChanged: () => void }) {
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
      setNotice('Mot de passe enregistré. Utilisez-le à votre prochaine connexion.');
      onChanged();
    } catch (err) {
      setError(errorMessage(err, 'Le mot de passe n’a pas pu être modifié.'));
    } finally {
      setSaving(false);
    }
  };

  const input = (value: string, set: (v: string) => void, autoComplete: string, minLength?: number) => (
    <input type="password" required autoComplete={autoComplete} minLength={minLength} maxLength={128}
      value={value} onChange={(e) => set(e.target.value)} className="form-control" />
  );

  return (
    <form onSubmit={(e) => void submit(e)} className="surface-card max-w-md space-y-4 p-5">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{hasPassword ? 'Changer mon mot de passe' : 'Créer mon mot de passe'}</h2>
      {error && <Alert>{error}</Alert>}
      {notice && <Alert kind="success">{notice}</Alert>}
      {hasPassword && <Field label="Mot de passe actuel">{input(current, setCurrent, 'current-password')}</Field>}
      <Field label="Nouveau mot de passe" hint={`${MIN_LENGTH} caractères minimum, ni trop courant ni uniquement numérique.`}>
        {input(next, setNext, 'new-password', MIN_LENGTH)}
      </Field>
      <Field label="Confirmer le nouveau mot de passe">{input(confirm, setConfirm, 'new-password', MIN_LENGTH)}</Field>
      <div className="flex justify-end"><button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Enregistrement…' : 'Enregistrer'}</button></div>
    </form>
  );
}
