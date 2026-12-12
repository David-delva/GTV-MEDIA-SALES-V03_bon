// =============================================================================
// GTV Media Sales — Composant : PasswordDialog
// Changement de son propre mot de passe (POST /auth/password). La session
// courante reste ouverte ; les autres sessions du compte sont fermées.
// =============================================================================

import { useState, type FormEvent } from 'react';
import { authApi } from '../../services/api';
import { Modal } from '../ui/Modal';

export function PasswordDialog({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (next.length < 10) return setError('Le nouveau mot de passe doit contenir au moins 10 caractères.');
    if (next !== confirm) return setError('Les deux nouveaux mots de passe ne correspondent pas.');
    setSaving(true);
    try {
      await authApi.changePassword(current, next);
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Le changement de mot de passe a échoué.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Changer mon mot de passe" eyebrow="Mon compte" onClose={onClose} closeDisabled={saving}>
      {done ? (
        <div className="space-y-4">
          <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-sm text-emerald-800">
            Mot de passe modifié. Vos autres sessions ouvertes ont été fermées.
          </p>
          <div className="flex justify-end">
            <button type="button" onClick={onClose} className="h-10 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white hover:bg-brand-800">
              Fermer
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={(event) => void submit(event)} className="space-y-4">
          <label className="block text-sm font-semibold text-slate-700">
            Mot de passe actuel
            <input autoCapitalize="none" autoCorrect="off" spellCheck={false} required type="password" autoComplete="current-password" maxLength={128} value={current} onChange={(e) => setCurrent(e.target.value)} className="form-control mt-1.5" />
          </label>
          <label className="block text-sm font-semibold text-slate-700">
            Nouveau mot de passe
            <input autoCapitalize="none" autoCorrect="off" spellCheck={false} required type="password" autoComplete="new-password" minLength={10} maxLength={128} value={next} onChange={(e) => setNext(e.target.value)} className="form-control mt-1.5" />
            <span className="mt-1 block text-xs font-normal text-slate-400">10 caractères minimum, ni trop courant ni uniquement numérique.</span>
          </label>
          <label className="block text-sm font-semibold text-slate-700">
            Confirmer le nouveau mot de passe
            <input autoCapitalize="none" autoCorrect="off" spellCheck={false} required type="password" autoComplete="new-password" minLength={10} maxLength={128} value={confirm} onChange={(e) => setConfirm(e.target.value)} className="form-control mt-1.5" />
          </label>
          {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">{error}</p>}
          <footer className="flex justify-end gap-3 border-t border-slate-100 pt-4">
            <button type="button" onClick={onClose} disabled={saving} className="h-10 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50">
              Annuler
            </button>
            <button type="submit" disabled={saving} className="h-10 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
              {saving ? 'Enregistrement…' : 'Changer le mot de passe'}
            </button>
          </footer>
        </form>
      )}
    </Modal>
  );
}
