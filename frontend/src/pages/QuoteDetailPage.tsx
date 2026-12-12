import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { availabilityHref, rundownHref } from '../components/planning/PlanningLinks';
import { Modal } from '../components/ui/Modal';
import { Alert, Field, Loading, PdfLink, QuoteStatusBadge, SectionTitle, Totals } from '../components/sales/SalesUi';
import { ExportButtons } from '../components/ui/TableTools';
import { quoteLineColumns } from '../utils/exportColumns';
import { useAuthStore } from '../store/authStore';
import { invoicesApi, quotesApi } from '../services/salesApi';
import { ApiError } from '../services/api';
import { ForceSendDialog } from '../components/sales/ForceSendDialog';
import { AdBreakSelect } from '../components/sales/AdBreakSelect';
import type { QuoteDetailDto } from '../services/salesApi';
import { airTimeLabel, DAYPARTS, errorMessage, fcfa, fdate, fdatetime, periodLabel, PROJECT_STATUS } from '../utils/salesFormat';
import { confirmAction } from '../components/ui/ConfirmDialog';

type EditLine = { id: string; quantity: number; discountPct: number; startDate: string; endDate: string; adBreakId: string; keep: boolean };

const linePayload = (edit: Record<string, EditLine>) => Object.values(edit).filter((l) => l.keep)
  .map(({ id, quantity, discountPct, startDate, endDate, adBreakId }) => ({ id, quantity, discountPct, startDate: startDate || null, endDate: endDate || null, adBreakId: adBreakId || null }));

export function QuoteDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const role = useAuthStore((s) => s.user?.role);
  const canWrite = role === 'ADMIN' || role === 'COMMERCIAL';
  const [quote, setQuote] = useState<QuoteDetailDto | null>(null);
  const [edit, setEdit] = useState<Record<string, EditLine>>({});
  const [conditions, setConditions] = useState('');
  const [validity, setValidity] = useState(30);
  const [tvaRate, setTvaRate] = useState('0');
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Alerte espace client (une entreprise = un compte, une adresse = une entreprise) : transformation ou envoi.
  const location = useLocation();
  const [portalWarning, setPortalWarning] = useState<string | null>((location.state as { portalWarning?: string } | null)?.portalWarning ?? null);
  const [refuseOpen, setRefuseOpen] = useState(false);
  const [fullMessage, setFullMessage] = useState<string | null>(null);
  const isAdmin = role === 'ADMIN';
  const [reason, setReason] = useState('');
  const [scheduling, setScheduling] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);

  const apply = (data: QuoteDetailDto) => {
    setQuote(data);
    setEdit(Object.fromEntries(data.lines.map((l) => [l.id, { id: l.id, quantity: l.quantity, discountPct: l.discountPct, startDate: l.startDate ?? '', endDate: l.endDate ?? '', adBreakId: l.adBreakId ?? '', keep: true }])));
    setConditions(data.conditions ?? '');
    setValidity(data.validityDays);
    setTvaRate(String(data.tvaRate));
  };

  const load = useCallback(async () => {
    try {
      apply((await quotesApi.get(id!)).data);
    } catch (err) {
      setError(errorMessage(err, 'Devis introuvable.'));
    }
  }, [id]);

  useEffect(() => { void load(); }, [load]);

  const run = async (key: string, action: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(null);
    }
  };

  const isDraft = quote?.status === 'DRAFT';
  const reopenable = quote !== null && ['SENT', 'REFUSED', 'EXPIRED'].includes(quote.status);
  const editable = (isDraft || reopenable) && canWrite;
  const planning = editable || scheduling; // dates et horaire modifiables

  const preview = useMemo(() => {
    if (!quote) return null;
    const lines = quote.lines.map((l) => {
      const e = edit[l.id];
      if (!e?.keep) return 0;
      const gross = Math.round(l.unitPriceHt * e.quantity * 100) / 100;
      return Math.round(gross * (100 - e.discountPct)) / 100;
    });
    const ht = Math.round(lines.reduce((a, b) => a + b, 0) * 100) / 100;
    const tva = Math.round(ht * (Number(tvaRate) || 0)) / 100;
    return { ht, tva, ttc: ht + tva };
  }, [quote, edit, tvaRate]);

  const dirty = !!quote && (isDraft || reopenable) && (
    conditions !== (quote.conditions ?? '') || validity !== quote.validityDays || Number(tvaRate) !== quote.tvaRate ||
    quote.lines.some((l) => { const e = edit[l.id]; return !e.keep || e.quantity !== l.quantity || e.discountPct !== l.discountPct || e.startDate !== (l.startDate ?? '') || e.endDate !== (l.endDate ?? '') || e.adBreakId !== (l.adBreakId ?? ''); })
  );

  const save = () => run('save', async () => {
    const lines = linePayload(edit);
    if (lines.length === 0) throw new Error('Le devis doit garder au moins une ligne.');
    apply((await quotesApi.update(quote!.id, { conditions, validityDays: validity, tvaRate: Number(tvaRate) || 0, lines })).data);
    setNotice(reopenable ? 'Devis modifié : il repasse en brouillon, pensez à le renvoyer au client.' : 'Brouillon enregistré.');
  });

  const send = () => run('send', async () => {
    if (dirty) {
      apply((await quotesApi.update(quote!.id, {
        conditions, validityDays: validity, tvaRate: Number(tvaRate) || 0,
        lines: linePayload(edit),
      })).data);
    }
    let data;
    try {
      data = (await quotesApi.send(quote!.id)).data;
    } catch (err) {
      if (err instanceof ApiError && err.code === 'SLOT_FULL') {
        setFullMessage(err.message);
        return;
      }
      throw err;
    }
    setFullMessage(null);
    apply(data);
    setPortalWarning(data.portalWarning);
    setNotice(data.emailSent
      ? `Devis envoyé à ${data.clientEmail} avec le PDF en pièce jointe. Le client peut aussi l'accepter depuis son espace client.`
      : "Devis marqué comme envoyé. Aucun e-mail n'a été expédié : la fiche client n'a pas d'adresse e-mail (remettez le PDF au client).");
  });

  const decide = (decision: 'ACCEPT' | 'REFUSE') => run(decision, async () => {
    apply((await quotesApi.decide(quote!.id, decision, decision === 'REFUSE' ? reason : undefined)).data);
    setRefuseOpen(false);
    setNotice(decision === 'ACCEPT' ? 'Accord du client enregistré : le devis est devenu une commande, vous pouvez émettre la facture.' : 'Refus enregistré.');
  });

  const saveSchedule = () => run('schedule', async () => {
    const lines = quote!.lines.filter((l) => l.channel).map((l) => {
      const e = edit[l.id];
      return { id: l.id, startDate: e.startDate || null, endDate: e.endDate || null, adBreakId: e.adBreakId || null };
    });
    apply((await quotesApi.schedule(quote!.id, lines)).data);
    setScheduling(false);
    setNotice('Diffusion programmée : elle figure dans le conducteur et dans les disponibilités.');
  });

  const cancelOrder = async () => {
    if (!(await confirmAction({
      title: 'Annuler la commande',
      message: `La commande ${quote!.reference} sera annulée et ses places libérées. Cette action est définitive.`,
      confirmLabel: 'Annuler la commande',
    }))) return;
    void run('cancel', async () => {
      apply((await quotesApi.cancel(quote!.id, reason.trim())).data);
      setCancelOpen(false);
      setReason('');
      setNotice('Commande annulée : ses places sont libérées.');
    });
  };

  const invoice = () => run('invoice', async () => {
    const { data } = await invoicesApi.createFromQuote(quote!.id);
    navigate(`/factures/${data.id}`);
  });

  const remove = async () => {
    if (!(await confirmAction({ message: `Voulez-vous vraiment supprimer le devis ${quote!.reference} ? Vous pourrez le restaurer depuis la corbeille.` }))) return;
    void run('delete', async () => {
      await quotesApi.remove(quote!.id);
      navigate('/devis');
    });
  };

  const newVersion = () => run('version', async () => {
    const { data } = await quotesApi.generate(quote!.projectId!);
    navigate(`/devis/${data.id}`);
  });

  if (!quote) {
    return (
      <AppShell eyebrow="Devis" title="Devis">
        <main className="mx-auto max-w-5xl px-5 py-7 lg:px-8">{error ? <Alert>{error}</Alert> : <Loading />}</main>
      </AppShell>
    );
  }

  return (
    <AppShell eyebrow={`Devis · version ${quote.version}`} title={quote.reference}>
      <main className="mx-auto max-w-5xl space-y-5 px-5 py-7 lg:px-8">
        <div className="flex flex-wrap items-center gap-3">
          <Link to="/devis" className="text-sm font-semibold text-slate-500 hover:text-slate-800">← Tous les devis</Link>
          <span className="ml-auto" />
          <QuoteStatusBadge status={quote.status} />
          <PdfLink href={quotesApi.pdfUrl(quote.id)} label="Voir le PDF" />
        </div>

        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}
        {portalWarning && <Alert kind="warning">Espace client : {portalWarning}</Alert>}

        <section className="surface-card grid gap-4 p-5 sm:grid-cols-3">
          <div>
            <p className="text-2xs font-semibold uppercase tracking-wide text-slate-400">Client</p>
            <Link to={`/clients/${quote.clientId}`} className="font-semibold text-slate-800 hover:underline">{quote.clientName}</Link>
            <p className="text-xs text-slate-500">{quote.clientEmail ?? 'Pas d’e-mail de facturation'}</p>
          </div>
          <div>
            <p className="text-2xs font-semibold uppercase tracking-wide text-slate-400">{quote.projectId ? 'Commande / dossier' : 'Objet'}</p>
            {quote.projectId ? (
              <>
                <Link to={`/projects/${quote.projectId}`} className="font-semibold text-slate-800 hover:underline">{quote.projectTitle}</Link>
                <p className="text-xs text-slate-500">{quote.projectReference} · {PROJECT_STATUS[quote.projectStatus ?? ''] ?? quote.projectStatus}</p>
              </>
            ) : (
              <>
                <p className="font-semibold text-slate-800">{quote.projectTitle}</p>
                <p className="text-xs text-slate-500">Devis sans projet</p>
              </>
            )}
          </div>
          <div>
            <p className="text-2xs font-semibold uppercase tracking-wide text-slate-400">Suivi</p>
            <p className="text-xs text-slate-600">Créé le {fdatetime(quote.createdAt)} · {quote.ownerName}</p>
            {quote.sentAt && <p className="text-xs text-slate-600">Envoyé le {fdatetime(quote.sentAt)}</p>}
            {quote.validUntil && <p className="text-xs text-slate-600">Valable jusqu’au {fdate(quote.validUntil)}</p>}
            {quote.clientDecisionAt && (
              <p className="text-xs text-slate-600">
                Décision le {fdatetime(quote.clientDecisionAt)} ({quote.decidedVia === 'PORTAL' ? 'espace client' : 'saisie GTV'})
              </p>
            )}
            {quote.cancelledAt && <p className="text-xs font-semibold text-red-700">Commande annulée le {fdatetime(quote.cancelledAt)} : {quote.cancelReason}</p>}
            {quote.decisionReason && <p className="text-xs text-slate-600">Motif : {quote.decisionReason}</p>}
          </div>
        </section>

        <section className="surface-card p-5">
          <SectionTitle action={<ExportButtons title={`Lignes du devis ${quote.reference}`} columns={quoteLineColumns(quote)} rows={quote.lines} />}>Lignes du devis</SectionTitle>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead className="text-left text-2xs font-semibold uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Format</th>
                  <th className="py-2 pr-3 text-right">Qté</th>
                  <th className="py-2 pr-3 text-right">P.U. HT</th>
                  <th className="py-2 pr-3 text-right">Remise</th>
                  <th className="py-2 text-right">Total HT</th>
                  {editable && <th className="py-2 pl-3" />}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {quote.lines.map((l) => {
                  const e = edit[l.id];
                  return (
                    <tr key={l.id} className={e && !e.keep ? 'opacity-40' : ''}>
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-slate-800">{l.label}</div>
                        <div className="text-2xs text-slate-400">{[DAYPARTS[l.daypart ?? ''] ?? l.daypart, l.channel].filter(Boolean).join(' · ')}</div>
                        {planning && e?.keep && l.channel ? (
                          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-2xs text-slate-500">
                            Diffusion du
                            <input type="date" value={e.startDate} aria-label={`Début de diffusion ${l.label}`}
                              onChange={(ev) => setEdit({ ...edit, [l.id]: { ...e, startDate: ev.target.value, endDate: e.endDate || ev.target.value } })}
                              className="form-control !min-h-[32px] !w-36 !py-1 !text-xs" />
                            au
                            <input type="date" value={e.endDate} min={e.startDate || undefined} aria-label={`Fin de diffusion ${l.label}`}
                              onChange={(ev) => setEdit({ ...edit, [l.id]: { ...e, endDate: ev.target.value } })}
                              className="form-control !min-h-[32px] !w-36 !py-1 !text-xs" />
                            {quote.lines.length > 1 && e.startDate && e.endDate && (
                              <button type="button" className="font-semibold text-brand-600 hover:underline"
                                onClick={() => setEdit(Object.fromEntries(Object.entries(edit).map(([key, v]) => [key, { ...v, startDate: e.startDate, endDate: e.endDate }])))}>
                                Appliquer à toutes les lignes
                              </button>
                            )}
                          </div>
                        ) : l.startDate ? (
                          <div className="flex flex-wrap items-center gap-x-2 text-2xs text-slate-500">
                            {periodLabel(l.startDate, l.endDate)}
                            {l.channel && (
                              <>
                                <Link to={rundownHref(l.startDate, l.channel)} className="font-semibold text-brand-600 hover:underline">Conducteur</Link>
                                <Link to={availabilityHref(l.startDate, l.channel)} className="font-semibold text-brand-600 hover:underline">Disponibilités</Link>
                              </>
                            )}
                          </div>
                        ) : quote.status === 'ACCEPTED' && l.channel && (
                          <div className="text-2xs font-semibold text-warning-700">À programmer : absente du conducteur</div>
                        )}
                        {planning && e?.keep && l.channel && l.formatId ? (
                          <AdBreakSelect staff excludeQuote={quote.id} className="mt-2 max-w-sm" channel={l.channel} daypart={l.daypart ?? ''}
                            formatId={l.formatId} quantity={e.quantity} start={e.startDate} end={e.endDate} value={e.adBreakId}
                            onChange={(adBreakId) => setEdit((current) => ({ ...current, [l.id]: { ...current[l.id], adBreakId } }))} />
                        ) : l.airTime && <div className="text-2xs font-semibold text-slate-600">{airTimeLabel(l.airTime, l.adBreakLabel)}</div>}
                      </td>
                      <td className="py-2.5 pr-3 text-right">
                        {editable && e?.keep ? (
                          <input type="number" min={1} max={100000} value={e.quantity} aria-label={`Quantité ${l.label}`}
                            onChange={(ev) => setEdit({ ...edit, [l.id]: { ...e, quantity: Math.max(1, Math.floor(Number(ev.target.value) || 1)) } })}
                            className="form-control !min-h-[34px] !w-20 !py-1 text-right" />
                        ) : l.quantity}
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums">{fcfa(l.unitPriceHt, quote.currency)}</td>
                      <td className="py-2.5 pr-3 text-right">
                        {editable && e?.keep ? (
                          <span className="inline-flex items-center gap-1">
                            <input type="number" min={0} max={l.discountMaxPct} step={0.5} value={e.discountPct} aria-label={`Remise ${l.label}`}
                              onChange={(ev) => setEdit({ ...edit, [l.id]: { ...e, discountPct: Math.min(l.discountMaxPct, Math.max(0, Number(ev.target.value) || 0)) } })}
                              className="form-control !min-h-[34px] !w-20 !py-1 text-right" />
                            <span className="text-2xs text-slate-400">≤ {l.discountMaxPct} %</span>
                          </span>
                        ) : l.discountPct ? `${l.discountPct} %` : '—'}
                      </td>
                      <td className="py-2.5 text-right font-semibold tabular-nums">{fcfa(l.totalHt, quote.currency)}</td>
                      {editable && (
                        <td className="py-2.5 pl-3 text-right">
                          <button type="button" onClick={async () => {
                              if (e.keep && !(await confirmAction({ message: `Voulez-vous vraiment retirer « ${l.label} » du devis ? La suppression sera effective à l’enregistrement.`, confirmLabel: 'Retirer' }))) return;
                              setEdit((current) => ({ ...current, [l.id]: { ...current[l.id], keep: !e.keep } }));
                            }}
                            className="text-xs font-semibold text-slate-500 hover:text-red-600">{e?.keep ? 'Retirer' : 'Rétablir'}</button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex flex-col gap-4 sm:flex-row sm:items-end">
            {editable && dirty && preview && (
              <p className="text-xs text-amber-700">Aperçu après enregistrement : {fcfa(preview.ttc, quote.currency)} TTC</p>
            )}
            {editable && (
              <label className="block text-xs font-semibold text-slate-600">TVA (%)
                <input type="number" min={0} max={100} step="0.01" value={tvaRate} onChange={(e) => setTvaRate(e.target.value)} className="form-control mt-1 !w-28" />
              </label>
            )}
            <Totals ht={quote.totalHt} tvaRate={quote.tvaRate} tva={quote.totalTva} ttc={quote.totalTtc} currency={quote.currency} />
          </div>
        </section>

        <section className="surface-card p-5">
          <SectionTitle>Conditions</SectionTitle>
          {editable ? (
            <div className="grid gap-4 sm:grid-cols-[1fr_180px]">
              <Field label="Conditions imprimées sur le devis">
                <textarea value={conditions} onChange={(e) => setConditions(e.target.value)} rows={4} maxLength={5000} className="form-control" />
              </Field>
              <Field label="Validité (jours)" hint="Comptée à partir de l'envoi">
                <input type="number" min={1} max={365} value={validity} onChange={(e) => setValidity(Math.min(365, Math.max(1, Number(e.target.value) || 1)))} className="form-control" />
              </Field>
            </div>
          ) : (
            <p className="whitespace-pre-line text-sm text-slate-600">{quote.conditions || 'Aucune condition particulière.'}</p>
          )}
        </section>

        {canWrite && (
          <section className="surface-card flex flex-wrap items-center gap-3 p-5">
            {isDraft && (
              <>
                <button type="button" className="btn-secondary" disabled={!dirty || busy !== null} onClick={() => void save()}>
                  {busy === 'save' ? 'Enregistrement…' : 'Enregistrer le brouillon'}
                </button>
                <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void send()}>
                  {busy === 'send' ? 'Envoi…' : 'Envoyer au client'}
                </button>
                {!quote.clientEmail && <span className="text-xs text-amber-700">La fiche client n’a pas d’e-mail : le devis sera marqué envoyé sans e-mail.</span>}
              </>
            )}
            {quote.status === 'SENT' && (
              <>
                <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => void send()}>
                  {busy === 'send' ? 'Envoi…' : 'Renvoyer au client'}
                </button>
                <span className="text-sm text-slate-600">Réponse du client reçue par téléphone, e-mail ou courrier ?</span>
                <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void decide('ACCEPT')}>
                  {busy === 'ACCEPT' ? '…' : 'Enregistrer l’accord'}
                </button>
                <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => setRefuseOpen(true)}>Enregistrer un refus</button>
              </>
            )}
            {quote.status === 'ACCEPTED' && (scheduling ? (
              <>
                <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void saveSchedule()}>
                  {busy === 'schedule' ? 'Enregistrement…' : 'Enregistrer la programmation'}
                </button>
                <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => { apply(quote); setScheduling(false); }}>Abandonner</button>
              </>
            ) : quote.lines.some((l) => l.channel) && (
              <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => setScheduling(true)}>Programmer la diffusion</button>
            ))}
            {quote.status === 'ACCEPTED' && !scheduling && (quote.invoice ? (
              <Link to={`/factures/${quote.invoice.id}`} className="btn-primary">Voir la facture {quote.invoice.reference}</Link>
            ) : (
              <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void invoice()}>
                {busy === 'invoice' ? 'Émission…' : 'Émettre la facture'}
              </button>
            ))}
            {quote.projectId && ['REFUSED', 'EXPIRED', 'CANCELLED'].includes(quote.status) && (
              <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void newVersion()}>
                {busy === 'version' ? 'Génération…' : 'Préparer une nouvelle version'}
              </button>
            )}
            {isAdmin && quote.status === 'ACCEPTED' && !quote.invoice && !scheduling && (
              <button type="button" className="ml-auto text-sm font-semibold text-red-600 hover:underline" disabled={busy !== null}
                onClick={() => { setReason(''); setCancelOpen(true); }}>
                Annuler la commande
              </button>
            )}
            {!['ACCEPTED', 'REPLACED', 'CANCELLED'].includes(quote.status) && (
              <button type="button" className="ml-auto text-sm font-semibold text-red-600 hover:underline" disabled={busy !== null} onClick={() => void remove()}>
                Supprimer le devis
              </button>
            )}
            {quote.status === 'CANCELLED' && <span className="text-sm text-slate-500">Commande annulée : ses places sont libérées.</span>}
            {quote.status === 'REPLACED' && <span className="text-sm text-slate-500">Ce devis a été remplacé par une version plus récente.</span>}
          </section>
        )}
      </main>

      {fullMessage && (
        <ForceSendDialog message={fullMessage} onClose={() => setFullMessage(null)} />
      )}

      {cancelOpen && (
        <Modal title="Annuler la commande" description="Les places réservées seront libérées. Si une facture existe, elle s’annule d’abord par un avoir." onClose={() => setCancelOpen(false)}>
          {error && <div className="mb-3"><Alert>{error}</Alert></div>}
          <Field label="Motif (obligatoire)">
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={500} className="form-control" />
          </Field>
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => setCancelOpen(false)}>Retour</button>
            <button type="button" className="btn-primary" disabled={busy !== null || reason.trim().length < 3} onClick={() => void cancelOrder()}>Annuler la commande</button>
          </div>
        </Modal>
      )}

      {refuseOpen && (
        <Modal title="Refus du client" description="Vous pourrez modifier le devis puis le renvoyer, ou préparer une nouvelle version." onClose={() => setRefuseOpen(false)}>
          <Field label="Motif (facultatif)">
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={1000} className="form-control" placeholder="Budget, tarif, calendrier…" />
          </Field>
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => setRefuseOpen(false)}>Annuler</button>
            <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void decide('REFUSE')}>Confirmer le refus</button>
          </div>
        </Modal>
      )}
    </AppShell>
  );
}
