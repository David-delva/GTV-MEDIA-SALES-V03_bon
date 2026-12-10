// =============================================================================
// GTV Media Sales — Notifications toast
// Usage : import { useToast } from '../components/ui/Toast'
//         const toast = useToast();
//         toast.success('Facture envoyée.');
//         toast.error('Erreur réseau.');
// =============================================================================

import React, { useEffect } from 'react';
import { create } from 'zustand';

type ToastKind = 'success' | 'error' | 'info' | 'warning';

interface Toast {
  id: string;
  kind: ToastKind;
  message: string;
}

interface ToastStore {
  toasts: Toast[];
  add: (kind: ToastKind, message: string) => void;
  remove: (id: string) => void;
}

const useToastStore = create<ToastStore>()((set) => ({
  toasts: [],
  add: (kind, message) => {
    const id = `${Date.now()}-${Math.random()}`;
    set((s) => ({ toasts: [...s.toasts, { id, kind, message }] }));
    setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
    }, 4500);
  },
  remove: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

/** Hook à utiliser dans les composants pour déclencher des toasts. */
export function useToast() {
  const add = useToastStore((s) => s.add);
  return {
    success: (message: string) => add('success', message),
    error:   (message: string) => add('error',   message),
    info:    (message: string) => add('info',     message),
    warning: (message: string) => add('warning',  message),
  };
}

const ICONS: Record<ToastKind, React.ReactNode> = {
  success: (
    <svg viewBox="0 0 20 20" className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="10" cy="10" r="8" /><path d="M6.5 10.5l2.5 2.5 4.5-5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  error: (
    <svg viewBox="0 0 20 20" className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="10" cy="10" r="8" /><path d="M10 6v5M10 14v.5" strokeLinecap="round" />
    </svg>
  ),
  info: (
    <svg viewBox="0 0 20 20" className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="10" cy="10" r="8" /><path d="M10 9v6M10 6v.5" strokeLinecap="round" />
    </svg>
  ),
  warning: (
    <svg viewBox="0 0 20 20" className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M10 3L18 17H2L10 3z" strokeLinejoin="round" /><path d="M10 9v4M10 15v.5" strokeLinecap="round" />
    </svg>
  ),
};

const STYLES: Record<ToastKind, string> = {
  success: 'bg-white border-l-4 border-l-[#009A44] text-slate-800',
  error:   'bg-white border-l-4 border-l-red-500    text-slate-800',
  info:    'bg-white border-l-4 border-l-[#0055B8]  text-slate-800',
  warning: 'bg-white border-l-4 border-l-amber-400  text-slate-800',
};

const ICON_COLORS: Record<ToastKind, string> = {
  success: 'text-[#009A44]',
  error:   'text-red-500',
  info:    'text-[#0055B8]',
  warning: 'text-amber-500',
};

function ToastItem({ toast }: { toast: Toast }) {
  const remove = useToastStore((s) => s.remove);

  useEffect(() => {
    return () => {};
  }, []);

  return (
    <div
      role="alert"
      aria-live="assertive"
      className={`flex w-full max-w-sm items-start gap-3 rounded-xl border border-slate-200 px-4 py-3 shadow-lg animate-fade-in ${STYLES[toast.kind]}`}
    >
      <span className={ICON_COLORS[toast.kind]}>{ICONS[toast.kind]}</span>
      <p className="flex-1 text-sm font-medium leading-snug">{toast.message}</p>
      <button
        type="button"
        onClick={() => remove(toast.id)}
        aria-label="Fermer"
        className="shrink-0 rounded p-0.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-600"
      >
        <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M3 3l10 10M13 3L3 13" strokeLinecap="round" />
        </svg>
      </button>
    </div>
  );
}

/** À placer une seule fois dans main.tsx, à la racine de l'app. */
export function ToastContainer() {
  const toasts = useToastStore((s) => s.toasts);
  if (toasts.length === 0) return null;
  return (
    <div
      aria-label="Notifications"
      className="fixed bottom-5 right-4 z-[9999] flex flex-col gap-2 sm:right-5"
    >
      {toasts.map((t) => <ToastItem key={t.id} toast={t} />)}
    </div>
  );
}
