import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { delegationApi, type DelegationDto } from '../../services/api';
import { Modal } from '../ui/Modal';
import { Alert, Badge } from '../sales/SalesUi';
import { errorMessage, fdatetime } from '../../utils/salesFormat';

const DURATIONS: Array<[number, string]> = [[1, '1 heure'], [4, '4 heures'], [24, '1 jour'], [72, '3 jours'], [168, '7 jours']];

/**
 * Partage d'accès : un commercial donne à un collègue l'accès à ses dossiers, pour une durée limitée.
 * Le collègue garde son propre compte ; aucun mot de passe ni session n'est partagé.
 */
export function AccessSharingDialog({ onClose }: { onClose: () => void }) {
  const [given, setGiven] = useState<DelegationDto[]>([]);
  const [received, setReceived] = useState<DelegationDto[]>([]);
  const [colleagues, setColleagues] = useState<Array<{ id: string; name: string }>>([]);
  const [delegateId, setDelegateId] = useState('');
  const [hours, setHours] = useState(24);
  const [canWrite, setCanWrite] = useState(false);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [mine, people] = await Promise.all([delegationApi.list(), delegationApi.colleagues()]);
      setGiven(mine.data.given);
      setReceived(mine.data.received);
      setColleagues(people.data);
    } catch (err) {
      setError(errorMessage(err, 'Chargement impossible.'));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await delegationApi.grant({ delegateId, durationHours: hours, canWrite, password });
      setPassword('');
      setNotice('Accès partagé. Vous pouvez le retirer à tout moment.');
      await load();
    } catch (err) {
      setError(errorMessage(err, 'Partage impossible.'));
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (row: DelegationDto) => {
    setError(null);
    setNotice(null);
    try {
      await delegationApi.revoke(row.id);
      setNotice('Accès retiré.');
      await load();
    } catch (err) {
      setError(errorMessage(err, 'Retrait impossible.'));
    }
  };

  return (
    <Modal title="Partager mon accès" eyebrow="Mon compte" onClose={onClose} closeDisabled={busy}
      description="Donnez à un collègue l'accès à vos dossiers, le temps dont il a besoin.">
      <div className="space-y-5">
        <p className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2.5 text-xs text-blue-900">
          Ne communiquez jamais votre mot de passe. Votre collègue se connecte avec <strong>son propre compte</strong> et voit vos
          dossiers pendant la durée choisie. Ses actions restent enregistrées à son nom, et vous pouvez retirer l'accès à tout moment.
        </p>
        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}

        <form onSubmit={(e) => void submit(e)} className="space-y-3">
          <label className="block text-sm font-semibold text-slate-700">Collègue
            <select required value={delegateId} onChange={(e) => setDelegateId(e.target.value)} className="form-control mt-1.5">
              <option value="">Choisir un commercial…</option>
              {colleagues.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
          <label className="block text-sm font-semibold text-slate-700">Durée
            <select value={hours} onChange={(e) => setHours(Number(e.target.value))} className="form-control mt-1.5">
              {DURATIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input type="checkbox" className="mt-1" checked={canWrite} onChange={(e) => setCanWrite(e.target.checked)} />
            <span><strong>Autoriser la modification</strong><span className="block text-xs text-slate-500">Sinon, votre collègue peut seulement consulter.</span></span>
          </label>
          <label className="block text-sm font-semibold text-slate-700">Confirmez avec votre mot de passe
            <input autoCapitalize="none" autoCorrect="off" spellCheck={false} required type="password" autoComplete="current-password" maxLength={128} value={password}
              onChange={(e) => setPassword(e.target.value)} className="form-control mt-1.5" />
          </label>
          <div className="flex justify-end">
            <button type="submit" className="btn-primary" disabled={busy || !delegateId || !password}>{busy ? 'Partage…' : 'Partager mon accès'}</button>
          </div>
        </form>

        <section>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Accès que j'ai donnés</h3>
          {given.length === 0 ? <p className="mt-1 text-sm text-slate-400">Aucun accès partagé.</p> : (
            <ul className="mt-1 divide-y divide-slate-100">
              {given.map((row) => (
                <li key={row.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                  <span className="font-semibold text-slate-800">{row.delegateName}</span>
                  <Badge label={row.canWrite ? 'Modification' : 'Lecture seule'} tone={row.canWrite ? 'amber' : 'slate'} />
                  <span className="text-xs text-slate-500">jusqu'au {fdatetime(row.expiresAt)}</span>
                  <button type="button" onClick={() => void revoke(row)} className="ml-auto text-xs font-semibold text-red-700 hover:underline">Retirer</button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Accès qu'on m'a donnés</h3>
          {received.length === 0 ? <p className="mt-1 text-sm text-slate-400">Aucun.</p> : (
            <ul className="mt-1 divide-y divide-slate-100">
              {received.map((row) => (
                <li key={row.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                  <span className="font-semibold text-slate-800">Dossiers de {row.grantorName}</span>
                  <Badge label={row.canWrite ? 'Modification' : 'Lecture seule'} tone={row.canWrite ? 'amber' : 'slate'} />
                  <span className="text-xs text-slate-500">jusqu'au {fdatetime(row.expiresAt)}</span>
                  <button type="button" onClick={() => void revoke(row)} className="ml-auto text-xs font-semibold text-slate-600 hover:underline">Renoncer</button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Modal>
  );
}
