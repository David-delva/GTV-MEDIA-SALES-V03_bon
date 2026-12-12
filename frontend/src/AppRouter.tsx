// =============================================================================
// GTV Media Sales — Routeur frontend (React Router v6)
// =============================================================================

import React, { lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useParams, useNavigate } from 'react-router-dom';
import { useAuthStore } from './store/authStore';
import { NotificationHost } from './components/notifications/NotificationCenter';

const ProjectListPage  = lazy(() => import('./pages/ProjectListPage').then((m) => ({ default: m.ProjectListPage })));
const ProjectWorkspace = lazy(() => import('./pages/ProjectWorkspace').then((m) => ({ default: m.ProjectWorkspace })));
const QuoteSubmitPage  = lazy(() => import('./pages/QuoteSubmitPage').then((m) => ({ default: m.QuoteSubmitPage })));
const LoginPage        = lazy(() => import('./pages/LoginPage').then((m) => ({ default: m.LoginPage })));
const VisitorLandingPage = lazy(() => import('./pages/VisitorLandingPage').then((m) => ({ default: m.VisitorLandingPage })));
const VisitorCampaignPage = lazy(() => import('./pages/VisitorCampaignPage').then((m) => ({ default: m.VisitorCampaignPage })));
const VisitorRequestTrackingPage = lazy(() => import('./pages/VisitorRequestTrackingPage').then((m) => ({ default: m.VisitorRequestTrackingPage })));
const VisitorRequestInboxPage = lazy(() => import('./pages/VisitorRequestInboxPage').then((m) => ({ default: m.VisitorRequestInboxPage })));
const DashboardPage = lazy(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })));
const QuotesPage = lazy(() => import('./pages/QuotesPage').then((m) => ({ default: m.QuotesPage })));
const QuoteDetailPage = lazy(() => import('./pages/QuoteDetailPage').then((m) => ({ default: m.QuoteDetailPage })));
const InvoicesPage = lazy(() => import('./pages/InvoicesPage').then((m) => ({ default: m.InvoicesPage })));
const InvoiceDetailPage = lazy(() => import('./pages/InvoiceDetailPage').then((m) => ({ default: m.InvoiceDetailPage })));
const ClientsPage = lazy(() => import('./pages/ClientsPage').then((m) => ({ default: m.ClientsPage })));
const ClientDetailPage = lazy(() => import('./pages/ClientDetailPage').then((m) => ({ default: m.ClientDetailPage })));
const MessagesPage = lazy(() => import('./pages/MessagesPage').then((m) => ({ default: m.MessagesPage })));
const PortalLoginPage = lazy(() => import('./pages/PortalLoginPage').then((m) => ({ default: m.PortalLoginPage })));
const PortalLegacyLinkPage = lazy(() => import('./pages/PortalLoginPage').then((m) => ({ default: m.PortalLegacyLinkPage })));
const PortalActivatePage = lazy(() => import('./pages/PortalLoginPage').then((m) => ({ default: m.PortalActivatePage })));
const PortalResetPage = lazy(() => import('./pages/PortalLoginPage').then((m) => ({ default: m.PortalResetPage })));
const PortalPage = lazy(() => import('./pages/PortalPage').then((m) => ({ default: m.PortalPage })));
const TrashPage = lazy(() => import('./pages/TrashPage').then((m) => ({ default: m.TrashPage })));
const AvailabilityPage = lazy(() => import('./pages/AvailabilityPage').then((m) => ({ default: m.AvailabilityPage })));
const RundownPage = lazy(() => import('./pages/RundownPage').then((m) => ({ default: m.RundownPage })));
const AdminPage = lazy(() => import('./pages/AdminPage').then((m) => ({ default: m.AdminPage })));

const PageFallback = () => (
  <div className="min-h-screen flex items-center justify-center">
    <div className="w-6 h-6 border-2 border-gtv-blue-light border-t-transparent rounded-full animate-spin" />
  </div>
);

function RequireAuth({ children }: { children: React.ReactNode }) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const status = useAuthStore((s) => s.status);
  if (status === 'loading') return <PageFallback />;
  return isAuthenticated ? <>{children}</> : <Navigate to="/login" replace />;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, user, status } = useAuthStore();
  if (status === 'loading') return <PageFallback />;
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return user?.role === 'ADMIN' ? <>{children}</> : <Navigate to="/projects" replace />;
}

function WorkspaceRoute() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  return (
    <ProjectWorkspace
      projectId={id!}
      onSubmitSuccess={() => navigate(`/projects/${id}/submit`)}
    />
  );
}

function SubmitRoute() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  return (
    <QuoteSubmitPage
      projectId={id!}
      onSuccess={(quoteId) => navigate(`/devis/${quoteId}`, { replace: true })}
      onBack={() => navigate(`/projects/${id}`)}
    />
  );
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Suspense fallback={<PageFallback />}>
        <Routes>
          <Route path="/" element={<VisitorLandingPage />} />
          <Route path="/campagne" element={<VisitorCampaignPage />} />
          <Route path="/demande/:token" element={<VisitorRequestTrackingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/corbeille" element={<RequireAuth><TrashPage /></RequireAuth>} />
          <Route path="/disponibilites" element={<RequireAuth><AvailabilityPage /></RequireAuth>} />
          <Route path="/conducteur" element={<RequireAuth><RundownPage /></RequireAuth>} />
          <Route path="/admin" element={<RequireAdmin><AdminPage /></RequireAdmin>} />
          <Route path="/projects" element={<RequireAuth><ProjectListPage /></RequireAuth>} />
          <Route path="/projects/:id" element={<RequireAuth><WorkspaceRoute /></RequireAuth>} />
          <Route path="/projects/:id/submit" element={<RequireAuth><SubmitRoute /></RequireAuth>} />
          <Route path="/tableau-de-bord" element={<RequireAuth><DashboardPage /></RequireAuth>} />
          <Route path="/devis" element={<RequireAuth><QuotesPage /></RequireAuth>} />
          <Route path="/devis/:id" element={<RequireAuth><QuoteDetailPage /></RequireAuth>} />
          <Route path="/factures" element={<RequireAuth><InvoicesPage /></RequireAuth>} />
          <Route path="/factures/:id" element={<RequireAuth><InvoiceDetailPage /></RequireAuth>} />
          <Route path="/clients" element={<RequireAuth><ClientsPage /></RequireAuth>} />
          <Route path="/clients/:id" element={<RequireAuth><ClientDetailPage /></RequireAuth>} />
          <Route path="/messages" element={<RequireAuth><MessagesPage /></RequireAuth>} />
          {/* Espace client : session distincte, sans compte GTV */}
          <Route path="/espace-client" element={<PortalPage />} />
          <Route path="/espace-client/connexion" element={<PortalLoginPage />} />
          <Route path="/espace-client/connexion/:token" element={<PortalLegacyLinkPage />} />
          <Route path="/espace-client/activation/:token" element={<PortalActivatePage />} />
          <Route path="/espace-client/mot-de-passe/:token" element={<PortalResetPage />} />
          <Route path="/espace-client/devis/:docId" element={<PortalPage />} />
          <Route path="/espace-client/factures/:docId" element={<PortalPage />} />
          <Route path="/demandes-visiteurs" element={<RequireAuth><VisitorRequestInboxPage /></RequireAuth>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
      <NotificationHost />
    </BrowserRouter>
  );
}
