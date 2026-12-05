// Demande de confirmation avant toute suppression : `if (!(await confirmAction({ … }))) return;`

import React, { useEffect } from 'react';
import { create } from 'zustand';

interface ConfirmRequest {
  message: string;
  title?: string;
  confirmLabel?: string;
}

type Pending = ConfirmRequest & { resolve: (answer: boolean) => void };

const useConfirm = create<{ pending: Pending | null }>(() => ({ pending: null }));

export function confirmAction(request: ConfirmRequest): Promise<boolean> {
  useConfirm.getState().pending?.resolve(false);
  return new Promise((resolve) => useConfirm.setState({ pending: { ...request, resolve } }));
}

function answer(value: boolean) {
  useConfirm.getState().pending?.resolve(value);
  useConfirm.setState({ pending: null });
}

export function ConfirmHost() {
  const pending = useConfirm((s) => s.pending);

  useEffect(() => {
    if (!pending) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.stopImmediatePropagation(); // ne ferme pas aussi la fenêtre située en dessous
      answer(false);
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [pending]);

  if (!pending) return null;
  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/55 p-4">
      <section role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-message"
        className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-2xl">
        <h2 id="confirm-title" className="text-lg font-bold text-slate-900">{pending.title ?? 'Confirmer la suppression'}</h2>
        <p id="confirm-message" className="mt-2 text-sm leading-6 text-slate-600">{pending.message}</p>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" autoFocus className="btn-secondary" onClick={() => answer(false)}>Annuler</button>
          <button type="button" className="rounded-lg bg-red-600 px-4 py-2 text-sm font-bold text-white hover:bg-red-700" onClick={() => answer(true)}>
            {pending.confirmLabel ?? 'Supprimer'}
          </button>
        </div>
      </section>
    </div>
  );
}
