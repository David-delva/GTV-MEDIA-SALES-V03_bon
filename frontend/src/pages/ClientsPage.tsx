import React, { useState } from 'react';
import { AppShell } from '../components/ui/AppShell';
import { ClientsPanel } from '../components/admin/ClientsPanel';
import { Alert } from '../components/sales/SalesUi';

/** Tableau des clients : saisie pour l'administrateur et le commercial, consultation pour le lecteur. */
export function ClientsPage() {
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  return (
    <AppShell eyebrow="Relation client" title="Clients">
      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-5 lg:px-8">
        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}
        <ClientsPanel onNotice={setNotice} onError={setError} />
      </main>
    </AppShell>
  );
}
