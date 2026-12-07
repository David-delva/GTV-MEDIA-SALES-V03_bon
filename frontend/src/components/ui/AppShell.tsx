import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuthStore } from '../../store/authStore';
import { useSimulatorStore } from '../../store/simulatorStore';
import { PasswordDialog } from '../account/PasswordDialog';
import { AccessSharingDialog } from '../account/AccessSharingDialog';

export function GtvLogo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2 sm:gap-3">
      <div className="gtv-mark" aria-hidden="true">
        {Array.from({ length: 9 }).map((_, i) => <span key={i} />)}
      </div>
      {!compact && (
        <div className="leading-tight">
          <div className="text-[13px] font-bold tracking-tight text-slate-900 sm:text-[15px]">GTV Media Sales</div>
          <div className="mt-0.5 hidden text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400 sm:block">
            Gabon Télévisions
          </div>
        </div>
      )}
    </div>
  );
}

const ROLE_LABELS: Record<string, string> = { ADMIN: 'Administrateur', COMMERCIAL: 'Commercial', DG: 'Directeur général · lecture seule' };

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

  const handleLogout = async () => {
    const { isDirty, lines } = useSimulatorStore.getState();
    if (isDirty && lines.length > 0 && !window.confirm('Des modifications du plan média ne sont pas enregistrées. Se déconnecter quand même ?')) {
      return;
    }
    useSimulatorStore.getState().reset(); // pas de plan d'un autre compte après reconnexion
    await logout();
  };
  // Le DG voit les mêmes écrans que l'équipe commerciale, mais ne peut rien y modifier.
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
  ];
  const isActive = (path: string) => location.pathname.startsWith(path);

  return (
    <div className="gtv-shell">
      <header className="gtv-topbar sticky top-0 z-40 flex h-auto min-h-[68px] flex-wrap items-center gap-y-1 px-4 py-2 sm:h-[68px] sm:flex-nowrap sm:px-5 sm:py-0 lg:px-8">
        <Link to="/tableau-de-bord" aria-label="Tableau de bord" className="shrink-0">
          <GtvLogo />
        </Link>

        <nav className="order-3 flex h-9 w-full items-center gap-0.5 overflow-x-auto sm:order-none sm:ml-3 sm:h-full sm:w-auto sm:min-w-0 2xl:ml-6" aria-label="Navigation principale">
          {links.filter(([, , visible]) => visible).map(([path, label]) => (
            <Link
              key={path}
              to={path}
              className={`relative flex h-full shrink-0 items-center px-2 text-[13px] font-semibold 2xl:px-2.5 2xl:text-sm transition-colors ${
                isActive(path) ? 'text-[#0055B8]' : 'text-slate-500 hover:text-slate-900'
              }`}
            >
              {label}
              {isActive(path) && <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-[#0055B8]" />}
            </Link>
          ))}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-2 sm:pl-2 sm:gap-3">
          <div className="hidden whitespace-nowrap text-right 2xl:block">
            <div className="text-sm font-semibold text-slate-800">{user?.name ?? 'Utilisateur'}</div>
            <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">{ROLE_LABELS[user?.role ?? ''] ?? user?.role}</div>
          </div>
          <div className="relative">
            <button
              type="button"
              onClick={() => setMenuOpen((open) => !open)}
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              title="Mon compte"
              aria-label="Mon compte"
              className="grid h-9 w-9 place-items-center rounded-full bg-[#eef3fb] text-xs font-bold text-[#0055B8] transition hover:ring-2 hover:ring-[#0055B8]/20"
            >
              {(user?.name ?? 'U').charAt(0).toUpperCase()}
            </button>
            {menuOpen && (
              <>
                <div className="fixed inset-0 z-40" onClick={() => setMenuOpen(false)} aria-hidden="true" />
                <div role="menu" className="absolute right-0 top-11 z-50 w-64 rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
                  <div className="border-b border-slate-100 px-4 py-2">
                    <div className="truncate text-sm font-semibold text-slate-800">{user?.name}</div>
                    <div className="truncate text-xs text-slate-500">{user?.email}</div>
                    <div className="mt-0.5 text-[11px] font-bold uppercase tracking-wide text-slate-400">{ROLE_LABELS[user?.role ?? ''] ?? user?.role}</div>
                  </div>
                  <button type="button" role="menuitem" className="block w-full px-4 py-2 text-left text-sm font-semibold text-slate-700 hover:bg-slate-50"
                    onClick={() => { setMenuOpen(false); setPasswordOpen(true); }}>
                    Changer mon mot de passe
                  </button>
                  {user?.role === 'COMMERCIAL' && (
                    <button type="button" role="menuitem" className="block w-full px-4 py-2 text-left text-sm font-semibold text-slate-700 hover:bg-slate-50"
                      onClick={() => { setMenuOpen(false); setSharingOpen(true); }}>
                      Partager mon accès
                    </button>
                  )}
                </div>
              </>
            )}
          </div>
          <button
            type="button"
            onClick={() => void handleLogout()}
            className="ml-1 rounded-lg border border-slate-200 px-2.5 py-2 text-xs font-semibold text-slate-600 transition hover:border-slate-300 hover:bg-slate-50 sm:px-3"
          >
            Quitter
          </button>
        </div>
      </header>

      {(title || eyebrow) && (
        <div className="border-b border-slate-200/80 bg-white/70 px-5 py-5 lg:px-8">
          {eyebrow && <div className="mb-1 text-[11px] font-bold uppercase tracking-[0.16em] text-[#009A44]">{eyebrow}</div>}
          {title && <h1 className="break-words text-xl font-bold tracking-tight text-slate-900">{title}</h1>}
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
    <div className="gtv-shell min-h-screen">
      <header className="gtv-topbar flex h-[68px] items-center px-3 sm:px-5 lg:px-10">
        <Link to="/" aria-label="Accueil GTV Media Sales">
          <GtvLogo />
        </Link>
        <nav className="ml-auto flex items-center gap-3 sm:gap-6" aria-label="Navigation visiteurs">
          <Link to="/campagne" className="hidden text-sm font-semibold text-slate-600 transition hover:text-[#0055B8] sm:inline">
            Préparer ma campagne
          </Link>
          <Link to="/espace-client" className="text-sm font-semibold text-slate-600 transition hover:text-[#0055B8]">
            Espace client
          </Link>
          <Link
            to="/login"
            className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-bold text-slate-600 transition hover:border-slate-300 hover:bg-slate-50 sm:px-4 sm:text-sm"
          >
            Espace commercial
          </Link>
        </nav>
      </header>
      {children}
      <footer className="border-t border-slate-200 bg-white px-5 py-5 text-center text-xs text-slate-400">
        GTV Media Sales · Gabon Télévisions · Les simulations et demandes sont indicatives et sans engagement.
        <span className="mx-2" aria-hidden="true">·</span>
        <a className="font-semibold text-[#0055B8] hover:underline" href="/images/credits.html">
          Crédits photos
        </a>
      </footer>
    </div>
  );
}
