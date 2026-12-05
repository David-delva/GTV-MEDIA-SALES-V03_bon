// Taux de TVA appliqué aux nouveaux devis, et calcul HT → TVA → TTC (arrondi au centime).

import { useEffect, useState } from 'react';
import { tvaApi } from '../services/salesApi';

export function vatTotals(ht: number, rate: number) {
  const net = Math.round(ht * 100) / 100;
  const tva = Math.round(net * rate) / 100;
  return { ht: net, tva, ttc: Math.round((net + tva) * 100) / 100 };
}

/** ``null`` tant que le taux n'est pas connu : on n'affiche pas de montant TTC faux. */
export function useTva(): number | null {
  const [rate, setRate] = useState<number | null>(null);
  useEffect(() => {
    let alive = true;
    tvaApi.get().then(({ data }) => { if (alive) setRate(data.tvaRate); }).catch(() => undefined);
    return () => { alive = false; };
  }, []);
  return rate;
}
