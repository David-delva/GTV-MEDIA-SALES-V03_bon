import React, { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Modal } from '../ui/Modal';
import { Alert, Field } from './SalesUi';

/** Créneau complet : le motif saisi est soumis, le serveur invite à choisir un autre créneau. */
export function ForceSendDialog({ message, refused, busy, onClose, onConfirm }: {
  message: string;
  refused: boolean;
  busy: boolean;
  onClose: () => void;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (reason.trim()) onConfirm(reason.trim());
  };
  return (
    <Modal title="Créneau complet" eyebrow={refused ? 'Devis non envoyé' : 'Envoi impossible'} onClose={onClose} closeDisabled={busy}>
      <form onSubmit={submit} className="space-y-4">
        <Alert>{message}</Alert>
        {!refused && (
          <Field label="Motif de l’envoi">
            <textarea required rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} className="form-control" />
          </Field>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>{refused ? 'Fermer' : 'Annuler'}</button>
          {refused
            ? <Link to="/disponibilites" className="btn-primary">Voir les créneaux libres</Link>
            : <button type="submit" className="btn-primary" disabled={busy || !reason.trim()}>{busy ? 'Envoi…' : 'Soumettre le devis'}</button>}
        </div>
      </form>
    </Modal>
  );
}
