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

export function ChatThread({ messages, ownAuthor, mutate, attachment }: {
  messages: Message[]; ownAuthor: Message['author']; mutate?: MessageMutation; attachment: (message: Message) => ReactNode;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const lastId = messages[messages.length - 1]?.id;
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && nearBottom.current) el.scrollTop = el.scrollHeight;
  }, [lastId]);
  return <div className="chat-thread" ref={scroller} role="log" aria-label="Conversation messages" aria-live="polite"
    onScroll={e => { const el = e.currentTarget; nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 70; }}>
    {!messages.length && <p className="chat-empty">No messages yet. Start the conversation below.</p>}
    {messages.map((m, i) => {
      const day = dayLabel(m.time);
      const own = m.author === ownAuthor;
      const author = own ? 'You' : m.author === 'You' ? 'Client' : m.author;
      return <React.Fragment key={m.id}>
        {(i === 0 || dayLabel(messages[i - 1].time) !== day) && <div className="chat-day"><span>{day}</span></div>}
        <article className={'chat-bubble ' + (own ? 'chat-own' : 'chat-other')}>
          {mutate ? <MessageControls message={m} canEdit={own} canDelete={own || ownAuthor === 'Webshoot Inc.'} mutate={mutate}
            authorLabel={author} timeLabel={formatTimestamp(m.time)} /> : <strong>{author}</strong>}
          {m.text && <p>{m.text}</p>}{m.hasImage && attachment(m)}
        </article>
      </React.Fragment>;
    })}
  </div>;
}
