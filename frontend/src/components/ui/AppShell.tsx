import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuthStore } from '../../store/authStore';
import { useSimulatorStore } from '../../store/simulatorStore';
import { PasswordDialog } from '../account/PasswordDialog';
import { AccessSharingDialog } from '../account/AccessSharingDialog';

export function GtvLogo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <img
        src="/images/Logo_GabonTV.png"
        alt="GTV"
        className="h-8 w-auto object-contain"
        aria-hidden={compact}
      />
      {!compact && (
        <div className="leading-tight">
          <div className="text-[14px] font-bold tracking-tight text-slate-900">GTV Media Sales</div>
          <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400 hidden sm:block">
            Gabon Télévisions
          </div>
        </div>
      )}
    </div>
  );
}

const ROLE_LABELS: Record<string, string> = {
  ADMIN: 'Administrateur',
  COMMERCIAL: 'Commercial',
  DG: 'Directeur général',
};

export function AppShell({
  children,
  title,
  eyebrow,
}: {
  children: React.ReactNode;
  title?: string;
  eyebrow?: string;
}) {
  const location = useLocation();
  const { user, logout } = useAuthStore();
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [sharingOpen, setSharingOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const handleLogout = async () => {
    const { isDirty, lines } = useSimulatorStore.getState();
    if (isDirty && lines.length > 0 && !window.confirm('Des modifications du plan média ne sont pas enregistrées. Se déconnecter quand même ?')) return;
    useSimulatorStore.getState().reset();
    await logout();
  };

  const reader = user?.role === 'COMMERCIAL' || user?.role === 'ADMIN' || user?.role === 'DG';
  const links: Array<[string, string, boolean]> = [
    ['/tableau-de-bord', 'Tableau de bord', true],
    ['/demandes-visiteurs', 'Demandes', reader],
    ['/devis', 'Devis', true],
    ['/projects', 'Commandes', true],
    ['/disponibilites', 'Disponibilités', true],
    ['/conducteur', 'Conducteur', true],
    ['/factures', 'Factures', true],
    ['/clients', 'Clients', true],
    ['/messages', 'Messages', reader],
    ['/corbeille', 'Corbeille', reader],
    ['/admin', 'Administration', user?.role === 'ADMIN'],
  ].filter(([, , visible]) => visible) as Array<[string, string, boolean]>;

  const isActive = (path: string) => location.pathname.startsWith(path);

  return (
    <div className="gtv-shell">
      {/* Barre tricolore */}
      <div className="gtv-tricolor-bar" />

      {/* Topbar */}
      <header className="gtv-topbar">
        <div className="mx-auto flex h-14 max-w-screen-2xl items-center gap-3 px-4 sm:px-6 lg:px-8">
          {/* Logo */}
          <Link to="/tableau-de-bord" aria-label="Tableau de bord" className="shrink-0 mr-2">
            <GtvLogo />
          </Link>

          {/* Nav desktop */}
          <nav
            className="hidden h-14 items-center gap-0.5 overflow-x-auto xl:flex"
            aria-label="Navigation principale"
          >
            {links.map(([path, label]) => (
              <Link
                key={path}
                to={path}
                className={`relative flex h-full shrink-0 items-center px-2.5 text-[13px] font-semibold transition-colors 2xl:px-3 ${
                  isActive(path)
                    ? 'text-[#0055B8]'
                    : 'text-slate-500 hover:text-slate-800'
                }`}
              >
                {label}
                {isActive(path) && (
                  <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-[#0055B8]" />
                )}
              </Link>
            ))}
          </nav>

          {/* Spacer */}
          <div className="flex-1" />

          {/* Actions */}
          <div className="flex items-center gap-2">
            {/* Nom utilisateur (desktop) */}
            <div className="hidden text-right xl:block">
              <div className="text-[13px] font-semibold text-slate-800 leading-tight">{user?.name ?? 'Utilisateur'}</div>
              <div className="text-[10px] font-medium uppercase tracking-wide text-slate-400">{ROLE_LABELS[user?.role ?? ''] ?? user?.role}</div>
            </div>

            {/* Avatar + menu */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setMenuOpen((o) => !o)}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                aria-label="Mon compte"
                className="grid h-8 w-8 place-items-center rounded-full bg-[#eef3fb] text-xs font-bold text-[#0055B8] ring-1 ring-[#c8d4e8] transition hover:ring-[#0055B8]/40"
              >
                {(user?.name ?? 'U').charAt(0).toUpperCase()}
              </button>
              {menuOpen && (
                <>
                  <div className="fixed inset-0 z-40" onClick={() => setMenuOpen(false)} aria-hidden="true" />
                  <div role="menu" className="absolute right-0 top-10 z-50 w-60 rounded-xl border border-slate-200 bg-white py-1 shadow-xl animate-fade-in">
                    <div className="border-b border-slate-100 px-4 py-2.5">
                      <div className="truncate text-sm font-semibold text-slate-800">{user?.name}</div>
                      <div className="truncate text-xs text-slate-500">{user?.email}</div>
                      <div className="mt-0.5 text-[10px] font-bold uppercase tracking-wide text-slate-400">{ROLE_LABELS[user?.role ?? ''] ?? user?.role}</div>
                    </div>
                    <button type="button" role="menuitem"
                      className="block w-full px-4 py-2 text-left text-sm text-slate-700 hover:bg-slate-50"
                      onClick={() => { setMenuOpen(false); setPasswordOpen(true); }}>
                      Changer mon mot de passe
                    </button>
                    {user?.role === 'COMMERCIAL' && (
                      <button type="button" role="menuitem"
                        className="block w-full px-4 py-2 text-left text-sm text-slate-700 hover:bg-slate-50"
                        onClick={() => { setMenuOpen(false); setSharingOpen(true); }}>
                        Partager mon accès
                      </button>
                    )}
                    <div className="border-t border-slate-100 mt-1 pt-1">
                      <button type="button" role="menuitem"
                        className="block w-full px-4 py-2 text-left text-sm font-semibold text-red-600 hover:bg-red-50"
                        onClick={() => { setMenuOpen(false); void handleLogout(); }}>
                        Se déconnecter
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>

            {/* Hamburger mobile */}
            <button
              type="button"
              onClick={() => setMobileNavOpen((o) => !o)}
              aria-label={mobileNavOpen ? 'Fermer le menu' : 'Ouvrir le menu'}
              aria-expanded={mobileNavOpen}
              className="grid h-8 w-8 place-items-center rounded-lg border border-slate-200 text-slate-600 transition hover:bg-slate-50 xl:hidden"
            >
              {mobileNavOpen ? (
                <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M3 3l10 10M13 3L3 13" />
                </svg>
              ) : (
                <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M2 4h12M2 8h12M2 12h12" />
                </svg>
              )}
            </button>
          </div>
        </div>

        {/* Nav mobile */}
        {mobileNavOpen && (
          <nav
            className="border-t border-slate-100 bg-white px-4 pb-3 pt-2 xl:hidden animate-fade-in"
            aria-label="Navigation mobile"
          >
            <div className="grid grid-cols-2 gap-1 sm:grid-cols-3">
              {links.map(([path, label]) => (
                <Link
                  key={path}
                  to={path}
                  onClick={() => setMobileNavOpen(false)}
                  className={`rounded-lg px-3 py-2 text-sm font-semibold transition ${
                    isActive(path)
                      ? 'bg-[#eef3fb] text-[#0055B8]'
                      : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                  }`}
                >
                  {label}
                </Link>
              ))}
            </div>
          </nav>
        )}
      </header>

      {/* Page banner */}
      {(title || eyebrow) && (
        <div className="gtv-page-banner">
          <div className="mx-auto max-w-screen-2xl px-4 sm:px-6 lg:px-8">
            {eyebrow && (
              <p className="mb-0.5 text-[11px] font-bold uppercase tracking-[0.16em] text-[#009A44]">{eyebrow}</p>
            )}
            {title && (
              <h1 className="text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">{title}</h1>
            )}
          </div>
        </div>
      )}

      {children}
      {passwordOpen && <PasswordDialog onClose={() => setPasswordOpen(false)} />}
      {sharingOpen && <AccessSharingDialog onClose={() => setSharingOpen(false)} />}
    </div>
  );
}

export function VisitorShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="gtv-shell">
      <div className="gtv-tricolor-bar" />
      <header className="gtv-topbar">
        <div className="mx-auto flex h-14 max-w-screen-xl items-center px-4 sm:px-6 lg:px-10">
          <Link to="/" aria-label="Accueil GTV Media Sales">
            <GtvLogo />
          </Link>
          <nav className="ml-auto flex items-center gap-2 sm:gap-5" aria-label="Navigation visiteurs">
            <Link to="/campagne" className="hidden text-sm font-semibold text-slate-600 transition hover:text-[#0055B8] sm:inline">
              Préparer ma campagne
            </Link>
            <Link to="/espace-client" className="text-sm font-semibold text-slate-600 transition hover:text-[#0055B8]">
              Espace client
            </Link>
            <Link
              to="/login"
              className="rounded-lg bg-[#0055B8] px-3 py-1.5 text-xs font-bold text-white transition hover:bg-[#00338D] sm:px-4 sm:text-sm"
            >
              Espace commercial
            </Link>
          </nav>
        </div>
      </header>
      <div className="flex-1">{children}</div>
      <footer className="border-t border-slate-200 bg-white px-5 py-4 text-center text-xs text-slate-400">
        GTV Media Sales · Gabon Télévisions · Les simulations et demandes sont indicatives et sans engagement.
        <span className="mx-2" aria-hidden="true">·</span>
        <a className="font-semibold text-[#0055B8] hover:underline" href="/images/credits.html">Crédits photos</a>
      </footer>
    </div>
  );
}
