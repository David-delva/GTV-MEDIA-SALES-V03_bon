import { ExportButtons } from '../ui/TableTools';
import { QUOTE_COLUMNS } from '../../utils/exportColumns';
import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { quotesApi } from '../../services/salesApi';
import type { QuoteDto } from '../../services/salesApi';
import { errorMessage, fcfa, fdate, fdatetime } from '../../utils/salesFormat';
import { Alert, QuoteStatusBadge } from '../sales/SalesUi';

const STEPS = ['Plan média', 'Devis', 'Envoi', 'Facture'];

/** Étape en cours (index dans STEPS ; STEPS.length = parcours terminé). */
function currentStep(projectStatus: string, latest: QuoteDto | undefined): number {
  if (projectStatus === 'DRAFT') return 0;
  if (!latest) return 1;
  if (latest.status === 'DRAFT') return 2;
  if (latest.status === 'SENT') return 3;
  if (latest.status === 'ACCEPTED') return latest.invoice ? STEPS.length : 3;
  return 1; // refusé, expiré ou annulé : une nouvelle version est à préparer
}

function nextAction(projectStatus: string, latest: QuoteDto | undefined): string {
  if (projectStatus === 'DRAFT') return 'Composez le plan média, puis cliquez sur « Créer le devis » en haut de la page.';
  if (!latest) return 'Le plan est figé : générez le devis.';
  if (latest.status === 'DRAFT') return 'Ouvrez le devis, vérifiez-le, puis envoyez-le au client.';
  if (latest.status === 'SENT') return 'Devis envoyé : en attente de la réponse du client. La facture sera possible après son accord.';
  if (latest.status === 'ACCEPTED') return latest.invoice ? 'Facture émise.' : 'Devis accepté : ouvrez-le pour émettre la facture.';
  return 'Dernier devis refusé, expiré ou annulé : préparez une nouvelle version.';
}

/** Parcours de vente d'un projet : étapes, prochaine action et versions du devis officiel. */
export function ProjectQuotesPanel({ projectId, projectStatus, canWrite }: {
  projectId: string;
  projectStatus: string;
  canWrite: boolean;
}) {
  const navigate = useNavigate();
  const [quotes, setQuotes] = useState<QuoteDto[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setQuotes((await quotesApi.forProject(projectId)).data);
    } catch (err) {
      setError(errorMessage(err, 'Devis indisponibles.'));
    }
  }, [projectId]);

  useEffect(() => { void load(); }, [load, projectStatus]);

  const generate = async () => {
    setBusy(true);
    setError(null);
    try {
      const { data } = await quotesApi.generate(projectId);
      navigate(`/devis/${data.id}`);
    } catch (err) {
      setError(errorMessage(err, 'Génération impossible.'));
      setBusy(false);
    }
  };

  const latest = quotes?.reduce<QuoteDto | undefined>((best, q) => (!best || q.version > best.version ? q : best), undefined);
  const step = currentStep(projectStatus, latest);
  const submitted = projectStatus !== 'DRAFT';
  const accepted = quotes?.some((q) => q.status === 'ACCEPTED');
  const canGenerate = canWrite && submitted && !!quotes && !accepted && projectStatus !== 'CLOSED_WON';

  return (
    <section className="surface-card space-y-3 p-4 sm:p-5" aria-label="Devis officiel">
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-2">
        {STEPS.map((label, index) => (
          <li key={label} className="flex items-center gap-2" aria-current={index === step ? 'step' : undefined}>
            <span className={`grid h-6 w-6 place-items-center rounded-full text-2xs font-semibold ${
              index < step ? 'bg-gtv-green text-white' : index === step ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-400'
            }`}>
              {index < step ? '✓' : index + 1}
            </span>
            <span className={`text-xs font-semibold ${index === step ? 'text-brand-600' : 'text-slate-500'}`}>{label}</span>
            {index < STEPS.length - 1 && <span className="text-slate-300" aria-hidden="true">→</span>}
          </li>
        ))}
      </ol>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-600">{submitted && !quotes ? 'Chargement des devis…' : nextAction(projectStatus, latest)}</p>
        <div className="flex flex-wrap gap-2">
          {latest && (latest.status === 'DRAFT' || latest.status === 'SENT' || latest.status === 'ACCEPTED') && (
            <Link to={latest.invoice ? `/factures/${latest.invoice.id}` : `/devis/${latest.id}`} className="btn-primary !py-1.5 text-xs">
              {latest.invoice ? 'Voir la facture' : 'Ouvrir le devis'}
            </Link>
          )}
          {canGenerate && (
            <button type="button" className={`${latest && (latest.status === 'DRAFT' || latest.status === 'SENT') ? 'btn-secondary' : 'btn-primary'} !py-1.5 text-xs`} disabled={busy} onClick={() => void generate()}>
              {busy ? 'Génération…' : latest ? 'Générer une nouvelle version' : 'Générer le devis'}
            </button>
          )}
        </div>
      </div>

      {error && <Alert>{error}</Alert>}

      {quotes && quotes.length > 0 && <ExportButtons title="Devis du projet" columns={QUOTE_COLUMNS} rows={quotes} />}

      {quotes && quotes.length > 0 && (
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {quotes.map((q) => (
            <li key={q.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <Link to={`/devis/${q.id}`} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{q.reference}</Link>
              <span className="text-xs text-slate-500">v{q.version} · {fdatetime(q.createdAt)}</span>
              <span className="ml-auto text-xs tabular-nums text-slate-500">HT {fcfa(q.totalHt, q.currency)} · TVA {fcfa(q.totalTva, q.currency)}</span>
              <span className="text-sm font-semibold tabular-nums">{fcfa(q.totalTtc, q.currency)} TTC</span>
              <QuoteStatusBadge status={q.status} />
              {q.invoice && <Link to={`/factures/${q.invoice.id}`} className="text-2xs font-semibold text-gtv-green hover:underline">{q.invoice.reference}</Link>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
