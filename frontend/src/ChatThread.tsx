import React, { useLayoutEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import { formatTimestamp, parseTimestamp } from './data';
import type { Message } from './data';
import { MessageControls } from './MessageControls';
import type { MessageMutation } from './MessageControls';

function dayLabel(timestamp: string) {
  const date = parseTimestamp(timestamp);
  return date ? new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'long', day: 'numeric' }).format(date) : 'Date not recorded';
}

export function HighlightText({ text, query }: { text: string; query: string }) {
  const needle = query.trim();
  if (!needle) return <>{text}</>;
  const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const parts = text.split(new RegExp('(' + escaped + ')', 'gi'));
  return <>{parts.map((part, i) => i % 2 ? <mark key={i}>{part}</mark> : part)}</>;
}

export function ChatThread({ messages, ownAuthor, mutate, attachment, search = '', focusedId }: {
  messages: Message[]; ownAuthor: Message['author']; mutate?: MessageMutation; attachment: (message: Message) => ReactNode;
  search?: string; focusedId?: string;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const lastId = messages[messages.length - 1]?.id;
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && nearBottom.current && !focusedId) el.scrollTop = el.scrollHeight;
  }, [lastId, focusedId]);
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el || !focusedId) return;
    const bubble = Array.from(el.querySelectorAll<HTMLElement>('[data-message-id]')).find(node => node.dataset.messageId === focusedId);
    if (bubble) el.scrollTop += bubble.getBoundingClientRect().top - el.getBoundingClientRect().top - 12;
  }, [focusedId, search]);
  return <div className="chat-thread" ref={scroller} role="log" aria-label="Conversation messages" aria-live="polite"
    onScroll={e => { const el = e.currentTarget; nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 70; }}>
    {!messages.length && <p className="chat-empty">No messages yet. Start the conversation below.</p>}
    {messages.map((m, i) => {
      const day = dayLabel(m.time);
      const own = m.author === ownAuthor;
      const author = own ? 'You' : m.author === 'You' ? 'Client' : m.author;
      return <React.Fragment key={m.id}>
        {(i === 0 || dayLabel(messages[i - 1].time) !== day) && <div className="chat-day"><span>{day}</span></div>}
        <article data-message-id={m.id} className={'chat-bubble ' + (own ? 'chat-own' : 'chat-other') + (focusedId === m.id ? ' chat-match' : '')}>
          {mutate ? <MessageControls message={m} canEdit={own} canDelete={own || ownAuthor === 'Webshoot Inc.'} mutate={mutate}
            authorLabel={author} timeLabel={formatTimestamp(m.time)} /> : <strong>{author}</strong>}
          {m.text && <p><HighlightText text={m.text} query={search} /></p>}{m.hasImage && attachment(m)}
        </article>
      </React.Fragment>;
    })}
  </div>;
}
