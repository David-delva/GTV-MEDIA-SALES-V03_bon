// =============================================================================
// GTV Media Sales — Page : ProjectWorkspace (version connectée)
// Orchestre : chargement du projet et de SA grille, sélection de segment,
// scoring batch, simulateur (restauré depuis le serveur), enregistrement du
// plan, modification du projet et de son statut, relances, création du devis.
// =============================================================================

import React, { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CampaignAssistant } from '../components/assistant/CampaignAssistant';
import { SimulatorPanel } from '../components/simulator/SimulatorPanel';
import { NewSegmentDialog } from '../components/project/NewSegmentDialog';
import { FollowUpsPanel } from '../components/project/FollowUpsPanel';
import { ProjectQuotesPanel } from '../components/project/ProjectQuotesPanel';
import { ProjectEditDialog } from '../components/project/ProjectEditDialog';
import { useWorkspaceData } from '../hooks/useWorkspaceData';
import { useSimulatorSync } from '../hooks/useSimulatorSync';
import { useSimulationSave } from '../hooks/useSimulationSave';
import { useSimulatorStore } from '../store/simulatorStore';
import { useTva, vatTotals } from '../hooks/useTva';
import { useAuthStore } from '../store/authStore';
import { projectsApi } from '../services/api';
import type { ProjectDto } from '../services/api';
import { AppShell } from '../components/ui/AppShell';

const STATUS_TRANSITIONS: Record<string, string[]> = {
  SUBMITTED: ['NEGOTIATION', 'CLOSED_WON', 'CLOSED_LOST'],
  NEGOTIATION: ['CLOSED_WON', 'CLOSED_LOST'],
};

interface ProjectWorkspaceProps {
  projectId: string;
  onSubmitSuccess: () => void; // navigation vers le récapitulatif
}

const STATUS_LABELS: Record<string, string> = {
  DRAFT: 'Brouillon',
  SUBMITTED: 'Soumis',
  NEGOTIATION: 'Négociation',
  CLOSED_WON: 'Gagné',
  CLOSED_LOST: 'Perdu',
};

export function ProjectWorkspace({ projectId, onSubmitSuccess }: ProjectWorkspaceProps) {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const [project, setProject]           = useState<ProjectDto | null>(null);
  const [targetSegment, setSegment]     = useState('');
  const [loadingProject, setLoadingP]   = useState(true);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [editOpen, setEditOpen]         = useState(false);
  const [segmentOpen, setSegmentOpen]   = useState(false);
  const [notice, setNotice]             = useState<string | null>(null);
  const [statusError, setStatusError]   = useState<string | null>(null);
  const [changingStatus, setChanging]   = useState(false);

  const {
    availableSegments,
    scoredOptions,
    rateCard,
    isLoadingRateCard,
    isLoadingOptions,
    error: dataError,
    optionsError,
    fetchOptionsForSegment,
    createSegment,
    formats,
    reloadRateCard,
  } = useWorkspaceData(project?.rateCardId);

  // Restaure le plan enregistré (ou le plan figé) du projet
  const { isRestoring, restoreError } = useSimulatorSync(project);
  const { save, isSaving, error: saveError, clearError } = useSimulationSave();

  const { lines, computed, isDirty, lastSavedAt, setBudgetTarget } = useSimulatorStore();
  const tvaRate = useTva();

  // Chargement du projet
  useEffect(() => {
    let cancelled = false;
    setLoadingP(true);
    projectsApi.getOne(projectId)
      .then(({ data }) => { if (!cancelled) setProject(data); })
      .catch((err) => { if (!cancelled) setProjectError(err.message); })
      .finally(() => { if (!cancelled) setLoadingP(false); });
    return () => { cancelled = true; };
  }, [projectId]);

  // Classe les offres à l'ouverture, puis à chaque changement de segment
  useEffect(() => {
    void fetchOptionsForSegment(targetSegment);
  }, [targetSegment, rateCard]); // eslint-disable-line react-hooks/exhaustive-deps

  // Avertit avant de quitter la page avec des modifications non enregistrées
  const isDraft  = project?.status === 'DRAFT';
  const canWrite = Boolean(
    project && user && (user.role === 'ADMIN' || (user.role === 'COMMERCIAL' && project.ownerId === user.id))
  );
  const canEdit  = isDraft && canWrite;
  useEffect(() => {
    if (!canEdit || !isDirty) return;
    const handler = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [canEdit, isDirty]);

  const isLoading = loadingProject || isLoadingRateCard || isRestoring;
  const error     = projectError ?? dataError;

  if (isLoading) return <WorkspaceLoader />;
  if (error)     return <WorkspaceError message={error} />;
  if (!project)  return null;

  const handleSave = async () => {
    setNotice(null);
    const updated = await save(project);
    if (updated) {
      setProject(updated);
      setNotice('Plan média enregistré.');
    }
  };

  const handlePrepareQuote = async () => {
    setNotice(null);
    if (isDirty) {
      const updated = await save(project);
      if (!updated) return;
      setProject(updated);
    }
    onSubmitSuccess();
  };

  const canSubmit = lines.length > 0 && canEdit;
  const transitions = canWrite ? STATUS_TRANSITIONS[project.status] ?? [] : [];

  const handleStatusChange = async (status: string) => {
    if (status.startsWith('CLOSED_') && !window.confirm(`Passer le projet à « ${STATUS_LABELS[status]} » ? Ce statut est définitif.`)) return;
    setNotice(null);
    setStatusError(null);
    setChanging(true);
    try {
      await projectsApi.updateStatus(project.id, status);
      setProject({ ...project, status: status as ProjectDto['status'] });
      setNotice('Le statut du projet a été mis à jour.');
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : 'Impossible de changer le statut du projet.');
    } finally {
      setChanging(false);
    }
  };

  return (
    <AppShell eyebrow="Projet média" title={project.title}>
      <div className="flex min-h-[calc(100vh-147px)] flex-col">
      <header className="border-b border-slate-200/80 bg-white px-5 py-3 lg:px-8">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-3">
        <Link to="/projects" className="mr-1 text-slate-400 transition hover:text-[#0055B8]" aria-label="Retour aux commandes">
          ←
        </Link>
        <div className="min-w-[150px]">
          <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-slate-400">{project.reference}</span>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span>{project.clientName}</span>
            <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold text-slate-600">
              {STATUS_LABELS[project.status] ?? project.status}
            </span>
            {transitions.length > 0 && (
              <select
                aria-label="Changer le statut du projet"
                value=""
                disabled={changingStatus}
                onChange={(e) => { if (e.target.value) void handleStatusChange(e.target.value); }}
                className="form-control !min-h-[32px] !w-auto !py-1 text-xs font-semibold"
              >
                <option value="" disabled>{changingStatus ? 'Mise à jour…' : 'Changer le statut'}</option>
                {transitions.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
              </select>
            )}
            {canEdit && (
              <button type="button" onClick={() => setEditOpen(true)} className="font-semibold text-[#0055B8] hover:underline">
                Modifier
              </button>
            )}
          </div>
        </div>

        {/* Sélecteur de segment */}
        <div className="flex min-w-0 basis-full flex-wrap items-center gap-2 sm:basis-auto lg:ml-4">
          <label htmlFor="segment-select" className="text-xs font-bold uppercase tracking-wide text-slate-500 sm:whitespace-nowrap">
            Segment cible :
          </label>
          <select
            id="segment-select"
            value={targetSegment}
            onChange={(e) => setSegment(e.target.value)}
            className="form-control min-w-0 !min-h-[38px] w-full !py-1.5 sm:min-w-[180px] sm:w-auto"
          >
            <option value="">Tous publics (sans segment)</option>
            {availableSegments.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          {user && user.role !== 'DG' && (
            <button type="button" onClick={() => setSegmentOpen(true)} className="btn-secondary !py-1.5 text-xs">
              + Nouveau segment
            </button>
          )}
        </div>

        {/* Résumé budget + enregistrement + soumission */}
        <div className="ml-auto flex flex-wrap items-center justify-end gap-3 sm:gap-4">
          {project.budgetTarget ? (
            <div className="text-sm text-right">
              <div className="font-semibold">{fmt(computed.totalNet)} FCFA HT</div>
              {tvaRate !== null && <div className="text-xs font-semibold text-[#0055B8]">{fmt(vatTotals(computed.totalNet, tvaRate).ttc)} FCFA TTC (TVA {tvaRate} %)</div>}
              <div className="text-xs text-gray-500">
                sur {fmt(project.budgetTarget)} FCFA cible
              </div>
            </div>
          ) : null}
          {canEdit && (
            <div className="flex items-center gap-2">
              <span className={`text-[11px] ${isDirty ? 'font-semibold text-amber-600' : 'text-slate-400'}`} aria-live="polite">
                {isDirty ? 'Modifications non enregistrées' : lastSavedAt ? `Enregistré ${formatTime(lastSavedAt)}` : 'Aucun enregistrement'}
              </span>
              <button
                type="button"
                onClick={() => void handleSave()}
                disabled={isSaving || !isDirty}
                className="h-10 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isSaving ? 'Enregistrement…' : 'Enregistrer'}
              </button>
            </div>
          )}
          <button
            type="button"
            onClick={() => (canSubmit ? void handlePrepareQuote() : navigate(`/projects/${projectId}/submit`))}
            disabled={(!canSubmit && isDraft) || isSaving}
            className={`flex h-10 items-center rounded-lg px-4 text-sm font-bold transition-colors ${
              canSubmit || !isDraft
                ? 'bg-[#0055B8] text-white shadow-[0_8px_18px_rgba(0,85,184,0.14)] hover:bg-[#00338D]'
                : 'bg-gray-200 text-gray-400 cursor-not-allowed'
            }`}
          >
            {isDraft ? 'Créer le devis' : 'Voir le récapitulatif'}
          </button>
        </div>
        </div>
      </header>

      <div className="mx-auto w-full max-w-[1600px] px-5 pt-4 lg:px-8">
        <ProjectQuotesPanel projectId={project.id} projectStatus={project.status} canWrite={canWrite} />
      </div>

      {(notice || statusError || saveError || restoreError || optionsError || !canEdit) && (
        <div className="mx-auto w-full max-w-[1600px] space-y-2 px-5 pt-4 lg:px-8">
          {!canEdit && (
            <p role="status" className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
              {isDraft
                ? 'Lecture seule : vous pouvez explorer le plan, mais pas l’enregistrer.'
                : 'Projet soumis : le plan média est figé. Les simulations ne sont plus enregistrées.'}
            </p>
          )}
          {notice && <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">{notice}</p>}
          {statusError && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{statusError}</p>}
          {saveError && (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {saveError}
              <button type="button" onClick={clearError} className="ml-2 underline" aria-label="Fermer">✕</button>
            </p>
          )}
          {restoreError && <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">Plan enregistré non restauré : {restoreError}</p>}
          {optionsError && <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">Scoring indisponible : {optionsError}</p>}
        </div>
      )}

      {/* Layout split-panel */}
      <main className="mx-auto mt-4 flex w-full max-w-[1600px] flex-1 flex-col overflow-visible lg:flex-row lg:overflow-hidden">

        {/* Panneau gauche : Assistant */}
        <aside className="w-full shrink-0 border-b border-slate-200 bg-white p-5 lg:w-[390px] lg:overflow-y-auto lg:border-b-0 lg:border-r">
          <h2 className="mb-4 text-[11px] font-bold uppercase tracking-[0.14em] text-slate-500">
            Assistant de Campagne
          </h2>
          <CampaignAssistant
            options={scoredOptions}
            isLoading={isLoadingOptions}
            targetSegment={targetSegment}
            rateCardId={project.rateCardId}
            formats={formats}
            canManage={user?.role === 'ADMIN' && rateCard?.status === 'DRAFT'}
            canEditPlan={canEdit}
            onChanged={reloadRateCard}
          />
        </aside>

        {/* Panneau droit : Simulateur + relances */}
        <div className="flex-1 space-y-6 overflow-y-auto p-5 lg:p-6">
          <div>
            <h2 className="mb-4 text-[11px] font-bold uppercase tracking-[0.14em] text-slate-500">
              Simulateur Budgétaire
            </h2>
            <SimulatorPanel />
          </div>
          <FollowUpsPanel projectId={project.id} canWrite={canWrite} />
        </div>
      </main>
      </div>

      {segmentOpen && (
        <NewSegmentDialog
          onClose={() => setSegmentOpen(false)}
          onCreate={async (name) => {
            setSegment(await createSegment(name));
            setSegmentOpen(false);
          }}
        />
      )}

      {editOpen && (
        <ProjectEditDialog
          project={project}
          onClose={() => setEditOpen(false)}
          onSaved={(updated) => {
            setProject(updated);
            // le budget vient d'être enregistré sur le projet : l'état « modifié » reste celui d'avant
            const { isDirty: wasDirty, lastSavedAt: savedAt, markSaved } = useSimulatorStore.getState();
            setBudgetTarget(updated.budgetTarget ?? 0);
            if (!wasDirty) markSaved(savedAt ?? '');
            setEditOpen(false);
            setNotice('Projet mis à jour.');
          }}
        />
      )}
    </AppShell>
  );
}

// ── Sous-composants utilitaires ───────────────────────────────────────────────

function WorkspaceLoader() {
  return (
    <div className="min-h-screen flex items-center justify-center text-gray-400">
      <div className="text-center space-y-2">
        <div className="w-8 h-8 border-2 border-gtv-blue-light border-t-transparent rounded-full animate-spin mx-auto" />
        <p className="text-sm">Chargement du projet…</p>
      </div>
    </div>
  );
}

function WorkspaceError({ message }: { message: string }) {
  return (
    <div className="min-h-screen flex items-center justify-center px-5">
      <div className="bg-red-50 border border-red-200 rounded-lg p-6 max-w-md text-center">
        <p className="text-red-700 font-medium">Erreur de chargement</p>
        <p className="text-red-600 text-sm mt-1">{message}</p>
        <Link to="/projects" className="mt-4 inline-block text-sm font-semibold text-[#0055B8] hover:underline">
          ← Retour aux commandes
        </Link>
      </div>
    </div>
  );
}

const fmt = (n: number) =>
  new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 }).format(n);

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const sameDay = date.toDateString() === new Date().toDateString();
  return sameDay
    ? `à ${new Intl.DateTimeFormat('fr-FR', { timeStyle: 'short' }).format(date)}`
    : `le ${new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short', timeStyle: 'short' }).format(date)}`;
}
