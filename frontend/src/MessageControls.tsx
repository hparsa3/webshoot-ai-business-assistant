import React, { useState } from 'react';
import type { Message } from './data';

export type MessageMutation = (path: string, method: string, data?: unknown) => Promise<void>;

export function pinnedFirst(messages: Message[]) {
  return [...messages].sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned));
}

export function MessageControls({ message, canEdit, mutate }: {
  message: Message; canEdit: boolean; mutate: MessageMutation;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function action(path: string, data: unknown) {
    setBusy(true); setError('');
    try { await mutate(path, 'PATCH', data); setEditing(false); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not update message.'); }
    finally { setBusy(false); }
  }
  return <div className="message-controls">
    {message.pinned && <small className="message-pinned">Pinned</small>}
    {message.editedAt && <small>Edited</small>}
    {editing ? <form onSubmit={e => { e.preventDefault(); void action('/messages/' + message.id, { text: draft }); }}>
      <label className="field">Edit message<textarea maxLength={2000} value={draft} onChange={e => setDraft(e.target.value)} /></label>
      <div className="actions"><button className="button primary compact" disabled={busy}>Save</button>
        <button type="button" className="button secondary compact" onClick={() => setEditing(false)}>Cancel</button></div>
    </form> : <div className="actions">
      {canEdit && <button type="button" className="button secondary compact" disabled={busy} onClick={() => { setDraft(message.text); setEditing(true); }}>Edit</button>}
      <button type="button" className="button secondary compact" disabled={busy}
        onClick={() => void action('/messages/' + message.id + '/pin', { pinned: !message.pinned })}>{message.pinned ? 'Unpin' : 'Pin'}</button>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}

export function ClearConversation({ projectId, mutate }: { projectId: string; mutate: MessageMutation }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return <div className="clear-conversation">
    <button className="table-action delete" disabled={busy} onClick={async () => {
      if (!window.confirm('Clear the entire conversation? All messages and photos will be permanently removed for both the client and team.')) return;
      setBusy(true); setError('');
      try { await mutate('/projects/' + projectId + '/messages', 'DELETE'); }
      catch (err) { setError(err instanceof Error ? err.message : 'Could not clear conversation.'); }
      finally { setBusy(false); }
    }}>Clear conversation</button>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}
