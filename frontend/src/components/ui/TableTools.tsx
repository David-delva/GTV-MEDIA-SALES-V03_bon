// =============================================================================
// Outils communs à tous les tableaux : menu déroulant d'export Excel / PDF et d'import Excel.
// =============================================================================

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { exportTable, type ExportCell, type ImportReport } from '../../services/api';
import { errorMessage } from '../../utils/salesFormat';

export type ExportColumn<T> = [header: string, value: (row: T) => ExportCell | undefined];

export interface TableImport {
  onImport: (file: File) => Promise<ImportReport>;
  onDone: () => void;
  /** Nom du modèle et en-têtes de colonnes attendus. */
  template: { title: string; columns: string[] };
}

const BUTTON = 'inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-brand-600 hover:text-brand-600 disabled:cursor-not-allowed disabled:opacity-40';
const ITEM = 'block w-full px-4 py-2 text-left text-xs font-semibold text-slate-700 hover:bg-slate-50 hover:text-brand-600 focus:bg-slate-50 focus:outline-none disabled:cursor-not-allowed disabled:opacity-40';

export function ExportButtons<T>({ title, columns, rows, importer, className = '' }: {
  title: string;
  columns: Array<ExportColumn<T>>;
  rows: T[];
  /** Ajoute l'import Excel et son modèle au même menu. */
  importer?: TableImport;
  className?: string;
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  // Position à l'écran : le menu est rendu hors du tableau pour ne jamais être rogné.
  const [position, setPosition] = useState<React.CSSProperties | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const open = position !== null;
  const close = useCallback(() => setPosition(null), []);

  const toggle = () => {
    if (open) return close();
    const box = trigger.current!.getBoundingClientRect();
    const height = importer ? 190 : 90;
    const above = box.bottom + height > window.innerHeight && box.top > height;
    setPosition({
      right: Math.max(8, document.documentElement.clientWidth - box.right),
      ...(above ? { bottom: window.innerHeight - box.top + 4 } : { top: box.bottom + 4 }),
    });
  };

  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus();
    const outside = (event: Event) => {
      const target = event.target as Node;
      if (!menu.current?.contains(target) && !trigger.current?.contains(target)) close();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation(); // ferme le menu, pas la fenêtre qui le contient
      close();
      trigger.current?.focus();
    };
    document.addEventListener('mousedown', outside);
    document.addEventListener('focusin', outside);
    document.addEventListener('keydown', escape, true);
    window.addEventListener('scroll', close, true);
    window.addEventListener('resize', close);
    return () => {
      document.removeEventListener('mousedown', outside);
      document.removeEventListener('focusin', outside);
      document.removeEventListener('keydown', escape, true);
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close);
    };
  }, [open, close]);

  const run = async (label: string, action: () => Promise<void>, failure: string) => {
    close();
    setBusy(label);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorMessage(err, failure));
    } finally {
      setBusy(null);
    }
  };

  const exportAs = (format: 'xlsx' | 'pdf') => void run('Export…', () => exportTable(format, title,
    columns.map(([header]) => header), rows.map((row) => columns.map(([, value]) => value(row) ?? null))), 'Export impossible.');

  const downloadTemplate = () => void run('Téléchargement…',
    () => exportTable('xlsx', importer!.template.title, importer!.template.columns, []), 'Téléchargement impossible.');

  const pick = (file: File | undefined) => {
    if (!file || !importer) return;
    setReport(null);
    void run('Import…', async () => {
      setReport(await importer.onImport(file));
      importer.onDone();
    }, 'Import impossible.').finally(() => { if (input.current) input.current.value = ''; });
  };

  return (
    <div className={`flex flex-col items-end gap-2 print:hidden ${className}`}>
      <button ref={trigger} type="button" className={BUTTON} aria-haspopup="menu" aria-expanded={open}
        disabled={busy !== null || (!importer && rows.length === 0)} onClick={toggle}>
        {busy ?? (importer ? 'Importer / Exporter' : 'Exporter')}
        <svg aria-hidden="true" viewBox="0 0 12 12" className={`h-3 w-3 transition ${open ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="1.8">
          <path d="m2.5 4.5 3.5 3.5 3.5-3.5" />
        </svg>
      </button>
      {importer && (
        <input ref={input} type="file" accept=".xlsx" className="hidden" aria-label="Fichier Excel à importer"
          onChange={(e) => pick(e.target.files?.[0])} />
      )}
      {open && createPortal(
        <div ref={menu} role="menu" style={position} className="fixed z-[60] min-w-[220px] overflow-hidden rounded-xl border border-slate-200 bg-white py-1 shadow-xl">
          {importer && (
            <>
              <button type="button" role="menuitem" className={ITEM} onClick={() => { close(); input.current?.click(); }}>Importer un fichier Excel</button>
              <button type="button" role="menuitem" className={ITEM} onClick={downloadTemplate}>Télécharger le modèle Excel</button>
              <div role="separator" className="my-1 border-t border-slate-100" />
            </>
          )}
          <button type="button" role="menuitem" className={ITEM} disabled={rows.length === 0} onClick={() => exportAs('xlsx')}>Exporter en Excel</button>
          <button type="button" role="menuitem" className={ITEM} disabled={rows.length === 0} onClick={() => exportAs('pdf')}>Exporter en PDF</button>
        </div>,
        document.body,
      )}
      {error && <p role="alert" className="max-w-md text-right text-xs text-red-600">{error}</p>}
      {report && (
        <div role="status" className="max-w-md rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-left text-xs text-slate-700">
          <p className="font-semibold">{report.created} ajout(s), {report.updated} mise(s) à jour, {report.errorCount} ligne(s) refusée(s).</p>
          {report.errors.length > 0 && (
            <ul className="mt-1 max-h-32 overflow-y-auto text-red-700">
              {report.errors.map((e) => <li key={e.row}>Ligne {e.row} : {e.message}</li>)}
            </ul>
          )}
          <button type="button" className="mt-1 font-semibold text-brand-600 hover:underline" onClick={() => setReport(null)}>Fermer</button>
        </div>
      )}
    </div>
  );
}
