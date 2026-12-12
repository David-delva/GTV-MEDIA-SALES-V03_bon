import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ScoreBadge } from '../components/ui/ScoreBadge';
import { VisitorShell } from '../components/ui/AppShell';
import { confirmAction } from '../components/ui/ConfirmDialog';
import { Fcfa, PhoneInput } from '../components/ui/FormInputs';
import { fullNameError, phoneError } from '../utils/validation';
import { fcfa } from '../utils/salesFormat';
import { ApiError, visitorApi } from '../services/api';
import { portalApi } from '../services/salesApi';
import type { PortalMeDto } from '../services/salesApi';
import { clearDraft, loadDraft, saveDraft } from '../utils/campaignDraft';
import { catalogChannelName, catalogDaypartName, catalogProductName } from '../utils/catalogDisplay';
import { CATEGORY_LABELS, CATEGORY_ORDER, OBJECTIVES } from '../utils/campaignOptions';
import { needsPeriod } from '../utils/slots';
import { AdBreakSelect } from '../components/sales/AdBreakSelect';
import { mediaImageForFormat } from '../utils/mediaAssets';
import type {
  ScoredOptionDto,
  VisitorCatalogDto,
  VisitorCatalogLine,
  VisitorRequestPayload,
} from '../services/api';
import type { Daypart } from '../types';

type BriefState = {
  objective: string;
  targetSegment: string;
  budgetHT: string;
  periodStart: string;
  periodEnd: string;
  sectorCode: string;
};

type ContactState = {
  companyName: string;
  fullName: string;
  email: string;
  phone: string;
  city: string;
  consentMarketing: boolean;
};

const EMPTY_BRIEF: BriefState = {
  objective: '',
  targetSegment: '',
  budgetHT: '',
  periodStart: '',
  periodEnd: '',
  sectorCode: '',
};

const EMPTY_CONTACT: ContactState = {
  companyName: '',
  fullName: '',
  email: '',
  phone: '',
  city: '',
  consentMarketing: false,
};

const optionKey = (line: Pick<VisitorCatalogLine, 'formatId' | 'daypart' | 'channel'>) =>
  `${line.formatId}|${line.daypart}|${line.channel}`;

export function VisitorCampaignPage() {
  const navigate = useNavigate();
  const [draft] = useState(loadDraft);
  const [catalog, setCatalog] = useState<VisitorCatalogDto | null>(null);
  const [brief, setBrief] = useState<BriefState>(draft?.brief ?? EMPTY_BRIEF);
  const [contact, setContact] = useState<ContactState>(EMPTY_CONTACT);
  const [message, setMessage] = useState(draft?.message ?? '');
  const [selected, setSelected] = useState<Record<string, number>>(draft?.quantities ?? {});
  const [screens, setScreens] = useState<Record<string, string>>(draft?.breaks ?? {});
  // Personne connectée à l'espace client : la demande part depuis son compte (pas de coordonnées).
  const [member, setMember] = useState<PortalMeDto | null>(null);
  const [activeCategory, setActiveCategory] = useState('TOUT');
  const [productSearch, setProductSearch] = useState('');
  const [scores, setScores] = useState<ScoredOptionDto[]>([]);
  const [step, setStep] = useState(1);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [scoring, setScoring] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [slotFull, setSlotFull] = useState(false);
  const [catalogWarning, setCatalogWarning] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    visitorApi.catalog()
      .then(({ data }) => { if (active) setCatalog(data); })
      .catch(() => {
        if (active) setCatalogWarning('Les offres ne sont pas accessibles pour le moment. Vous pouvez poursuivre votre brief sans sélection de format.');
      })
      .finally(() => { if (active) setLoadingCatalog(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    portalApi.me()
      .then(({ data }) => { if (active && !data.preview && data.user) setMember(data); })
      .catch(() => { /* pas de session : parcours visiteur */ });
    return () => { active = false; };
  }, []);

  // Brouillon conservé dans l'onglet : rechargement et aller-retour par la connexion sans perte.
  useEffect(() => {
    saveDraft({ quantities: selected, breaks: screens, brief, message });
  }, [selected, screens, brief, message]);

  const steps = member ? ['Découvrir', 'Brief', 'Récapitulatif'] : ['Découvrir', 'Brief', 'Coordonnées', 'Récapitulatif'];
  const stepIndex = member && step === 4 ? 3 : step;

  const selectedLines = useMemo(() => {
    if (!catalog) return [];
    return catalog.lines.flatMap((line) => {
      const quantity = selected[optionKey(line)];
      return quantity ? [{ line, quantity }] : [];
    });
  }, [catalog, selected]);

  const linesByCategory = useMemo(() => {
    return (catalog?.lines ?? []).reduce<Record<string, VisitorCatalogLine[]>>((groups, line) => {
      (groups[line.category] ??= []).push(line);
      return groups;
    }, {});
  }, [catalog]);

  const visibleLines = useMemo(() => {
    const search = productSearch.trim().toLocaleLowerCase('fr');
    return (catalog?.lines ?? [])
      .filter((line) => {
        const matchesCategory = activeCategory === 'TOUT' || line.category === activeCategory;
        const searchableText = [
          catalogProductName(line.formatLabel),
          catalogChannelName(line.channel),
          catalogDaypartName(line.daypart),
        ].join(' ').toLocaleLowerCase('fr');
        return matchesCategory && (!search || searchableText.includes(search));
      })
      .sort((left, right) =>
        CATEGORY_ORDER.indexOf(left.category) - CATEGORY_ORDER.indexOf(right.category)
        || left.grossPrice - right.grossPrice
      );
  }, [activeCategory, catalog, productSearch]);

  const dated = needsPeriod(catalog, selectedLines.map(({ line }) => line));
  const missingPeriod = dated && (!brief.periodStart || !brief.periodEnd);
  const indicativeTotal = selectedLines.reduce(
    (sum, item) => sum + Math.round(item.line.grossPrice * 100) * item.quantity / 100,
    0
  );
  const scoreByKey = new Map(
    scores.map((item) => [optionKey(item.option), item.scoring])
  );

  const runScoring = async () => {
    setError(null);
    if (!catalog?.rateCard || selectedLines.length === 0) {
      setStep(4);
      return;
    }
    setScoring(true);
    try {
      const result = await visitorApi.score(
        catalog.rateCard.id,
        brief.targetSegment || null,
        selectedLines.map(({ line }) => ({
          formatId: line.formatId,
          daypart: line.daypart as Daypart,
          channel: line.channel,
        }))
      );
      setScores(result.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Le classement est momentanément indisponible.');
    } finally {
      setScoring(false);
      setStep(4);
    }
  };

  const updateQuantity = (line: VisitorCatalogLine, value: string) => {
    const quantity = Number(value);
    const key = optionKey(line);
    setScores([]);
    setError(null);
    setSelected((current) => {
      if (!Number.isInteger(quantity) || quantity <= 0) {
        const next = { ...current };
        delete next[key];
        return next;
      }
      return { ...current, [key]: Math.min(quantity, 100_000) };
    });
  };

  const removeLine = async (line: VisitorCatalogLine) => {
    if (await confirmAction({
      message: `Voulez-vous vraiment retirer « ${catalogProductName(line.formatLabel)} » de votre panier ?`,
      confirmLabel: 'Retirer',
    })) updateQuantity(line, '0');
  };

  const submitContact = (event: React.FormEvent) => {
    event.preventDefault();
    const invalid = fullNameError(contact.fullName) ?? phoneError(contact.phone);
    if (invalid) {
      setError(invalid);
      return;
    }
    void runScoring();
  };

  const submitRequest = async () => {
    setSlotFull(false);
    if (missingPeriod) {
      setError('Indiquez les dates de début et de fin souhaitées : les places des créneaux choisis sont limitées.');
      setStep(2);
      return;
    }
    if (!brief.objective) {
      setError('Choisissez l’objectif de votre campagne.');
      setStep(2);
      return;
    }
    if (!member && (!contact.companyName.trim() || !contact.fullName.trim() || !contact.email.trim())) {
      setError('Renseignez votre organisation, votre nom et votre adresse e-mail.');
      setStep(3);
      return;
    }
    setSubmitting(true);
    setError(null);
    const payload: VisitorRequestPayload = {
      rateCardId: selectedLines.length ? catalog?.rateCard?.id ?? null : null,
      brief: {
        objective: brief.objective,
        targetSegment: brief.targetSegment || null,
        budgetHT: brief.budgetHT ? Number(brief.budgetHT) : null,
        periodStart: brief.periodStart || null,
        periodEnd: brief.periodEnd || null,
        sectorCode: brief.sectorCode.trim() || null,
      },
      contact: {
        companyName: contact.companyName.trim(),
        fullName: contact.fullName.trim(),
        email: contact.email.trim(),
        phone: contact.phone.trim() || null,
        city: contact.city.trim() || null,
        consentMarketing: contact.consentMarketing,
      },
      selections: selectedLines.map(({ line, quantity }) => ({
        formatId: line.formatId,
        daypart: line.daypart,
        channel: line.channel,
        quantity,
        ...(screens[optionKey(line)] ? { adBreakId: screens[optionKey(line)] } : {}),
      })),
      message: message.trim() || null,
    };

    try {
      if (member) {
        const { contact: _ignored, ...portalPayload } = payload;
        const { data } = await portalApi.createRequest(portalPayload);
        clearDraft();
        navigate('/espace-client?tab=demandes', {
          replace: true,
          state: { notice: `Votre demande ${data.reference} a été envoyée à GTV : suivez-la ici.` },
        });
        return;
      }
      const { data } = await visitorApi.submit(payload);
      clearDraft();
      navigate(`/demande/${encodeURIComponent(data.trackingToken)}`, {
        replace: true,
        state: { reference: data.reference },
      });
    } catch (err) {
      if (member && err instanceof ApiError && err.status === 401) {
        // Session expirée pendant le parcours : on bascule en visiteur, la sélection est conservée.
        setMember(null);
        setError('Votre session de l’espace client a expiré : reconnectez-vous, ou renseignez vos coordonnées pour envoyer sans compte.');
        setStep(3);
        return;
      }
      setSlotFull(err instanceof ApiError && err.code === 'SLOT_FULL');
      setError(err instanceof Error ? err.message : 'La demande n’a pas pu être envoyée.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <VisitorShell>
      <main className="mx-auto max-w-5xl px-5 py-8 lg:px-8">
        <Link to="/" className="text-xs font-semibold text-slate-400 transition hover:text-brand-600">
          ← Accueil
        </Link>
        <section className="relative mt-5 overflow-hidden rounded-xl bg-navy px-6 py-7 text-white shadow-md sm:px-9 sm:py-9">
          <div className="relative max-w-3xl">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-gtv-yellow">Gabon Télévisions · Espace annonceurs</p>
            <h1 className="mt-3 text-3xl font-semibold leading-tight tracking-tight sm:text-4xl">
              Construisons votre prochaine campagne.
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-white/80 sm:text-base">
              {member
                ? 'Composez votre sélection et partagez votre brief : votre commercial GTV vous répond par un devis, que vous retrouverez dans votre espace client.'
                : 'Découvrez les formats proposés dans notre catalogue, composez une première sélection et partagez votre brief. Un commercial GTV reviendra vers vous pour confirmer les options et préparer un devis, puis vous ouvrira votre espace client pour le suivre.'}
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-2 text-xs font-semibold">
              {member ? (
                <span className="inline-flex items-center gap-2 rounded-full border border-gtv-green/40 bg-gtv-green/20 px-3 py-1.5">
                  <span className="h-2 w-2 rounded-full bg-gtv-green" aria-hidden="true" />
                  Connecté · {member.user?.fullName.split(' ')[0] || member.user?.email} — {member.client.name}
                </span>
              ) : (
                <span className="rounded-full border border-white/15 bg-white/10 px-3 py-1.5">Sans compte</span>
              )}
              <span className="rounded-full border border-white/15 bg-white/10 px-3 py-1.5">Tarifs indicatifs</span>
              <span className="rounded-full border border-white/15 bg-white/10 px-3 py-1.5">Demande sans engagement</span>
              {!member && (
                <Link to="/espace-client/connexion?next=%2Fcampagne" className="ml-1 text-gtv-yellow underline-offset-4 hover:underline">
                  Déjà client ? Se connecter →
                </Link>
              )}
            </div>
            {member && (
              <p className="mt-3 text-xs text-white/70">
                Votre demande sera envoyée au nom de {member.client.name} et apparaîtra dans « Demandes » de votre espace client.
              </p>
            )}
          </div>
        </section>

        <div className="mt-6" aria-label={`Étape ${stepIndex} sur ${steps.length}`}>
          <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-400">
            <span>Votre parcours annonceur</span>
            <span>Étape {stepIndex} sur {steps.length}</span>
          </div>
          <div className={`grid gap-2 ${steps.length === 3 ? 'grid-cols-3' : 'grid-cols-4'}`}>
            {steps.map((label, index) => (
              <div key={label}>
                <div className={`h-1.5 rounded-full ${index + 1 <= stepIndex ? 'bg-brand-600' : 'bg-slate-200'}`} />
                <p className={`mt-2 hidden text-2xs font-semibold sm:block ${index + 1 === stepIndex ? 'text-brand-600' : 'text-slate-400'}`}>
                  {label}
                </p>
              </div>
            ))}
          </div>
        </div>

        {error && (
          <div role="alert" className="mt-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {error}
            {slotFull && step === 4 && (
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" className="btn-secondary !py-1.5 text-xs" onClick={() => { setError(null); setStep(2); }}>Changer les dates</button>
                <button type="button" className="btn-secondary !py-1.5 text-xs" onClick={() => { setError(null); setStep(1); }}>Changer les offres</button>
              </div>
            )}
          </div>
        )}

        {step === 2 && (
          <section className="surface-card mt-6 p-5 sm:p-7">
            <SectionHeading number="02" title="Parlez-nous de votre campagne" description="Indiquez votre objectif et les informations que vous connaissez. Les champs facultatifs peuvent rester vides." />

            {loadingCatalog ? (
              <LoadingMessage text="Chargement des offres et segments disponibles…" />
            ) : (
              <div className="mt-6 grid gap-5 sm:grid-cols-2">
                <Field label="Objectif de campagne" required>
                  <select
                    className="form-control"
                    value={brief.objective}
                    onChange={(event) => setBrief({ ...brief, objective: event.target.value })}
                    required
                  >
                    <option value="">Choisir un objectif</option>
                    {OBJECTIVES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                  </select>
                </Field>
                <Field label="Audience recherchée" optional>
                  <select
                    className="form-control"
                    value={brief.targetSegment}
                    onChange={(event) => setBrief({ ...brief, targetSegment: event.target.value })}
                  >
                    <option value="">Je ne sais pas / non communiqué</option>
                    {(catalog?.segments ?? []).map((segment) => <option key={segment} value={segment}>{segment}</option>)}
                  </select>
                </Field>
                <Field label="Budget indicatif" optional>
                  <Fcfa>
                    <input
                      className="form-control !pr-14"
                      type="number"
                      min="1"
                      value={brief.budgetHT}
                      onChange={(event) => setBrief({ ...brief, budgetHT: event.target.value })}
                      placeholder="Non communiqué"
                    />
                  </Fcfa>
                </Field>
                <Field label="Secteur d’activité" optional>
                  <input
                    className="form-control"
                    data-kind="letters"
                    value={brief.sectorCode}
                    onChange={(event) => setBrief({ ...brief, sectorCode: event.target.value })}
                    placeholder="Votre secteur"
                    maxLength={50}
                  />
                </Field>
                <Field label="Début souhaité" required={dated} optional={!dated}>
                  <input className="form-control" type="date" required={dated} value={brief.periodStart} onChange={(event) => setBrief({ ...brief, periodStart: event.target.value })} />
                </Field>
                <Field label="Fin souhaitée" required={dated} optional={!dated}>
                  <input className="form-control" type="date" required={dated} min={brief.periodStart || undefined} value={brief.periodEnd} onChange={(event) => setBrief({ ...brief, periodEnd: event.target.value })} />
                </Field>
              </div>
            )}

            {!loadingCatalog && selectedLines.length > 0 && (
              <div className="mt-5 grid gap-3 sm:grid-cols-2">
                {selectedLines.map(({ line, quantity }) => (
                  <div key={optionKey(line)} className="empty:hidden">
                    <AdBreakSelect channel={line.channel} daypart={line.daypart} formatId={line.formatId} quantity={quantity}
                      start={brief.periodStart} end={brief.periodEnd} value={screens[optionKey(line)] ?? ''}
                      title={`${catalogProductName(line.formatLabel)} · ${catalogChannelName(line.channel)} · ${catalogDaypartName(line.daypart)}`}
                      className="rounded-xl border border-slate-200 p-3"
                      onChange={(id) => setScreens((current) => ({ ...current, [optionKey(line)]: id }))} />
                  </div>
                ))}
              </div>
            )}

            {!loadingCatalog && catalog?.rateCard && (
              <p className="mt-5 text-xs text-slate-400">
                Grille tarifaire consultée : {catalog.rateCard.name} · valide depuis le {formatDate(catalog.rateCard.validFrom)}
              </p>
            )}
            {catalogWarning && (
              <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800">
                {catalogWarning}
              </p>
            )}

            <div className="mt-7 flex flex-col-reverse justify-between gap-3 sm:flex-row">
              <button
                type="button"
                onClick={() => setStep(1)}
                className="h-11 rounded-lg border border-slate-200 px-5 text-sm font-semibold text-slate-600 transition hover:bg-slate-50"
              >
                Retour aux formats
              </button>
              <button
                type="button"
                disabled={loadingCatalog || !brief.objective || missingPeriod || scoring}
                onClick={() => { setError(null); if (member) void runScoring(); else setStep(3); }}
                className="h-11 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white transition hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {member ? (scoring ? 'Analyse de votre sélection…' : 'Voir le récapitulatif') : 'Continuer vers mes coordonnées'}
              </button>
            </div>
          </section>
        )}

        {step === 1 && (
          <section className="mt-6">
            <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.08em] text-gtv-green">Boutique publicitaire</p>
                <h2 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">Choisissez vos espaces média</h2>
                <p className="mt-2 text-sm text-slate-500">Comparez les formats, les périodes et les tarifs avant de composer votre demande.</p>
              </div>
              {catalog?.rateCard?.name.includes('DEMO_FICTIF') && (
                <span className="inline-flex w-fit items-center gap-2 rounded-full border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800">
                  <span className="h-2 w-2 rounded-full bg-amber-500" />
                  Boutique démo · tarifs fictifs
                </span>
              )}
            </div>

            {loadingCatalog ? (
              <div className="surface-card min-w-0 p-5 sm:p-7">
                <SectionHeading number="01" title="Offres disponibles" description="Chargement du catalogue publicitaire…" />
                <LoadingMessage text="Chargement des formats disponibles…" />
              </div>
            ) : !catalog?.rateCard || catalog.lines.length === 0 ? (
              <div className="surface-card p-5 sm:p-7">
                <SectionHeading number="01" title="Offres disponibles" description="Vous pouvez transmettre votre brief même sans choisir de format." />
                <div className="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-800">
                  La grille tarifaire n’est pas disponible pour le moment. L’équipe GTV pourra vous présenter les options adaptées à votre projet.
                </div>
                <button type="button" onClick={() => setStep(2)} className="mt-5 h-11 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white transition hover:bg-brand-800">
                  Continuer sans sélection
                </button>
              </div>
            ) : (
              <div className="grid min-w-0 grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
                <div className="surface-card min-w-0 p-5 sm:p-7">
                  <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
                    <p className="text-sm text-slate-500">
                      <span className="font-semibold text-slate-800">{catalog.lines.length} offres</span>
                      {' · '}Grille valide depuis le {formatDate(catalog.rateCard.validFrom)}
                    </p>
                    <label className="relative w-full sm:w-64">
                      <span className="sr-only">Rechercher un format</span>
                      <input
                        type="search"
                        value={productSearch}
                        onChange={(event) => setProductSearch(event.target.value)}
                        placeholder="Rechercher un format…"
                        className="form-control !min-h-[40px] pl-9 text-sm"
                      />
                      <span className="pointer-events-none absolute left-3 top-2.5 text-slate-400" aria-hidden="true">⌕</span>
                    </label>
                  </div>

                  <nav aria-label="Catégories de formats" className="mb-6 flex gap-2 overflow-x-auto pb-1">
                    {[['TOUT', 'Tout'], ...Object.entries(linesByCategory)
                      .sort(([left], [right]) => CATEGORY_ORDER.indexOf(left) - CATEGORY_ORDER.indexOf(right))
                      .map(([category]) => [category, CATEGORY_LABELS[category] ?? category])]
                      .map(([category, label]) => (
                        <button
                          key={category}
                          type="button"
                          aria-pressed={activeCategory === category}
                          onClick={() => setActiveCategory(category)}
                          className={`shrink-0 rounded-full px-4 py-2 text-xs font-semibold transition ${activeCategory === category ? 'bg-brand-600 text-white shadow-sm' : 'border border-slate-200 bg-white text-slate-600 hover:border-brand-600/30 hover:text-brand-600'}`}
                        >
                          {label}
                        </button>
                      ))}
                  </nav>

                  {visibleLines.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-5 py-10 text-center">
                      <p className="font-semibold text-slate-700">Aucune offre ne correspond à votre recherche.</p>
                      <button type="button" onClick={() => { setProductSearch(''); setActiveCategory('TOUT'); }} className="mt-2 text-sm font-semibold text-brand-600">
                        Effacer les filtres
                      </button>
                    </div>
                  ) : (
                    <div className="grid gap-4 sm:grid-cols-2">
                      {visibleLines.map((line) => {
                        const key = optionKey(line);
                        const quantity = selected[key] ?? 0;
                        const formatImage = mediaImageForFormat(line);
                        return (
                          <article key={key} className={`group overflow-hidden rounded-2xl border bg-white transition ${quantity ? 'border-brand-600/40 shadow-lg' : 'border-slate-200 shadow-sm hover:border-slate-300 hover:shadow-md'}`}>
                            <div className="relative flex h-28 items-end justify-between overflow-hidden bg-navy p-4 text-white">
                              <img src={formatImage.src} alt="" aria-hidden="true" loading="lazy" className="absolute inset-0 h-full w-full object-cover transition duration-500 group-hover:scale-[1.03]" />
                              <div className="absolute inset-0 bg-navy/55" />
                              <span className="relative z-10 rounded-full bg-navy/70 px-2.5 py-1 text-2xs font-semibold uppercase tracking-wider">
                                {CATEGORY_LABELS[line.category] ?? line.category}
                              </span>
                              <span className="relative z-10 text-xs font-semibold text-white/75">GTV · MEDIA</span>
                            </div>
                            <div className="p-4">
                              <div className="flex min-h-[72px] items-start justify-between gap-3">
                                <div>
                                  <h3 className="font-semibold leading-5 text-slate-900">{catalogProductName(line.formatLabel)}</h3>
                                  <p className="mt-1.5 text-xs leading-5 text-slate-500">
                                    {catalogChannelName(line.channel)} · {catalogDaypartName(line.daypart)}
                                    {line.durationSec ? ` · ${line.durationSec} s` : ''}
                                  </p>
                                </div>
                                {quantity > 0 && <span className="shrink-0 rounded-full bg-emerald-50 px-2 py-1 text-2xs font-semibold text-emerald-700">Dans le panier</span>}
                              </div>
                              <div className="mt-3 flex items-end justify-between gap-2 border-t border-slate-100 pt-3">
                                <div>
                                  <p className="text-2xs font-semibold uppercase tracking-wide text-slate-400">Tarif indicatif</p>
                                  <p className="mt-0.5 text-lg font-semibold tracking-tight text-brand-600">{formatMoney(line.grossPrice, line.currency)}</p>
                                  <p className="text-2xs text-slate-400">par diffusion</p>
                                </div>
                                <button
                                  type="button"
                                  aria-pressed={quantity > 0}
                                  onClick={() => { if (quantity) void removeLine(line); else updateQuantity(line, '1'); }}
                                  className={`min-h-10 rounded-lg px-3 text-xs font-semibold transition ${quantity ? 'border border-slate-200 bg-white text-slate-600 hover:border-red-200 hover:text-red-600' : 'bg-brand-600 text-white hover:bg-brand-800'}`}
                                >
                                  {quantity ? 'Retirer' : 'Ajouter au panier'}
                                </button>
                              </div>
                              {quantity > 0 && (
                                <label className="mt-3 flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-600">
                                  Nombre de diffusions
                                  <input
                                    type="number"
                                    min="1"
                                    max="100000"
                                    value={quantity}
                                    onChange={(event) => { if (Number(event.target.value) >= 1) updateQuantity(line, event.target.value); }}
                                    className="form-control !min-h-[34px] !w-20 !py-1 text-right"
                                    aria-label={`Nombre de diffusions pour ${catalogProductName(line.formatLabel)}`}
                                  />
                                </label>
                              )}
                            </div>
                          </article>
                        );
                      })}
                    </div>
                  )}
                  <p className="mt-5 text-xs leading-5 text-slate-400">
                    Les tarifs affichés sont indicatifs. La sélection constitue une demande de devis, pas une réservation; GTV confirmera les disponibilités et les conditions.
                  </p>
                </div>

                <aside className="surface-card min-w-0 p-5 lg:sticky lg:top-4" aria-label="Votre panier de sélection">
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.08em] text-gtv-green">Votre sélection</p>
                      <h3 className="mt-1 text-lg font-semibold text-slate-900">Panier de devis</h3>
                    </div>
                    <span className="grid h-10 w-10 place-items-center rounded-xl bg-brand-50 text-sm font-semibold text-brand-600">{selectedLines.length}</span>
                  </div>

                  {selectedLines.length === 0 ? (
                    <div className="mt-5 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center">
                      <p className="text-sm font-semibold text-slate-700">Votre panier est vide</p>
                      <p className="mt-1 text-xs leading-5 text-slate-500">Ajoutez les formats qui vous intéressent pour préparer votre devis.</p>
                    </div>
                  ) : (
                    <>
                      <div className="mt-4 max-h-72 space-y-3 overflow-y-auto">
                        {selectedLines.map(({ line, quantity }) => (
                          <div key={optionKey(line)} className="flex items-start justify-between gap-3 border-b border-slate-100 pb-3">
                            <div className="min-w-0">
                              <p className="truncate text-sm font-semibold text-slate-800">{catalogProductName(line.formatLabel)}</p>
                              <p className="mt-1 text-xs text-slate-500">{quantity} × {formatMoney(line.grossPrice, line.currency)}</p>
                            </div>
                            <button type="button" onClick={() => void removeLine(line)} className="shrink-0 text-xs font-semibold text-slate-400 hover:text-red-600" aria-label={`Retirer ${catalogProductName(line.formatLabel)} du panier`}>
                              Retirer
                            </button>
                          </div>
                        ))}
                      </div>
                      <div className="mt-4 flex items-end justify-between border-t border-slate-100 pt-4">
                        <span className="text-sm font-semibold text-slate-600">Total indicatif</span>
                        <span className="text-lg font-semibold text-slate-900">{formatMoney(indicativeTotal, selectedLines[0].line.currency)}</span>
                      </div>
                    </>
                  )}

                  <button
                    type="button"
                    disabled={loadingCatalog}
                    onClick={() => setStep(2)}
                    className="mt-5 flex min-h-12 w-full items-center justify-center gap-2 rounded-lg bg-brand-600 px-4 text-sm font-semibold text-white transition hover:bg-brand-800 disabled:cursor-wait disabled:opacity-50"
                  >
                    Continuer vers mon brief <span aria-hidden="true">→</span>
                  </button>
                  <p className="mt-3 text-center text-2xs leading-5 text-slate-400">Devis sans engagement · aucun paiement en ligne</p>
                </aside>
              </div>
            )}
          </section>
        )}

        {step === 3 && (
          <form onSubmit={submitContact} className="surface-card mt-6 p-5 sm:p-7">
            <SectionHeading number="03" title="Vos coordonnées" description="Un commercial GTV utilisera ces informations pour répondre à votre demande." />
            <div className="mt-6 grid gap-5 sm:grid-cols-2">
              <Field label="Organisation" required>
                <input className="form-control" required maxLength={200} value={contact.companyName} onChange={(event) => setContact({ ...contact, companyName: event.target.value })} autoComplete="organization" />
              </Field>
              <Field label="Nom complet" required>
                <input className="form-control" required data-kind="fullname" minLength={8} maxLength={150} value={contact.fullName} onChange={(event) => setContact({ ...contact, fullName: event.target.value })} autoComplete="name" placeholder="8 caractères minimum" />
              </Field>
              <Field label="Adresse e-mail" required>
                <input autoCapitalize="none" autoCorrect="off" spellCheck={false} className="form-control" type="email" required maxLength={150} value={contact.email} onChange={(event) => setContact({ ...contact, email: event.target.value })} autoComplete="email" />
              </Field>
              <Field label="Téléphone" optional>
                <PhoneInput value={contact.phone} onChange={(phone) => setContact((current) => ({ ...current, phone }))} />
              </Field>
              <Field label="Ville" optional>
                <input className="form-control" data-kind="letters" maxLength={100} value={contact.city} onChange={(event) => setContact({ ...contact, city: event.target.value })} autoComplete="address-level2" />
              </Field>
            </div>

            <div className="mt-5">
              <Field label="Précisions sur votre besoin" optional>
                <textarea
                  className="form-control min-h-28 resize-y"
                  maxLength={2000}
                  value={message}
                  onChange={(event) => setMessage(event.target.value)}
                  placeholder="Décrivez brièvement votre campagne ou vos questions."
                  rows={4}
                />
              </Field>
            </div>

            <label className="mt-5 flex cursor-pointer items-start gap-3 text-xs leading-5 text-slate-500">
              <input
                type="checkbox"
                checked={contact.consentMarketing}
                onChange={(event) => setContact({ ...contact, consentMarketing: event.target.checked })}
                className="mt-0.5 h-4 w-4 accent-brand-600"
              />
              <span>J’accepte de recevoir des informations et actualités commerciales de Gabon Télévisions. Cette autorisation est facultative.</span>
            </label>

            <div className="mt-7 flex flex-col-reverse justify-between gap-3 sm:flex-row">
              <button type="button" onClick={() => setStep(2)} className="h-11 rounded-lg border border-slate-200 px-5 text-sm font-semibold text-slate-600 hover:bg-slate-50">
                Retour au brief
              </button>
              <button type="submit" disabled={scoring} className="h-11 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white transition hover:bg-brand-800 disabled:cursor-wait disabled:opacity-60">
                {scoring ? 'Analyse de votre sélection…' : 'Voir le récapitulatif'}
              </button>
            </div>
          </form>
        )}

        {step === 4 && (
          <section className="surface-card mt-6 p-5 sm:p-7">
            <SectionHeading
              number={member ? '03' : '04'}
              title="Récapitulatif de votre demande"
              description="Vérifiez toutes les informations avant de transmettre votre demande."
            />

            <RecapBlock title="Votre campagne" onEdit={() => setStep(2)} rows={[
              ['Objectif', OBJECTIVES.find(([value]) => value === brief.objective)?.[1] ?? ''],
              ['Audience recherchée', brief.targetSegment],
              ['Budget indicatif', brief.budgetHT ? fcfa(Number(brief.budgetHT)) : ''],
              ['Secteur d’activité', brief.sectorCode],
              ['Début souhaité', brief.periodStart ? formatDate(brief.periodStart) : ''],
              ['Fin souhaitée', brief.periodEnd ? formatDate(brief.periodEnd) : ''],
            ]} />

            {Object.values(screens).some(Boolean) && (
              <p className="mt-3 text-xs text-slate-600">
                Heure de passage choisie pour {selectedLines.filter(({ line }) => screens[optionKey(line)]).length} offre(s) — horaire indicatif, modifiable dans « Votre campagne ».
              </p>
            )}

            {member ? (
              <div className="mt-6 rounded-xl border border-gtv-green/30 bg-gtv-green/5 p-4">
                <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Envoyée depuis votre espace client</h3>
                <dl className="mt-3 grid gap-3 sm:grid-cols-2">
                  <div><dt className="text-2xs font-semibold text-slate-400">Entreprise</dt><dd className="text-sm font-semibold text-slate-800">{member.client.name}</dd></div>
                  <div><dt className="text-2xs font-semibold text-slate-400">Demandeur</dt><dd className="break-words text-sm font-semibold text-slate-800">{member.user?.fullName || member.user?.email}</dd></div>
                </dl>
                <label className="mt-4 block text-xs font-semibold text-slate-600">
                  <span className="mb-2 flex items-center gap-2">Précisions sur votre besoin <span className="font-normal text-slate-400">Facultatif</span></span>
                  <textarea className="form-control min-h-24 resize-y" maxLength={2000} value={message} rows={3}
                    onChange={(event) => setMessage(event.target.value)} placeholder="Décrivez brièvement votre campagne ou vos questions." />
                </label>
              </div>
            ) : (
              <RecapBlock title="Vos coordonnées" onEdit={() => setStep(3)} rows={[
                ['Organisation', contact.companyName],
                ['Nom complet', contact.fullName],
                ['Adresse e-mail', contact.email],
                ['Téléphone', contact.phone],
                ['Ville', contact.city],
                ['Précisions sur votre besoin', message],
                ['Informations commerciales', contact.consentMarketing ? 'Acceptées' : 'Non acceptées'],
              ]} />
            )}

            <div className="mt-6 flex items-center justify-between gap-3">
              <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Votre sélection</h3>
              <button type="button" onClick={() => setStep(1)} className="text-xs font-semibold text-brand-600 hover:underline">Modifier</button>
            </div>
            {selectedLines.length === 0 ? (
              <div className="mt-3 rounded-xl border border-gtv-blue-light/20 bg-gtv-blue-light/10 p-4 text-sm leading-6 text-gtv-blue-dark">
                Vous n’avez sélectionné aucun format. Vous pouvez tout de même envoyer votre brief; un commercial GTV pourra vous orienter.
              </div>
            ) : (
              <div className="mt-3 space-y-3">
                {selectedLines.map(({ line, quantity }) => {
                  const score = scoreByKey.get(optionKey(line));
                  const lineTotal = Math.round(line.grossPrice * 100) * quantity / 100;
                  return (
                    <article key={optionKey(line)} className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:flex-row sm:items-center">
                      <div className="min-w-0 flex-1">
                        <h4 className="font-semibold text-slate-800">{catalogProductName(line.formatLabel)}</h4>
                        <p className="mt-1 text-xs text-slate-500">
                          {catalogChannelName(line.channel)} · {catalogDaypartName(line.daypart)}
                          {line.durationSec ? ` · ${line.durationSec} s` : ''}
                          {' · '}{quantity} passage{quantity > 1 ? 's' : ''}
                        </p>
                      </div>
                      <div className="flex items-center justify-between gap-4 sm:justify-end">
                        <div className="text-right">
                          <p className="text-sm font-semibold text-slate-800">{formatMoney(lineTotal, line.currency)}</p>
                          <p className="text-2xs text-slate-400">{formatMoney(line.grossPrice, line.currency)} / passage</p>
                        </div>
                        <div className="text-right">
                          <span className="block text-2xs font-semibold uppercase tracking-wide text-slate-400">Score indicatif</span>
                          <ScoreBadge scoring={score ?? null} />
                        </div>
                      </div>
                    </article>
                  );
                })}
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-slate-50 px-4 py-3">
                  <span className="text-sm font-semibold text-slate-600">
                    Total brut indicatif · {selectedLines.length} option{selectedLines.length > 1 ? 's' : ''}
                  </span>
                  <span className="text-base font-semibold text-slate-900">
                    {formatMoney(indicativeTotal, selectedLines[0].line.currency)}
                  </span>
                </div>
              </div>
            )}

            <div className="mt-5 rounded-lg border border-amber-100 bg-amber-50 px-4 py-3 text-xs leading-5 text-amber-900">
              Le classement et le montant sont indicatifs. La transmission de cette demande n’engage ni vous ni GTV à réserver ou diffuser un espace publicitaire.
            </div>

            <div className="mt-7 flex flex-col-reverse justify-between gap-3 sm:flex-row">
              <button type="button" onClick={() => setStep(member ? 2 : 3)} className="h-11 rounded-lg border border-slate-200 px-5 text-sm font-semibold text-slate-600 hover:bg-slate-50">
                {member ? 'Retour au brief' : 'Retour aux coordonnées'}
              </button>
              <button type="button" disabled={submitting} onClick={() => void submitRequest()} className="h-11 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white transition hover:bg-brand-800 disabled:cursor-wait disabled:opacity-60">
                {submitting ? 'Envoi en cours…' : member ? `Envoyer au nom de ${member.client.name}` : 'Envoyer ma demande de devis'}
              </button>
            </div>
          </section>
        )}
      </main>
    </VisitorShell>
  );
}

function SectionHeading({ number, title, description }: { number: string; title: string; description: string }) {
  return (
    <div className="flex gap-4">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brand-50 text-xs font-semibold text-brand-600">{number}</span>
      <div>
        <h2 className="text-lg font-semibold text-slate-800">{title}</h2>
        <p className="mt-1 text-sm leading-5 text-slate-500">{description}</p>
      </div>
    </div>
  );
}

function Field({ label, required, optional, children }: {
  label: string;
  required?: boolean;
  optional?: boolean;
  children: React.ReactNode;
}) {
  return (
    <label className="block text-xs font-semibold text-slate-600">
      <span className="mb-2 flex items-center gap-2">
        {label}
        {required && <span className="text-red-500">*</span>}
        {optional && <span className="font-normal text-slate-400">Facultatif</span>}
      </span>
      {children}
    </label>
  );
}

function RecapBlock({ title, rows, onEdit }: { title: string; rows: [string, string][]; onEdit: () => void }) {
  return (
    <div className="mt-6 rounded-xl border border-slate-200 p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h3>
        <button type="button" onClick={onEdit} className="text-xs font-semibold text-brand-600 hover:underline">Modifier</button>
      </div>
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        {rows.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-2xs font-semibold text-slate-400">{label}</dt>
            <dd className="whitespace-pre-wrap break-words text-sm font-semibold text-slate-800">{value.trim() || 'Non communiqué'}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function LoadingMessage({ text }: { text: string }) {
  return <div className="mt-6 rounded-xl bg-slate-50 px-4 py-6 text-sm text-slate-500">{text}</div>;
}

function formatMoney(value: number, currency: string) {
  return fcfa(value, currency);
}

function formatDate(value: string) {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('fr-FR', { day: '2-digit', month: 'long', year: 'numeric' }).format(date);
}
