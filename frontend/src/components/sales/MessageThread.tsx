import React, { useEffect, useRef, useState } from 'react';
import type { MessageDto } from '../../services/salesApi';
import { errorMessage, fdatetime } from '../../utils/salesFormat';
import { Alert } from './SalesUi';

/**
 * Fil de discussion GTV ↔ client. ``viewer`` indique de quel côté on se place :
 * les messages de ce côté s'affichent à droite. Les notes internes (côté GTV) sont signalées.
 */
export function MessageThread({
  messages,
  viewer,
  onSend,
  allowInternal = false,
  emptyHint,
  readOnly = false,
}: {
  messages: MessageDto[];
  viewer: 'STAFF' | 'CLIENT';
  onSend: (body: string, isInternal: boolean) => Promise<void>;
  allowInternal?: boolean;
  emptyHint?: string;
  /** Consultation seule (DG) : pas de zone d'écriture. */
  readOnly?: boolean;
}) {
  const [body, setBody] = useState('');
  const [internal, setInternal] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const inFlight = useRef(false); // bloque un second envoi avant même que le bouton soit grisé

  useEffect(() => { endRef.current?.scrollIntoView({ block: 'nearest' }); }, [messages.length]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!body.trim() || inFlight.current) return;
    inFlight.current = true;
    setSending(true);
    setError(null);
    try {
      await onSend(body.trim(), internal);
      setBody('');
    } catch (err) {
      setError(errorMessage(err, "Message non envoyé."));
    } finally {
      inFlight.current = false;
      setSending(false);
    }
  };

  const mine = (m: MessageDto) => (viewer === 'STAFF' ? m.authorType === 'SALES' : m.authorType === 'PROSPECT');

  return (
    <div className="flex flex-col">
      <div className="max-h-[420px] space-y-3 overflow-y-auto rounded-xl bg-slate-50 p-4" aria-live="polite">
        {messages.length === 0 && <p className="py-6 text-center text-sm text-slate-400">{emptyHint ?? 'Aucun message pour le moment.'}</p>}
        {messages.map((m) => (
          <div key={m.id} className={`flex ${mine(m) ? 'justify-end' : 'justify-start'}`}>
            <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm shadow-sm ${
              m.isInternal ? 'border border-dashed border-amber-300 bg-amber-50 text-amber-900'
                : mine(m) ? 'bg-[#0055B8] text-white' : 'bg-white text-slate-800 ring-1 ring-slate-200'
            }`}>
              <p className={`mb-0.5 text-[11px] font-bold ${mine(m) && !m.isInternal ? 'text-blue-100' : 'text-slate-500'}`}>
                {m.authorName}{m.isInternal ? ' · note interne (invisible du client)' : ''}
              </p>
              <p className="whitespace-pre-line break-words">{m.body}</p>
              <p className={`mt-1 text-[10px] ${mine(m) && !m.isInternal ? 'text-blue-100' : 'text-slate-400'}`}>{fdatetime(m.createdAt)}</p>
            </div>
          </div>
        ))}
        <div ref={endRef} />
      </div>
      {!readOnly && <form onSubmit={submit} className="mt-3 space-y-2">
        {error && <Alert>{error}</Alert>}
        <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={3} maxLength={4000} aria-label="Votre message"
          placeholder="Écrire un message…" className="form-control" />
        <div className="flex flex-wrap items-center justify-between gap-2">
          {allowInternal ? (
            <label className="flex items-center gap-2 text-xs font-semibold text-slate-600">
              <input type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} />
              Note interne (le client ne la voit pas)
            </label>
          ) : <span />}
          <button type="submit" className="btn-primary" disabled={sending || !body.trim()}>{sending ? 'Envoi…' : 'Envoyer'}</button>
        </div>
      </form>}
    </div>
  );
}
