import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { MessageDto } from '../../services/salesApi';
import { errorMessage } from '../../utils/salesFormat';
import { Alert } from './SalesUi';

const MAX_LENGTH = 4000;
/** Deux messages du même auteur à moins de 5 min forment un seul bloc. */
const GROUP_MS = 5 * 60 * 1000;

const time = (iso: string) => new Date(iso).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });

function dayLabel(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return 'Aujourd’hui';
  if (d.toDateString() === yesterday.toDateString()) return 'Hier';
  return d.toLocaleDateString('fr-FR', {
    weekday: 'long', day: 'numeric', month: 'long',
    ...(d.getFullYear() !== today.getFullYear() ? { year: 'numeric' } : {}),
  });
}

export function initials(name: string): string {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
}

type Item =
  | { type: 'day'; key: string; label: string }
  | { type: 'msg'; key: string; m: MessageDto; first: boolean; last: boolean };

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
  fill = false,
}: {
  messages: MessageDto[];
  viewer: 'STAFF' | 'CLIENT';
  onSend: (body: string, isInternal: boolean) => Promise<void>;
  allowInternal?: boolean;
  emptyHint?: string;
  /** Consultation seule (DG) : pas de zone d'écriture. */
  readOnly?: boolean;
  /** Occupe toute la hauteur du parent (boîte de réception) au lieu d'une hauteur fixe. */
  fill?: boolean;
}) {
  const [body, setBody] = useState('');
  const [internal, setInternal] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const inFlight = useRef(false); // bloque un second envoi avant même que le bouton soit grisé
  const stickToBottom = useRef(true);

  const mine = (m: MessageDto) => (viewer === 'STAFF' ? m.authorType === 'SALES' : m.authorType === 'PROSPECT');

  // Regroupe par jour, puis par auteur consécutif.
  const items = useMemo<Item[]>(() => {
    const out: Item[] = [];
    let lastDay = '';
    messages.forEach((m, i) => {
      const day = new Date(m.createdAt).toDateString();
      if (day !== lastDay) {
        out.push({ type: 'day', key: `d-${day}`, label: dayLabel(m.createdAt) });
        lastDay = day;
      }
      const prev = messages[i - 1];
      const next = messages[i + 1];
      const same = (a?: MessageDto, b?: MessageDto) => !!a && !!b
        && a.authorType === b.authorType && a.authorName === b.authorName && !!a.isInternal === !!b.isInternal
        && new Date(a.createdAt).toDateString() === new Date(b.createdAt).toDateString()
        && Math.abs(new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()) < GROUP_MS;
      out.push({ type: 'msg', key: m.id, m, first: !same(prev, m), last: !same(m, next) });
    });
    return out;
  }, [messages]);

  // Suit le bas du fil, sauf si l'utilisateur est remonté lire l'historique.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages.length]);

  const onScroll = () => {
    const el = scroller.current;
    if (el) stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };

  // Zone de saisie qui grandit avec le texte.
  useEffect(() => {
    const el = textarea.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [body]);

  const send = async () => {
    if (!body.trim() || inFlight.current) return;
    inFlight.current = true;
    setSending(true);
    setError(null);
    try {
      await onSend(body.trim(), internal);
      setBody('');
      stickToBottom.current = true;
    } catch (err) {
      setError(errorMessage(err, 'Message non envoyé.'));
    } finally {
      inFlight.current = false;
      setSending(false);
      textarea.current?.focus();
    }
  };

  const lastMineRead = [...messages].reverse().find((m) => mine(m) && !m.isInternal);

  return (
    <div className={`flex min-h-0 flex-col ${fill ? 'h-full' : ''}`}>
      <div
        ref={scroller}
        onScroll={onScroll}
        className={`msg-scroll relative min-h-0 overflow-y-auto bg-slate-50 px-4 py-5 sm:px-6 ${fill ? 'flex-1' : 'h-[460px] rounded-t-lg border border-b-0 border-slate-200'}`}
        aria-live="polite"
        aria-label="Fil de discussion"
      >
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <div className="mb-3 grid h-11 w-11 place-items-center rounded-full border border-slate-200 bg-white text-slate-400">
              <svg viewBox="0 0 20 20" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M3 5h14v9H8l-4 3V5z" strokeLinejoin="round" /></svg>
            </div>
            <p className="max-w-xs text-sm text-slate-500">{emptyHint ?? 'Aucun message pour le moment.'}</p>
          </div>
        ) : (
          <ol className="space-y-0.5">
            {items.map((it) => {
              if (it.type === 'day') {
                return (
                  <li key={it.key} className="flex items-center gap-3 py-4 first:pt-0">
                    <span className="h-px flex-1 bg-slate-200" />
                    <span className="text-2xs font-medium first-letter:uppercase text-slate-500">{it.label}</span>
                    <span className="h-px flex-1 bg-slate-200" />
                  </li>
                );
              }
              const { m, first, last } = it;

              if (m.authorType === 'SYSTEM') {
                return (
                  <li key={it.key} className="flex justify-center py-2">
                    <span className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs text-slate-500">{m.body} · {time(m.createdAt)}</span>
                  </li>
                );
              }

              const right = mine(m);
              const bubble = m.isInternal
                ? 'msg-note border border-warning-200 bg-warning-50 text-warning-900'
                : right ? 'bg-brand-600 text-white' : 'border border-slate-200 bg-white text-slate-800';
              // Coins resserrés du côté de l'auteur : les bulles d'un même bloc se lisent comme un tout.
              const corners = right
                ? `rounded-2xl rounded-br-md ${first ? '' : 'rounded-tr-md'}`
                : `rounded-2xl rounded-bl-md ${first ? '' : 'rounded-tl-md'}`;

              return (
                <li key={it.key} className={`msg-in flex items-end gap-2.5 ${right ? 'flex-row-reverse' : ''} ${first ? 'pt-3' : ''}`}>
                  {/* Avatar seulement sur le dernier message du bloc, côté interlocuteur */}
                  <span className="w-8 shrink-0">
                    {!right && last && (
                      <span className="grid h-8 w-8 place-items-center rounded-full bg-slate-200 text-2xs font-semibold text-slate-700" aria-hidden="true">
                        {initials(m.authorName)}
                      </span>
                    )}
                  </span>
                  <div className={`flex max-w-[78%] flex-col ${right ? 'items-end' : 'items-start'}`}>
                    {first && (
                      <span className="mb-1 flex items-center gap-1.5 px-1 text-2xs text-slate-500">
                        <span className="font-medium text-slate-700">{m.authorName}</span>
                        {m.isInternal && (
                          <span className="inline-flex items-center gap-1 rounded bg-warning-100 px-1.5 py-px font-medium text-warning-800">
                            <svg viewBox="0 0 12 12" className="h-2.5 w-2.5" fill="none" stroke="currentColor" strokeWidth="1.5"><rect x="2.5" y="5.5" width="7" height="5" rx="1" /><path d="M4 5.5V4a2 2 0 014 0v1.5" /></svg>
                            Note interne
                          </span>
                        )}
                      </span>
                    )}
                    <div className={`px-3.5 py-2 text-sm leading-relaxed ${bubble} ${corners}`}>
                      <p className="whitespace-pre-line break-words">{m.body}</p>
                    </div>
                    {last && (
                      <span className="mt-1 px-1 text-2xs text-slate-400">
                        {time(m.createdAt)}
                        {right && !m.isInternal && m.id === lastMineRead?.id && (m.readAt ? ' · Lu' : ' · Envoyé')}
                      </span>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </div>

      {readOnly ? (
        <p className={`border-t border-slate-200 bg-white px-5 py-3 text-xs text-slate-500 ${fill ? '' : 'rounded-b-lg border-x border-b'}`}>
          Consultation seule : vous ne pouvez pas répondre dans cette conversation.
        </p>
      ) : (
        <form
          onSubmit={(e) => { e.preventDefault(); void send(); }}
          className={`border-t px-4 py-3 transition-colors duration-200 sm:px-5 ${internal ? 'border-warning-200 bg-warning-50' : 'border-slate-200 bg-white'} ${fill ? '' : 'rounded-b-lg border-x border-b'}`}
        >
          {error && <div className="mb-2"><Alert>{error}</Alert></div>}
          {allowInternal && (
            <div className="mb-2 flex items-center gap-1" role="tablist" aria-label="Type de message">
              {([[false, 'Répondre au client'], [true, 'Note interne']] as const).map(([value, label]) => (
                <button
                  key={label}
                  type="button"
                  role="tab"
                  aria-selected={internal === value}
                  onClick={() => { setInternal(value); textarea.current?.focus(); }}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    internal === value
                      ? value ? 'bg-warning-100 text-warning-900' : 'bg-slate-100 text-slate-900'
                      : 'text-slate-500 hover:text-slate-800'
                  }`}
                >
                  {label}
                </button>
              ))}
              {internal && <span className="ml-auto text-2xs text-warning-800">Visible uniquement par l’équipe GTV</span>}
            </div>
          )}
          <div className={`flex items-end gap-2 rounded-lg border bg-white px-3 py-2 transition-shadow focus-within:shadow-[0_0_0_3px_rgba(0,85,184,.14)] ${internal ? 'border-warning-300 focus-within:border-warning-500' : 'border-slate-300 focus-within:border-brand-600'}`}>
            <textarea
              ref={textarea}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  void send();
                }
              }}
              rows={1}
              maxLength={MAX_LENGTH}
              aria-label={internal ? 'Note interne' : 'Votre message'}
              placeholder={internal ? 'Ajouter une note pour l’équipe…' : 'Écrire un message…'}
              className="max-h-[180px] min-h-[24px] flex-1 resize-none border-0 bg-transparent p-0 text-sm leading-6 text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-0"
            />
            <button
              type="submit"
              disabled={sending || !body.trim()}
              aria-label={sending ? 'Envoi en cours' : 'Envoyer'}
              className={`grid h-8 w-8 shrink-0 place-items-center rounded-md text-white transition-[background-color,opacity,transform] active:translate-y-px disabled:opacity-40 ${internal ? 'bg-warning-600 hover:bg-warning-700' : 'bg-brand-600 hover:bg-brand-700'}`}
            >
              {sending ? (
                <span className="h-3.5 w-3.5 rounded-full border-2 border-white/40 border-t-white animate-spin" />
              ) : (
                <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M8 13V3M3.5 7.5L8 3l4.5 4.5" /></svg>
              )}
            </button>
          </div>
          <div className="mt-1.5 flex justify-between text-2xs text-slate-400">
            <span><kbd className="font-sans">Entrée</kbd> pour envoyer · <kbd className="font-sans">Maj + Entrée</kbd> pour un retour à la ligne</span>
            {body.length > MAX_LENGTH * 0.8 && <span className={body.length >= MAX_LENGTH ? 'text-danger-600' : ''}>{body.length} / {MAX_LENGTH}</span>}
          </div>
        </form>
      )}
    </div>
  );
}
