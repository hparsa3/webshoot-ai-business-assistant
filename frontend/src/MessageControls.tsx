import React, { useRef, useState } from 'react';
import type { Message } from './data';

export type MessageMutation = (path: string, method: string, data?: unknown) => Promise<void>;

export function pinnedFirst(messages: Message[]) {
  return [...messages].sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned));
}

export function MessageControls({ message, canEdit, canDelete = canEdit, mutate, authorLabel, timeLabel }: {
  message: Message; canEdit: boolean; canDelete?: boolean; mutate: MessageMutation; authorLabel?: string; timeLabel?: string;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const menu = useRef<HTMLDetailsElement>(null);
  function closeMenu() { if (menu.current) menu.current.open = false; }
  async function action(path: string, data: unknown) {
    setBusy(true); setError('');
    try { await mutate(path, 'PATCH', data); setEditing(false); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not update message.'); }
    finally { setBusy(false); }
  }
  async function remove() {
    closeMenu();
    if (!window.confirm('Delete this message and its attachment for both the client and team?')) return;
    setBusy(true); setError('');
    try { await mutate('/messages/' + message.id, 'DELETE'); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not delete message.'); }
    finally { setBusy(false); }
  }
  return <div className="message-controls">
    <div className="message-control-bar">
      <span className="message-heading"><strong>{authorLabel ?? message.author}</strong>
        {timeLabel && <small>{timeLabel}</small>}
        {message.pinned && <small className="message-pinned">Pinned</small>} {message.editedAt && <small>Edited</small>}</span>
      <div className="message-action-buttons">
      {!editing && canDelete && <button type="button" className="message-delete" disabled={busy} onClick={() => void remove()}>Delete</button>}
      {!editing && <details ref={menu} className="message-menu" onKeyDown={e => { if (e.key === 'Escape') closeMenu(); }}
        onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) closeMenu(); }}>
        <summary aria-label="Message actions" title="Message actions">⋯</summary>
        <div className="message-menu-items">
          {canEdit && <button type="button" disabled={busy} onClick={() => { closeMenu(); setDraft(message.text); setEditing(true); }}>Edit</button>}
          <button type="button" disabled={busy} onClick={() => { closeMenu(); void action('/messages/' + message.id + '/pin', { pinned: !message.pinned }); }}>{message.pinned ? 'Unpin' : 'Pin'}</button>
        </div>
      </details>}
      </div>
    </div>
    {editing ? <form onSubmit={e => { e.preventDefault(); void action('/messages/' + message.id, { text: draft }); }}>
      <label className="field">Edit message<textarea maxLength={2000} value={draft} onChange={e => setDraft(e.target.value)} /></label>
      <div className="actions"><button className="button primary compact" disabled={busy}>Save</button>
        <button type="button" className="button secondary compact" onClick={() => setEditing(false)}>Cancel</button></div>
    </form> : null}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}

export function ClearConversation({ projectId, mutate, inline = false, label }: { projectId: string; mutate: MessageMutation; inline?: boolean; label?: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return <div className={inline ? 'inline-conversation-delete' : 'clear-conversation'}>
    <button type="button" className="table-action delete" aria-label={label} disabled={busy} onClick={async () => {
      if (!window.confirm('Clear the entire conversation? All messages and photos will be permanently removed for both the client and team.')) return;
      setBusy(true); setError('');
      try { await mutate('/projects/' + projectId + '/messages', 'DELETE'); }
      catch (err) { setError(err instanceof Error ? err.message : 'Could not clear conversation.'); }
      finally { setBusy(false); }
    }}>{inline ? 'Delete' : 'Clear conversation'}</button>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
