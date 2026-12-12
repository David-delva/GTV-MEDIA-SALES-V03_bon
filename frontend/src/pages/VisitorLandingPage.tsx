import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { VisitorShell } from '../components/ui/AppShell';
import { visitorApi, type VisitorCatalogDto, type VisitorCatalogLine } from '../services/api';
import { catalogChannelName, catalogDaypartName, catalogProductName } from '../utils/catalogDisplay';
import { mediaImageForFormat } from '../utils/mediaAssets';

import { fcfa } from '../utils/salesFormat';

const STEPS = [
  {
    number: '01',
    title: 'Découvrez et choisissez les formats',
    body: 'Parcourez les catégories et sélectionnez les options qui vous intéressent.',
  },
  {
    number: '02',
    title: 'Décrivez votre campagne',
    body: 'Précisez votre objectif, votre audience, votre période et votre budget si vous les connaissez.',
  },
  {
    number: '03',
    title: 'Laissez vos coordonnées',
    body: 'Indiquez votre organisation, votre nom, votre e-mail et votre téléphone pour que GTV puisse vous répondre.',
  },
  {
    number: '04',
    title: 'Vérifiez et transmettez votre demande',
    body: 'Consultez le récapitulatif puis envoyez votre demande à l’équipe GTV, sans créer de compte.',
  },
  {
    number: '05',
    title: 'Activez votre espace client',
    body: 'Dès la prise en charge par un commercial, vous recevez une invitation pour suivre devis, factures et paiements.',
  },
];

const CATEGORY_LABELS: Record<string, string> = {
  SPOT: 'Spots publicitaires',
  PARRAINAGE: 'Parrainage',
  HABILLAGE: 'Habillage antenne',
  AUTRE: 'Autres formats',
};

const CATEGORY_ORDER = ['SPOT', 'PARRAINAGE', 'HABILLAGE', 'AUTRE'];

export function VisitorLandingPage() {
  const [catalog, setCatalog] = useState<VisitorCatalogDto | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState(false);

  useEffect(() => {
    let active = true;
    visitorApi.catalog()
      .then(({ data }) => { if (active) setCatalog(data); })
      .catch(() => { if (active) setCatalogError(true); })
      .finally(() => { if (active) setCatalogLoading(false); });
    return () => { active = false; };
  }, []);

  // Une carte par format : chacune porte le visuel choisi dans l'Administration.
  const offers = useMemo(() => {
    const groups = (catalog?.lines ?? []).reduce<Record<string, VisitorCatalogLine[]>>((result, line) => {
      (result[line.formatId] ??= []).push(line);
      return result;
    }, {});

    return Object.values(groups)
      .sort(([left], [right]) => CATEGORY_ORDER.indexOf(left.category) - CATEGORY_ORDER.indexOf(right.category))
      .map((lines) => {
        const [first] = lines;
        const label = catalogProductName(first.formatLabel);
        return {
          formatId: first.formatId,
          label,
          categoryLabel: CATEGORY_LABELS[first.category] ?? first.category,
          image: mediaImageForFormat({ ...first, formatLabel: label }),
          durationSec: first.durationSec,
          optionCount: lines.length,
          startingPrice: Math.min(...lines.map((line) => line.grossPrice)),
          currency: first.currency,
          channels: [...new Set(lines.map((line) => catalogChannelName(line.channel)))],
          dayparts: [...new Set(lines.map((line) => catalogDaypartName(line.daypart)))],
        };
      });
  }, [catalog]);

  const [category, setCategory] = useState('Tous');
  const categories = useMemo(() => ['Tous', ...new Set(offers.map((o) => o.categoryLabel))], [offers]);
  const visibleOffers = category === 'Tous' ? offers : offers.filter((o) => o.categoryLabel === category);

  return (
    <VisitorShell>
      <main>
        <section className="relative overflow-hidden bg-navy text-white">
          {/* Siège de Gabon Télévisions, en fond : voile navy plus dense côté texte pour la lisibilité */}
          <img
            src="/images/Gabon-TV.jpg"
            alt=""
            aria-hidden="true"
            className="hero-photo absolute inset-0 h-full w-full object-cover object-[70%_40%]"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-navy/90 via-navy/60 to-navy/15" aria-hidden="true" />
          <div className="gtv-tricolor-bar absolute inset-x-0 bottom-0 !h-[2px] opacity-80" aria-hidden="true" />
          <div className="relative mx-auto grid max-w-6xl gap-10 px-5 py-14 sm:py-20 lg:grid-cols-[1.08fr_0.92fr] lg:items-center lg:px-8 lg:py-24">
            <div className="max-w-2xl">
              <p className="mb-4 text-xs font-semibold uppercase tracking-[0.08em] text-gtv-yellow">
                Gabon Télévisions · Espace annonceurs
              </p>
              <h1 className="text-4xl font-semibold leading-[1.08] tracking-tight sm:text-5xl">
                Choisissez vos espaces publicitaires sur les chaînes GTV.
              </h1>
              <p className="mt-5 max-w-xl text-base leading-7 text-white/80">
                Parcourez les formats, comparez les tarifs indicatifs et composez votre sélection. L’équipe commerciale de Gabon Télévisions vous accompagne jusqu’au devis adapté à votre campagne.
              </p>
              <div className="mt-8 flex flex-col gap-3 sm:flex-row">
                <Link
                  to="/campagne"
                  className="inline-flex h-12 items-center justify-center rounded-lg bg-gtv-yellow px-6 text-sm font-semibold text-navy transition hover:brightness-95"
                >
                  Découvrir les offres
                </Link>
                <a
                  href="#nos-formats"
                  className="inline-flex h-12 items-center justify-center rounded-lg border border-white/25 px-6 text-sm font-semibold text-white transition hover:bg-white/10"
                >
                  Voir les formats
                </a>
                <Link
                  to="/espace-client/connexion"
                  className="inline-flex h-12 items-center justify-center rounded-lg border border-gtv-yellow/60 px-6 text-sm font-semibold text-gtv-yellow transition hover:bg-white/10"
                >
                  Espace client
                </Link>
              </div>
              <p className="mt-4 text-xs text-white/60">
                Demande de devis non contractuelle · Espace client ouvert dès la prise en charge par GTV
              </p>
            </div>

            <div className="relative mx-auto w-full max-w-md">
              <div className="rounded-2xl border border-white/15 bg-white p-5 text-slate-900 shadow-xl sm:p-7">
                <div className="relative mb-5 h-40 overflow-hidden rounded-xl sm:h-48">
                  <img
                    src="/images/login_page.jpg"
                    alt="Studio de production audiovisuelle GTV."
                    className="h-full w-full object-cover"
                  />
                  <div className="absolute inset-0 bg-gradient-to-t from-navy/70 to-transparent" />
                  <span className="absolute bottom-3 left-3 rounded-full bg-navy/75 px-3 py-1 text-2xs font-medium text-white">
                    Image d’illustration · production en direct
                  </span>
                </div>
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-2xs font-semibold uppercase tracking-[0.08em] text-gtv-green">Votre espace annonceur</p>
                    <h2 className="mt-2 text-xl font-semibold text-slate-900">Une démarche simple, accompagnée</h2>
                  </div>
                  <div className="gtv-mark shrink-0" aria-hidden="true">
                    {Array.from({ length: 9 }).map((_, i) => <span key={i} />)}
                  </div>
                </div>
                <div className="mt-6 space-y-3">
                  {STEPS.map((step) => (
                    <div key={step.number} className="flex gap-4 rounded-xl border border-slate-200 bg-ink-50 p-4">
                      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-brand-50 text-2xs font-semibold text-brand-600">{step.number}</span>
                      <div>
                        <p className="text-sm font-semibold text-slate-800">{step.title}</p>
                        <p className="mt-1 text-xs leading-5 text-slate-500">{step.body}</p>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="mt-5 rounded-xl border border-gtv-blue-light/20 bg-gtv-blue-light/10 px-4 py-3">
                  <p className="text-2xs font-semibold uppercase tracking-wide text-brand-600">
                    Catalogue publicitaire
                  </p>
                  {catalogLoading ? (
                    <p className="mt-1 text-sm text-slate-500">Chargement des formats disponibles…</p>
                  ) : catalogError ? (
                    <p className="mt-1 text-sm text-slate-600">Le catalogue pourra être consulté dans le parcours campagne.</p>
                  ) : catalog?.rateCard ? (
                    <p className="mt-1 text-sm text-slate-700">
                      {catalog.lines.length} option{catalog.lines.length > 1 ? 's' : ''} actuellement renseignée{catalog.lines.length > 1 ? 's' : ''}.
                    </p>
                  ) : (
                    <p className="mt-1 text-sm text-slate-600">Les formats seront présentés par l’équipe GTV.</p>
                  )}
                  {catalog?.rateCard?.name.includes('DEMO_FICTIF') && (
                    <p className="mt-2 text-2xs font-semibold text-amber-800">Catalogue de démonstration · données fictives</p>
                  )}
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="nos-formats" className="mx-auto max-w-6xl scroll-mt-20 px-5 py-16 lg:px-8 lg:py-20">
          <div className="mb-10 grid gap-6 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
            <div className="max-w-2xl">
              <p className="flex items-center gap-3 text-xs font-medium uppercase tracking-[0.08em] text-success-600">
                <span className="h-px w-8 bg-gtv-green" aria-hidden="true" />
                Boutique publicitaire GTV
              </p>
              <h2 className="mt-3 text-3xl font-semibold leading-tight tracking-tight text-slate-900 sm:text-[2.25rem]">
                Trouvez le bon format pour votre marque.
              </h2>
              <p className="mt-3 max-w-xl text-[15px] leading-7 text-slate-600">
                Comparez les offres du catalogue et ajoutez vos préférées à une demande de devis, sans paiement en ligne.
              </p>
            </div>
            <Link to="/campagne" className="btn-primary group !min-h-[44px] !px-5 self-start md:self-end">
              Composer ma sélection
              <svg viewBox="0 0 16 16" className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M3 8h10M9 4l4 4-4 4" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </Link>
          </div>

          {catalogError ? (
            <div className="flex items-start gap-3 rounded-lg border border-warning-200 bg-warning-50 p-5 text-sm leading-6 text-warning-900">
              <svg viewBox="0 0 20 20" className="mt-0.5 h-4 w-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="2"><path d="M10 3L18 17H2L10 3z" strokeLinejoin="round" /><path d="M10 9v3M10 14.5v.5" strokeLinecap="round" /></svg>
              Le catalogue est momentanément indisponible. Vous pourrez tout de même transmettre votre brief à l’équipe GTV.
            </div>
          ) : catalogLoading ? (
            <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3" aria-hidden="true">
              {[1, 2, 3].map((item) => (
                <div key={item} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                  <span className="skeleton h-44 !rounded-none" />
                  <div className="space-y-3 p-5"><span className="skeleton h-4 w-2/3" /><span className="skeleton h-3 w-full" /><span className="skeleton h-3 w-1/2" /></div>
                </div>
              ))}
            </div>
          ) : offers.length === 0 ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-sm leading-6 text-slate-600">
              Aucun format n’est publié dans le catalogue pour le moment. Envoyez votre brief ; un commercial GTV pourra vous présenter les options disponibles.
            </div>
          ) : (
            <>
              {catalog?.rateCard?.name.includes('DEMO_FICTIF') && (
                <div className="mb-5 rounded-lg border border-warning-200 bg-warning-50 px-4 py-3 text-xs leading-5 text-warning-900">
                  Aperçu de démonstration : tarifs et données d’audience fictifs, à ne pas utiliser comme grille commerciale réelle.
                </div>
              )}

              {categories.length > 2 && (
                <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
                  <div className="segmented" role="group" aria-label="Filtrer par catégorie">
                    {categories.map((c) => (
                      <button key={c} type="button" aria-pressed={category === c} onClick={() => setCategory(c)}>{c}</button>
                    ))}
                  </div>
                  <p className="text-xs text-slate-500">
                    <span className="font-mono text-slate-800">{visibleOffers.length}</span> format{visibleOffers.length > 1 ? 's' : ''} · tarifs indicatifs
                  </p>
                </div>
              )}

              <div key={category} className="stagger grid gap-5 md:grid-cols-2 lg:grid-cols-3">
                {visibleOffers.map((offer) => (
                  <article key={offer.formatId} className="group relative flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-slate-300 hover:shadow-lg">
                    <div className="relative aspect-[16/10] overflow-hidden bg-navy">
                      <img
                        src={offer.image.src}
                        alt={offer.image.alt}
                        loading="lazy"
                        className="h-full w-full object-cover transition-transform duration-700 ease-out-soft group-hover:scale-[1.04]"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-navy/70 via-navy/10 to-transparent" aria-hidden="true" />
                      <span className="absolute left-3 top-3 rounded-md bg-white/95 px-2 py-1 text-2xs font-semibold text-navy shadow-sm">
                        {offer.categoryLabel}
                      </span>
                      {offer.durationSec ? (
                        <span className="absolute right-3 top-3 rounded-md bg-navy/80 px-2 py-1 font-mono text-2xs font-medium text-white">
                          {offer.durationSec} s
                        </span>
                      ) : null}
                      <span className="absolute bottom-3 left-4 text-2xs font-medium text-white/85">
                        {offer.optionCount} option{offer.optionCount > 1 ? 's' : ''} de diffusion
                      </span>
                    </div>

                    <div className="flex flex-1 flex-col p-5">
                      <h3 className="text-lg font-semibold leading-snug text-slate-900">{offer.label}</h3>

                      <dl className="mt-4 flex-1 space-y-2.5 text-sm">
                        <div className="flex gap-3">
                          <dt className="w-16 shrink-0 text-xs text-slate-500">Chaînes</dt>
                          <dd className="flex flex-wrap gap-1.5">
                            {offer.channels.map((c) => <span key={c} className="rounded border border-slate-200 bg-slate-50 px-1.5 py-px text-xs text-slate-700">{c}</span>)}
                          </dd>
                        </div>
                        <div className="flex gap-3">
                          <dt className="w-16 shrink-0 text-xs text-slate-500">Périodes</dt>
                          <dd className="text-xs leading-5 text-slate-700">{offer.dayparts.join(' · ')}</dd>
                        </div>
                      </dl>

                      <div className="mt-5 flex items-end justify-between gap-3 border-t border-slate-100 pt-4">
                        <div>
                          <p className="text-2xs text-slate-500">À partir de</p>
                          <p className="font-mono text-lg font-semibold tracking-tight text-navy">{fcfa(offer.startingPrice, offer.currency)}</p>
                          <p className="text-2xs text-slate-500">par diffusion</p>
                        </div>
                        <Link
                          to="/campagne"
                          className="inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm font-medium text-brand-600 transition-colors after:absolute after:inset-0 hover:text-brand-800"
                          aria-label={`Découvrir le format ${offer.label}`}
                        >
                          Découvrir
                          <svg viewBox="0 0 16 16" className="h-3.5 w-3.5 transition-transform duration-200 group-hover:translate-x-1" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M3 8h10M9 4l4 4-4 4" strokeLinecap="round" strokeLinejoin="round" /></svg>
                        </Link>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </>
          )}
        </section>

        <section id="comment-ca-marche" className="border-y border-slate-200 bg-ink-50">
          <div className="mx-auto max-w-6xl px-5 py-14 lg:px-8 lg:py-16">
            <div className="mb-8 max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.08em] text-gtv-green">Votre parcours</p>
              <h2 className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">De la découverte à votre espace client.</h2>
              <p className="mt-3 text-sm leading-6 text-slate-500">
                Vous choisissez les formats; l’équipe GTV examine votre brief et confirme les disponibilités et les conditions.
              </p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {STEPS.map((step) => (
                <article key={step.number} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                  <span className="grid h-9 w-9 place-items-center rounded-xl bg-brand-50 text-xs font-semibold text-brand-600">{step.number}</span>
                  <h3 className="mt-4 text-base font-semibold text-slate-800">{step.title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-500">{step.body}</p>
                </article>
              ))}
            </div>
            <div className="mt-8 flex flex-col gap-4 rounded-2xl border border-gtv-blue-light/20 bg-gtv-blue-light/10 p-5 sm:flex-row sm:items-center sm:justify-between sm:px-6">
              <div>
                <p className="font-semibold text-gtv-blue-dark">Prêt à préparer votre campagne ?</p>
                <p className="mt-1 text-sm leading-5 text-gtv-blue-dark/75">Aucun compte requis. Votre demande ne vaut pas réservation ni commande ferme.</p>
              </div>
              <div className="flex shrink-0 flex-col gap-2 sm:flex-row sm:items-center">
                <Link to="/espace-client/connexion?next=%2Fcampagne" className="inline-flex h-11 items-center justify-center rounded-lg border border-brand-600/30 px-5 text-sm font-semibold text-brand-600 transition hover:bg-white">
                  Déjà client ? Se connecter
                </Link>
                <Link to="/campagne" className="inline-flex h-11 items-center justify-center rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white transition hover:bg-brand-800">
                  Commencer
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>
    </VisitorShell>
  );
}
