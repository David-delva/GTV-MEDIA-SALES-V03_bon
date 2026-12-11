import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuthStore } from '../../store/authStore';
import { useSimulatorStore } from '../../store/simulatorStore';
import { PasswordDialog } from '../account/PasswordDialog';
import { AccessSharingDialog } from '../account/AccessSharingDialog';
import { NotificationBell } from '../notifications/NotificationCenter';

export function GtvLogo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <img
        src="/images/Logo_GabonTV.png"
        alt="GTV"
        className="h-8 w-auto object-contain drop-shadow-sm"
        aria-hidden={compact}
      />
      {!compact && (
        <div className="leading-tight">
          <div className="text-sm font-semibold tracking-tight text-white">GTV Media Sales</div>
          <div className="text-2xs font-medium text-white/50 hidden sm:block">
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

const ROLE_COLORS: Record<string, string> = {
  ADMIN: 'text-danger-300',
  COMMERCIAL: 'text-brand-300',
  DG: 'text-gtv-yellow',
};

/* ── Nav icons ─────────────────────────────────────────────────────────── */
const NAV_ICONS: Record<string, React.ReactNode> = {
  '/tableau-de-bord': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <rect x="1" y="1" width="6" height="6" rx="1.5"/><rect x="9" y="1" width="6" height="6" rx="1.5"/>
      <rect x="1" y="9" width="6" height="6" rx="1.5"/><rect x="9" y="9" width="6" height="6" rx="1.5"/>
    </svg>
  ),
  '/demandes-visiteurs': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M2 3h12v8H2z" rx="1"/><path d="M5 11v2l3-2h6"/>
    </svg>
  ),
  '/devis': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M3 1.5h7l3 3v10H3z"/><path d="M10 1.5V4.5H13"/><path d="M5.5 8h5M5.5 10.5h3"/>
    </svg>
  ),
  '/projects': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <rect x="1" y="3" width="14" height="10" rx="1.5"/><path d="M5 3V1.5M11 3V1.5M1 6.5h14"/>
    </svg>
  ),
  '/disponibilites': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <circle cx="8" cy="8" r="6.5"/><path d="M8 4.5V8l2.5 2.5"/>
    </svg>
  ),
  '/conducteur': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M2 4h12M2 8h8M2 12h5"/><circle cx="12" cy="11" r="2.5"/>
    </svg>
  ),
  '/factures': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M2 1.5h12v13l-2-1.5-2 1.5-2-1.5-2 1.5-2-1.5z"/><path d="M5 6h6M5 8.5h4"/>
    </svg>
  ),
  '/clients': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <circle cx="6" cy="5" r="2.5"/><path d="M1 13c0-2.76 2.24-5 5-5s5 2.24 5 5"/>
      <circle cx="12" cy="5" r="2"/><path d="M14.5 13c0-2.21-1.12-4-2.5-4"/>
    </svg>
  ),
  '/messages': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M1.5 2.5h13v9h-13z" rx="1"/><path d="M1.5 2.5l6.5 5 6.5-5"/>
    </svg>
  ),
  '/corbeille': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M2.5 4.5h11M6 4.5V3h4v1.5M4 4.5l.75 9h6.5l.75-9"/>
    </svg>
  ),
  '/admin': (
    <svg viewBox="0 0 16 16" className="sidebar-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
      <circle cx="8" cy="8" r="2.5"/>
      <path d="M8 1.5v1.8M8 12.7v1.8M1.5 8h1.8M12.7 8h1.8M3.4 3.4l1.27 1.27M11.33 11.33l1.27 1.27M12.6 3.4l-1.27 1.27M4.67 11.33l-1.27 1.27"/>
    </svg>
  ),
};

const NAV_GROUPS = [
  {
    label: 'Principal',
    links: ['/tableau-de-bord', '/demandes-visiteurs', '/messages'],
  },
  {
    label: 'Commercial',
    links: ['/devis', '/projects', '/factures', '/clients'],
  },
  {
    label: 'Planification',
    links: ['/disponibilites', '/conducteur'],
  },
  {
    label: 'Système',
    links: ['/corbeille', '/admin'],
  },
];

const NAV_LABELS: Record<string, string> = {
  '/tableau-de-bord': 'Tableau de bord',
  '/demandes-visiteurs': 'Demandes',
  '/devis': 'Devis',
  '/projects': 'Commandes',
  '/disponibilites': 'Disponibilités',
  '/conducteur': 'Conducteur',
  '/factures': 'Factures',
  '/clients': 'Clients',
  '/messages': 'Messages',
  '/corbeille': 'Corbeille',
  '/admin': 'Administration',
};

export function AppShell({
  children,
  title,
  eyebrow,
  hideBanner = false,
}: {
  children: React.ReactNode;
  title?: string;
  eyebrow?: string;
  /** Écrans plein cadre (messagerie) : titre seulement dans le fil d'Ariane. */
  hideBanner?: boolean;
}) {
  const location = useLocation();
  const { user, logout } = useAuthStore();
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [sharingOpen, setSharingOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const handleLogout = async () => {
    const { isDirty, lines } = useSimulatorStore.getState();
    if (isDirty && lines.length > 0 && !window.confirm('Des modifications du plan média ne sont pas enregistrées. Se déconnecter quand même ?')) return;
    useSimulatorStore.getState().reset();
    await logout();
  };

  const reader = user?.role === 'COMMERCIAL' || user?.role === 'ADMIN' || user?.role === 'DG';
  const visibleLinks: Record<string, boolean> = {
    '/tableau-de-bord': true,
    '/demandes-visiteurs': reader,
    '/devis': true,
    '/projects': true,
    '/disponibilites': true,
    '/conducteur': true,
    '/factures': true,
    '/clients': true,
    '/messages': reader,
    '/corbeille': reader,
    '/admin': user?.role === 'ADMIN',
  };

  const isActive = (path: string) => location.pathname.startsWith(path);
  const initials = (user?.name ?? 'U').split(' ').map((n) => n[0]).join('').slice(0, 2).toUpperCase();

  const SidebarContent = () => (
    <>
      {/* Logo */}
      <div className="gtv-sidebar-logo pt-5">
        <Link to="/tableau-de-bord" aria-label="Tableau de bord" onClick={() => setSidebarOpen(false)}>
          <GtvLogo />
        </Link>
      </div>

      {/* Nav */}
      <nav className="gtv-sidebar-nav" aria-label="Navigation principale">
        {NAV_GROUPS.map((group) => {
          const groupLinks = group.links.filter((p) => visibleLinks[p]);
          if (groupLinks.length === 0) return null;
          return (
            <div key={group.label}>
              <div className="sidebar-section-label">{group.label}</div>
              {groupLinks.map((path) => (
                <Link
                  key={path}
                  to={path}
                  onClick={() => setSidebarOpen(false)}
                  className={`sidebar-link ${isActive(path) ? 'active' : ''}`}
                >
                  {NAV_ICONS[path]}
                  <span>{NAV_LABELS[path]}</span>
                </Link>
              ))}
            </div>
          );
        })}
      </nav>

      {/* Footer utilisateur */}
      <div className="gtv-sidebar-footer">
        <button type="button" aria-haspopup="menu" aria-expanded={menuOpen}
          className="flex w-full items-center gap-2.5 rounded-lg p-2 text-left transition-colors duration-150 hover:bg-white/5"
          onClick={() => setMenuOpen((o) => !o)}>
          <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-white/10 text-2xs font-semibold text-white">
            {initials}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-xs font-semibold text-white leading-tight">{user?.name ?? 'Utilisateur'}</div>
            <div className={`mt-0.5 text-2xs font-medium ${ROLE_COLORS[user?.role ?? ''] ?? 'text-white/50'}`}>
              {ROLE_LABELS[user?.role ?? ''] ?? user?.role}
            </div>
          </div>
          <svg viewBox="0 0 16 16" className={`h-3.5 w-3.5 shrink-0 text-white/40 transition-transform duration-200 ${menuOpen ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M4 10l4-4 4 4" strokeLinecap="round" strokeLinejoin="round"/>
          </svg>
        </button>

        {menuOpen && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setMenuOpen(false)} aria-hidden="true" />
            <div role="menu" className="absolute bottom-[calc(100%+4px)] left-2.5 right-2.5 z-50 origin-bottom rounded-lg border border-slate-200 bg-white py-1 shadow-xl animate-fade-in-scale">
              <div className="border-b border-slate-100 px-4 py-3">
                <div className="truncate text-sm font-semibold text-slate-900">{user?.name}</div>
                <div className="truncate text-xs text-slate-500">{user?.email}</div>
              </div>
              <button type="button" role="menuitem"
                className="flex w-full items-center gap-2.5 px-4 py-2.5 text-left text-sm text-slate-700 hover:bg-slate-50 transition-colors"
                onClick={() => { setMenuOpen(false); setPasswordOpen(true); }}>
                <svg viewBox="0 0 16 16" className="h-4 w-4 text-slate-400" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <circle cx="8" cy="6" r="3"/><path d="M3 14c0-2.76 2.24-5 5-5s5 2.24 5 5"/>
                </svg>
                Changer mon mot de passe
              </button>
              {user?.role === 'COMMERCIAL' && (
                <button type="button" role="menuitem"
                  className="flex w-full items-center gap-2.5 px-4 py-2.5 text-left text-sm text-slate-700 hover:bg-slate-50 transition-colors"
                  onClick={() => { setMenuOpen(false); setSharingOpen(true); }}>
                  <svg viewBox="0 0 16 16" className="h-4 w-4 text-slate-400" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <circle cx="5" cy="8" r="2.5"/><circle cx="12" cy="4" r="2"/><circle cx="12" cy="12" r="2"/>
                    <path d="M7.5 7l3-2M7.5 9l3 2"/>
                  </svg>
                  Partager mon accès
                </button>
              )}
              <div className="border-t border-slate-100 mt-1 pt-1">
                <button type="button" role="menuitem"
                  className="flex w-full items-center gap-2.5 px-4 py-2.5 text-left text-sm font-semibold text-red-600 hover:bg-red-50 transition-colors"
                  onClick={() => { setMenuOpen(false); void handleLogout(); }}>
                  <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <path d="M6 2H2.5A1.5 1.5 0 001 3.5v9A1.5 1.5 0 002.5 14H6M10.5 11l3-3-3-3M13.5 8H6"/>
                  </svg>
                  Se déconnecter
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </>
  );

  return (
    <div className="gtv-shell">
      {/* Sidebar desktop */}
      <aside className="gtv-sidebar hidden xl:flex xl:flex-col" aria-label="Sidebar">
        <SidebarContent />
      </aside>

      {/* Sidebar mobile overlay */}
      {sidebarOpen && (
        <>
          <div className="sidebar-overlay xl:hidden" onClick={() => setSidebarOpen(false)} aria-hidden="true" />
          <aside className="gtv-sidebar open flex flex-col xl:hidden" aria-label="Sidebar mobile">
            <SidebarContent />
          </aside>
        </>
      )}

      {/* Main area */}
      <div className="gtv-main-area">
        {/* Topbar slim */}
        <header className="gtv-topbar">
          {/* Hamburger mobile */}
          <button
            type="button"
            onClick={() => setSidebarOpen((o) => !o)}
            aria-label="Ouvrir le menu"
            className="grid h-9 w-9 place-items-center rounded-md text-slate-600 transition-colors hover:bg-slate-100 xl:hidden"
          >
            <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M2 4h12M2 8h12M2 12h12" strokeLinecap="round"/>
            </svg>
          </button>

          {/* Logo mobile */}
          <Link to="/tableau-de-bord" className="xl:hidden">
            <img src="/images/Logo_GabonTV.png" alt="GTV" className="h-7 w-auto" />
          </Link>

          {/* Breadcrumb / titre */}
          {(title || eyebrow) && (
            <nav aria-label="Fil d’Ariane" className="hidden items-center gap-2 text-sm xl:flex">
              <span className="text-slate-500">GTV Media Sales</span>
              {eyebrow && (<><span className="text-slate-300" aria-hidden="true">/</span><span className="text-slate-500">{eyebrow}</span></>)}
              {title && (<><span className="text-slate-300" aria-hidden="true">/</span><span className="font-medium text-slate-900">{title}</span></>)}
            </nav>
          )}

          <div className="flex-1" />

          <NotificationBell />

          {/* Avatar desktop (topbar) */}
          <div className="hidden xl:flex items-center gap-3 border-l border-slate-200 pl-4">
            <div className="text-right">
              <div className="text-xs font-semibold text-slate-900 leading-tight">{user?.name ?? 'Utilisateur'}</div>
              <div className="text-2xs text-slate-500">{ROLE_LABELS[user?.role ?? ''] ?? user?.role}</div>
            </div>
            <div className="h-8 w-8 grid place-items-center rounded-full bg-navy text-2xs font-semibold text-white">
              {initials}
            </div>
          </div>
        </header>

        {/* Page banner */}
        {!hideBanner && (title || eyebrow) && (
          <div className="gtv-page-banner print:hidden">
            <div key={location.pathname} className="mx-auto max-w-7xl px-5 lg:px-8">
              {eyebrow && <p className="eyebrow animate-fade-in">{eyebrow}</p>}
              {title && <h1 className="animate-fade-in delay-50">{title}</h1>}
            </div>
          </div>
        )}

        <div className="flex-1 animate-fade-only">{children}</div>
      </div>

      {passwordOpen && <PasswordDialog onClose={() => setPasswordOpen(false)} />}
      {sharingOpen && <AccessSharingDialog onClose={() => setSharingOpen(false)} />}
    </div>
  );
}

export function VisitorShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="gtv-shell">
      <div className="gtv-tricolor-bar" />
      <header className="gtv-topbar !bg-navy !backdrop-filter-none border-b !border-white/10">
        <div className="mx-auto flex h-14 max-w-screen-xl w-full items-center px-4 sm:px-6 lg:px-10">
          <Link to="/" aria-label="Accueil GTV Media Sales">
            <GtvLogo />
          </Link>
          <nav className="ml-auto flex items-center gap-2 sm:gap-4" aria-label="Navigation visiteurs">
            <Link to="/campagne" className="hidden text-sm font-medium text-white/70 transition-colors hover:text-white sm:inline">
              Préparer ma campagne
            </Link>
            <Link to="/espace-client" className="text-sm font-medium text-white/70 transition-colors hover:text-white">
              Espace client
            </Link>
            <Link
              to="/login"
              className="rounded-md border border-white/25 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:border-white/60 hover:bg-white/5 sm:px-4 sm:text-sm"
            >
              Espace commercial
            </Link>
          </nav>
        </div>
      </header>
      <div className="flex-1">{children}</div>
      <footer className="border-t border-slate-200 bg-white px-5 py-5 text-center text-xs text-slate-500">
        GTV Media Sales · Gabon Télévisions · Les simulations et demandes sont indicatives et sans engagement.
        <span className="mx-2" aria-hidden="true">·</span>
        <a className="font-medium text-brand-600 hover:underline" href="/images/credits.html">Crédits photos</a>
      </footer>
    </div>
  );
}
