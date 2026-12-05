// Colonnes exportées du plan média (simulateur et récapitulatif avant soumission).

import type { ExportColumn } from '../components/ui/TableTools';
import { lineGrossPrice, lineNetPrice } from '../engine/simulatorEngine';
import { vatTotals } from '../hooks/useTva';
import type { SimulatorLine } from '../types/simulator';
import { DAYPARTS } from './salesFormat';

export function planColumns(tvaRate: number | null): Array<ExportColumn<SimulatorLine>> {
  const columns: Array<ExportColumn<SimulatorLine>> = [
    ['Format', (l) => l.formatLabel],
    ['Chaîne', (l) => l.channel],
    ['Période', (l) => DAYPARTS[l.daypart] ?? l.daypart],
    ['Quantité', (l) => l.quantity],
    ['Prix unitaire brut', (l) => l.grossPriceUnit],
    ['Remise (%)', (l) => l.discountPct],
    ['Montant brut', (l) => lineGrossPrice(l)],
    ['Montant net HT', (l) => vatTotals(lineNetPrice(l), 0).ht],
  ];
  if (tvaRate !== null) {
    columns.push(
      ['TVA (%)', () => tvaRate],
      ['Montant TVA', (l) => vatTotals(lineNetPrice(l), tvaRate).tva],
      ['Montant TTC', (l) => vatTotals(lineNetPrice(l), tvaRate).ttc],
    );
  }
  return columns;
}
