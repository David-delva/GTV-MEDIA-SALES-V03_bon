// =============================================================================
// GTV Media Sales — Notifications toast
// Usage : import { useToast } from '../components/ui/Toast'
//         const toast = useToast();
//         toast.success('Facture envoyée.');
// =============================================================================

import React, { useEffect, useState } from 'react';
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

export function useToast() {
  const add = useToastStore((s) => s.add);
  return {
    success: (message: string) => add('success', message),
    error:   (message: string) => add('error',   message),
    info:    (message: string) => add('info',     message),
    warning: (message: string) => add('warning',  message),
  };
}

const CONFIG: Record<ToastKind, { bar: string; icon: string; iconPath: string }> = {
  success: {
    bar: 'var(--success)',
    icon: 'var(--success)',
    iconPath: 'M2 10l5 5 9-9',
  },
  error: {
    bar: 'var(--danger)',
    icon: 'var(--danger)',
    iconPath: 'M10 6v5M10 14v.5',
  },
  info: {
    bar: 'var(--gtv-blue)',
    icon: 'var(--gtv-blue)',
    iconPath: 'M10 9v6M10 6v.5',
  },
  warning: {
    bar: 'var(--warning)',
    icon: 'var(--warning)',
    iconPath: 'M10 9v4M10 15v.5',
  },
};

function ToastItem({ toast }: { toast: Toast }) {
  const remove = useToastStore((s) => s.remove);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setVisible(true), 10);
    return () => clearTimeout(t);
  }, []);

  const cfg = CONFIG[toast.kind];

  return (
    <div
      role="alert"
      aria-live="assertive"
      className={`relative flex w-full max-w-sm items-start gap-3 overflow-hidden rounded-lg border border-slate-200 bg-white pl-3.5 shadow-lg transition-all duration-300 ease-out-soft ${
        visible ? 'translate-x-0 opacity-100' : 'translate-x-6 opacity-0'
      }`}
    >
      {/* Icône */}
      <div className="mt-3 shrink-0">
        <svg viewBox="0 0 20 20" className="h-5 w-5" fill="none" stroke={cfg.icon} strokeWidth="2">
          <circle cx="10" cy="10" r="8"/>
          <path d={cfg.iconPath} strokeLinecap="round" strokeLinejoin="round"/>
        </svg>
      </div>

      {/* Message */}
      <p className="flex-1 py-3 pr-1 text-sm font-medium leading-snug text-slate-800">{toast.message}</p>

      {/* Close */}
      <button
        type="button"
        onClick={() => remove(toast.id)}
        aria-label="Fermer"
        className="mr-2 mt-2.5 shrink-0 rounded p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-600"
      >
        <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M3 3l10 10M13 3L3 13" strokeLinecap="round"/>
        </svg>
      </button>

      {/* Temps restant */}
      <span aria-hidden="true" className="toast-progress absolute inset-x-0 bottom-0 h-0.5 opacity-60" style={{ background: cfg.bar }} />
    </div>
  );
}

export function ToastContainer() {
  const toasts = useToastStore((s) => s.toasts);
  if (toasts.length === 0) return null;
  return (
    <div
      aria-label="Notifications"
      className="fixed bottom-5 right-4 z-[9999] flex flex-col gap-2.5 sm:right-5"
    >
      {toasts.map((t) => <ToastItem key={t.id} toast={t} />)}
    </div>
  );
}
