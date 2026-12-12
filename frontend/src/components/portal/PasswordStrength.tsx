/** Robustesse indicative (le serveur applique les vraies règles). */
function strength(password: string): [number, string] {
  if (!password) return [0, ''];
  let score = password.length >= 10 ? 1 : 0;
  if (password.length >= 14) score += 1;
  if (/[a-z]/.test(password) && /[A-Z]/.test(password)) score += 1;
  if (/\d/.test(password) && /[^A-Za-z0-9]/.test(password)) score += 1;
  if (/^\d+$/.test(password)) score = 0;
  return [score, ['Trop court', 'Faible', 'Moyen', 'Bon', 'Excellent'][score]];
}

export function PasswordStrength({ password }: { password: string }) {
  const [score, label] = strength(password);
  if (!password) return null;
  const tone = score <= 1 ? 'bg-danger-500' : score === 2 ? 'bg-warning-500' : 'bg-success-500';
  return (
    <div className="mt-2" aria-live="polite">
      <div className="flex gap-1" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => <span key={i} className={`h-1 flex-1 rounded-full ${i < score ? tone : 'bg-slate-200'}`} />)}
      </div>
      <p className="mt-1 text-2xs text-slate-500">Robustesse : <span className="font-semibold text-slate-700">{label}</span></p>
    </div>
  );
}
