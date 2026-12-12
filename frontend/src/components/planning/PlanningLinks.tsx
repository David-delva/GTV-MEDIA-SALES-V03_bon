// Liaison Disponibilités ⇄ Conducteur : même date et même chaîne d'un écran à l'autre.
import { Link } from 'react-router-dom';
import { todayIso } from '../../utils/salesFormat';

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Date `YYYY-MM-DD` lue dans l'URL, sinon aujourd'hui. */
export function dateParam(value: string | null): string {
  return value && ISO_DATE.test(value) ? value : todayIso();
}

export function availabilityHref(day: string, channel = ''): string {
  return `/disponibilites?${new URLSearchParams({ debut: day, ...(channel ? { chaine: channel } : {}) })}`;
}

export function rundownHref(day: string, channel = ''): string {
  return `/conducteur?${new URLSearchParams({ jour: day, ...(channel ? { chaine: channel } : {}) })}`;
}

/** Bascule entre les deux écrans de planification en gardant le contexte. */
export function PlanningSwitch({ current, day, channel }: { current: 'availability' | 'rundown'; day: string; channel: string }) {
  return (
    <nav className="segmented" aria-label="Planification">
      <Link to={availabilityHref(day, channel)} aria-current={current === 'availability' ? 'page' : undefined}
        className={current === 'availability' ? 'active' : ''}>
        Disponibilités
      </Link>
      <Link to={rundownHref(day, channel)} aria-current={current === 'rundown' ? 'page' : undefined}
        className={current === 'rundown' ? 'active' : ''}>
        Conducteur
      </Link>
    </nav>
  );
}
