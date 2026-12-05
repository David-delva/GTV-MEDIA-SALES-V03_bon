// Création d'un segment cible depuis l'espace de travail d'un projet.

import React, { useState } from 'react';
import { Modal } from '../ui/Modal';
import { Alert, Field } from '../sales/SalesUi';
import { errorMessage } from '../../utils/salesFormat';

export function NewSegmentDialog({ onClose, onCreate }: {
  onClose: () => void;
  onCreate: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy || !name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await onCreate(name.trim());
    } catch (err) {
      setError(errorMessage(err, 'Le segment n’a pas pu être créé.'));
      setBusy(false);
    }
  };

  return (
    <Modal title="Nouveau segment cible" description="Il sera ajouté aux menus de l’application, du site public et de l’espace client."
      onClose={onClose} closeDisabled={busy}>
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        <Field label="Nom du segment">
          <input autoFocus required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} className="form-control" placeholder="Ex. Femmes 25-49 ans" />
        </Field>
        {error && <Alert>{error}</Alert>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>Annuler</button>
          <button type="submit" className="btn-primary" disabled={busy || !name.trim()}>{busy ? 'Création…' : 'Créer le segment'}</button>
        </div>
      </form>
    </Modal>
  );
}
