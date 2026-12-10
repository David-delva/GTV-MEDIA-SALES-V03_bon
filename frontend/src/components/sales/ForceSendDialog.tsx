import React from 'react';
import { Link } from 'react-router-dom';
import { Modal } from '../ui/Modal';
import { Alert } from './SalesUi';

/** Créneau complet : l'envoi est refusé et l'utilisateur est invité à consulter les disponibilités. */
export function ForceSendDialog({ message, onClose }: {
  message: string;
  onClose: () => void;
}) {
  return (
    <Modal title="Créneau complet" eyebrow="Envoi impossible" onClose={onClose}>
      <div className="space-y-4">
        <Alert>{message}</Alert>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}>Fermer</button>
          <Link to="/disponibilites" className="btn-primary">Voir les créneaux libres</Link>
        </div>
      </div>
    </Modal>
  );
}
