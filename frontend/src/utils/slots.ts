import type { VisitorCatalogDto, VisitorCatalogLine } from '../services/api';

/** Vrai si une des offres choisies porte sur un créneau à places limitées. */
export function needsPeriod(catalog: VisitorCatalogDto | null, lines: VisitorCatalogLine[]): boolean {
  return lines.some((line) => catalog?.limitedSlots.some((s) => s.channel === line.channel && s.daypart === line.daypart));
}
