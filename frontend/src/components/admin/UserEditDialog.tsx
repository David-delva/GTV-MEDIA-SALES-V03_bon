// =============================================================================
// GTV Media Sales — Administration : modification d'un compte
// PATCH /admin/users/:id (nom, rôle, réinitialisation du mot de passe).
// =============================================================================

import { useState, type FormEvent } from 'react';
import { adminUsersApi, type AdminUserDto } from '../../services/api';
import { Modal } from '../ui/Modal';

export function UserEditDialog({
  user,
  isSelf,
  onClose,
  onSaved,
}: {
  user: AdminUserDto;
  isSelf: boolean;
  onClose: () => void;
  onSaved: (user: AdminUserDto, message: string) => void;
}) {
  const [name, setName] = useState(user.name);
  const [role, setRole] = useState<AdminUserDto['role']>(user.role);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (password && password.length < 10) return setError('Le mot de passe doit contenir au moins 10 caractères.');
    if (password !== confirm) return setError('Les deux mots de passe ne correspondent pas.');
    const payload: { name?: string; role?: AdminUserDto['role']; password?: string } = {};
    if (name.trim() !== user.name) payload.name = name.trim();
    if (role !== user.role) payload.role = role;
    if (password) payload.password = password;
    if (Object.keys(payload).length === 0) return onClose();
    setSaving(true);
    try {
      const { data } = await adminUsersApi.update(user.id, payload);
      onSaved(data, payload.password
        ? `Compte ${data.email} mis à jour ; ses sessions ouvertes ont été fermées.`
        : `Compte ${data.email} mis à jour.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'La modification a échoué.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Modifier le compte" eyebrow={user.email} onClose={onClose} closeDisabled={saving}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        <label className="block text-sm font-semibold text-slate-700">
          Nom complet
          <input required data-kind="fullname" minLength={8} maxLength={100} value={name} onChange={(e) => setName(e.target.value)} className="form-control mt-1.5" />
        </label>
        <label className="block text-sm font-semibold text-slate-700">
          Rôle
          <select value={role} disabled={isSelf} onChange={(e) => setRole(e.target.value as AdminUserDto['role'])} className="form-control mt-1.5 disabled:bg-slate-100">
            <option value="COMMERCIAL">Commercial</option>
            <option value="DG">Directeur général (lecture seule)</option>
            <option value="ADMIN">Administrateur</option>
          </select>
          {isSelf && <span className="mt-1 block text-xs font-normal text-slate-400">Vous ne pouvez pas modifier votre propre rôle.</span>}
        </label>
        <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3">
          <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Réinitialiser le mot de passe (facultatif)</legend>
          <input autoCapitalize="none" autoCorrect="off" spellCheck={false} type="password" aria-label="Nouveau mot de passe" autoComplete="new-password" maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} className="form-control" placeholder="Nouveau mot de passe" />
          <input autoCapitalize="none" autoCorrect="off" spellCheck={false} type="password" aria-label="Confirmer le mot de passe" autoComplete="new-password" maxLength={128} value={confirm} onChange={(e) => setConfirm(e.target.value)} className="form-control" placeholder="Confirmer" />
          <p className="text-xs text-slate-400">Toutes les sessions ouvertes de ce compte seront fermées.</p>
        </fieldset>
        {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">{error}</p>}
        <footer className="flex justify-end gap-3 border-t border-slate-100 pt-4">
          <button type="button" onClick={onClose} disabled={saving} className="h-10 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50">
            Annuler
          </button>
          <button type="submit" disabled={saving} className="h-10 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
            {saving ? 'Enregistrement…' : 'Enregistrer'}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
