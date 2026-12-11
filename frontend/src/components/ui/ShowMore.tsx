import React, { useState } from 'react';

/** Nombre de lignes montrées avant le bouton « Plus ». */
export const VISIBLE_ROWS = 10;

/**
 * Au-delà de ``limit`` lignes, masque la suite : ``visible`` ne contient que le début tant que
 * l'utilisateur n'a pas cliqué sur « Plus » (``toggle``). Repasse à la liste courte si la liste
 * redevient assez petite.
 */
export function useShowMore<T>(rows: T[], limit = VISIBLE_ROWS) {
  const [expanded, setExpanded] = useState(false);
  const overflow = rows.length > limit;
  const visible = expanded || !overflow ? rows : rows.slice(0, limit);
  return {
    visible,
    hidden: rows.length - visible.length,
    total: rows.length,
    expanded: expanded && overflow,
    overflow,
    toggle: () => setExpanded((value) => !value),
  };
}

type More = Pick<ReturnType<typeof useShowMore>, 'hidden' | 'expanded' | 'overflow' | 'toggle'>;

/**
 * Bouton « Plus » / « Réduire ». Dans un tableau, passer ``colSpan`` : il est alors rendu comme
 * une ligne pleine largeur.
 */
export function ShowMore({ more, colSpan, className = '' }: { more: More; colSpan?: number; className?: string }) {
  if (!more.overflow) return null;
  const button = (
    <button type="button" onClick={more.toggle} aria-expanded={more.expanded}
      className="text-sm font-semibold text-brand-600 hover:underline">
      {more.expanded ? 'Réduire' : `Plus (${more.hidden} autre${more.hidden > 1 ? 's' : ''})`}
    </button>
  );
  if (colSpan) return <tr><td colSpan={colSpan} className="px-4 py-3 text-center">{button}</td></tr>;
  return <div className={`py-3 text-center ${className}`}>{button}</div>;
}
