// =============================================================================
// GTV Media Sales — Composant : Modal
// Fenêtre modale accessible (role="dialog", fermeture par Échap ou clic extérieur).
// =============================================================================

import React, { useEffect } from 'react';

export function Modal({
  title,
  eyebrow,
  description,
  onClose,
  closeDisabled = false,
  children,
}: {
  title: string;
  eyebrow?: string;
  description?: string;
  onClose: () => void;
  closeDisabled?: boolean;
  children: React.ReactNode;
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !closeDisabled) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, closeDisabled]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !closeDisabled) onClose();
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        className="max-h-[calc(100vh-2rem)] w-full max-w-xl overflow-y-auto rounded-2xl bg-white shadow-2xl"
      >
        <header className="flex items-start justify-between border-b border-slate-100 px-4 py-5 sm:px-6">
          <div>
            {eyebrow && <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[#009A44]">{eyebrow}</p>}
            <h2 id="modal-title" className="mt-1 text-xl font-bold text-slate-900">{title}</h2>
            {description && <p className="mt-1 text-sm text-slate-500">{description}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={closeDisabled}
            aria-label="Fermer"
            className="rounded-lg px-2 py-1 text-xl text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50"
          >
            ×
          </button>
        </header>
        <div className="px-4 py-5 sm:px-6">{children}</div>
      </section>
    </div>
  );
}
