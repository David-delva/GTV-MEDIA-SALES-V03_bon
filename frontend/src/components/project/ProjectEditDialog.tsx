// =============================================================================
// GTV Media Sales — Composant : ProjectEditDialog
// Modification d'un projet en brouillon (PATCH /projects/:id).
// =============================================================================

import { useEffect, useState, type FormEvent } from 'react';
import { clientsApi, projectsApi, type ClientDto, type ProjectDto } from '../../services/api';
import { Modal } from '../ui/Modal';
import { Fcfa } from '../ui/FormInputs';

export function ProjectEditDialog({
  project,
  onClose,
  onSaved,
}: {
  project: ProjectDto;
  onClose: () => void;
  onSaved: (project: ProjectDto) => void;
}) {
  const [clients, setClients] = useState<ClientDto[]>([]);
  const [title, setTitle] = useState(project.title);
  const [clientId, setClientId] = useState(project.clientId);
  const [campaignStart, setCampaignStart] = useState(project.campaignStart ?? '');
  const [campaignEnd, setCampaignEnd] = useState(project.campaignEnd ?? '');
  const [budget, setBudget] = useState(project.budgetTarget != null ? String(project.budgetTarget) : '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    clientsApi.list()
      .then(({ data }) => {
        // le client actuel reste sélectionnable même s'il a été désactivé depuis
        const hasCurrent = data.some((c) => c.id === project.clientId);
        setClients(hasCurrent ? data : [{ id: project.clientId, name: project.clientName, sector: null, accountManager: null }, ...data]);
      })
      .catch((err: Error) => setError(err.message));
  }, [project.clientId, project.clientName]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (!title.trim()) return setError('Le titre est obligatoire.');
    if (campaignStart && campaignEnd && campaignEnd < campaignStart) {
      return setError('La date de fin doit être postérieure ou égale à la date de début.');
    }
    const parsedBudget = budget === '' ? null : Number(budget);
    if (parsedBudget !== null && (!Number.isFinite(parsedBudget) || parsedBudget < 0)) {
      return setError('Le budget cible doit être un nombre positif.');
    }
    setSaving(true);
    try {
      const { data } = await projectsApi.update(project.id, {
        title: title.trim(),
        ...(clientId !== project.clientId ? { clientId } : {}),
        campaignStart: campaignStart || null,
        campaignEnd: campaignEnd || null,
        budgetTarget: parsedBudget,
      });
      onSaved(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'La modification a échoué.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Modifier le projet" eyebrow={project.reference} onClose={onClose} closeDisabled={saving}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        <label className="block text-sm font-semibold text-slate-700">
          Titre du projet *
          <input required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} className="form-control mt-1.5" />
        </label>
        <label className="block text-sm font-semibold text-slate-700">
          Annonceur *
          <select value={clientId} onChange={(e) => setClientId(e.target.value)} className="form-control mt-1.5">
            {clients.map((client) => (
              <option key={client.id} value={client.id}>{client.name}{client.sector ? ` · ${client.sector}` : ''}</option>
            ))}
          </select>
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-sm font-semibold text-slate-700">
            Début de campagne
            <input type="date" value={campaignStart} onChange={(e) => setCampaignStart(e.target.value)} className="form-control mt-1.5" />
          </label>
          <label className="block text-sm font-semibold text-slate-700">
            Fin de campagne
            <input type="date" min={campaignStart || undefined} value={campaignEnd} onChange={(e) => setCampaignEnd(e.target.value)} className="form-control mt-1.5" />
          </label>
        </div>
        <label className="block text-sm font-semibold text-slate-700">
          Budget cible
          <Fcfa className="mt-1.5">
            <input type="number" min="0" step="1" value={budget} onChange={(e) => setBudget(e.target.value)} className="form-control !pr-14" placeholder="Facultatif" />
          </Fcfa>
        </label>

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
