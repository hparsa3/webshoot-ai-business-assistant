import React, { useEffect, useRef, useState } from 'react';
import { Icon } from './icons';
import { services, statuses, formatDate, serviceLabel, formatTimestamp } from './data';
import type { Service, Status } from './data';
import type { Message, PortalFile } from './data';
import { teamDownload, teamRequest } from './team-api';
import type { ClientDetail, StaffProject, TeamWorkspace } from './team-api';
import { useBookingZone } from './booking';
import { TeamTeasers } from './TeamTeasers';
import { ProjectAssistant } from './ProjectAssistant';
import { encodeMessageImage } from './api';
import { ImageAttachment } from './ImageAttachment';
import { ClearConversation } from './MessageControls';
import { ChatThread, HighlightText } from './ChatThread';
import { ChatSearch } from './ChatSearch';
import type { MessageMutation } from './MessageControls';
import { TeamDashboard } from './TeamDashboard';
import { TeamCalendar } from './TeamCalendar';
import { TeamReports } from './TeamReports';
import { TeamInventory } from './TeamInventory';
import { TeamAccounting } from './TeamAccounting';
import { TeamOpportunities } from './TeamOpportunities';

type Action = (operation: () => Promise<unknown>, message: string) => Promise<boolean>;
const value = (data: FormData, key: string) => String(data.get(key) ?? '').trim();
function confirmCancellation(status: string, project: StaffProject) {
  return status !== 'Cancelled' || project.status === 'Cancelled' || window.confirm(
    'Cancel this project? The client will see the status' + (project.booking ? ' and the reserved time will be released.' : '.'));
}

function loginDateKey(timestamp: string | null) {
  if (!timestamp) return '';
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return '';
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function loginDateLabel(timestamp: string | null) {
  return timestamp && loginDateKey(timestamp) ? new Date(timestamp).toLocaleString() : 'No recorded login';
}

function activityDate(timestamp: string | null) {
  return formatTimestamp(timestamp);
}

function TeamStatus({ status }: { status: StaffProject['status'] }) {
  const tone = status === 'Cancelled' ? 'red' : status === 'In progress' || status === 'Completed' ? 'green'
    : status === 'Awaiting feedback' ? 'amber' : 'blue';
  return <span className={'badge team-status-badge ' + tone}><span className="dot" />{status}</span>;
}

function TeamConversation({ messages, keyValue, mutate, search, focusedId }: { messages: Message[]; keyValue: string; mutate?: MessageMutation; search?: string; focusedId?: string }) {
  return <ChatThread messages={messages} ownAuthor="Webshoot Inc." mutate={mutate} search={search} focusedId={focusedId}
    attachment={m => <TeamMessageImage id={m.id} keyValue={keyValue} />} />;
}

function TeamMessageComposer({ onSend, draft, onDraftChange }: {
  onSend: (text: string, image?: string) => Promise<boolean>; draft?: string; onDraftChange?: (text: string) => void;
}) {
  const [localText, setLocalText] = useState('');
  const text = draft ?? localText;
  const setText = onDraftChange ?? setLocalText;
  const [image, setImage] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy || (!text.trim() && !image)) return;
    setBusy(true); setError('');
    try {
      const encoded = image ? await encodeMessageImage(image) : undefined;
      if (await onSend(text.trim(), encoded)) {
        setText(''); setImage(null);
      }
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not send message.'); }
    finally { setBusy(false); }
  }
  return <form onSubmit={submit}>
    <label className="field">Message<textarea value={text} onChange={e => setText(e.target.value)} maxLength={2000} placeholder="Write a message…" /></label>
    <ImageAttachment image={image} onChange={setImage} />
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions"><button className="button primary" disabled={busy || (!text.trim() && !image)}>{busy ? 'Sending…' : 'Send message'}</button></div>
  </form>;
}

function TeamMessageImage({ id, keyValue }: { id: string; keyValue: string }) {
  const [url, setUrl] = useState('');
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    let objectUrl = '';
    const controller = new AbortController();
    fetch('/portal-admin/messages/' + encodeURIComponent(id) + '/image', {
      headers: { 'X-Admin-Key': keyValue }, signal: controller.signal,
    }).then(response => {
      if (!response.ok) throw new Error('Image unavailable');
      return response.blob();
    }).then(blob => {
      if (active) { objectUrl = URL.createObjectURL(blob); setUrl(objectUrl); }
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [id, keyValue]);
  if (failed) return <small>Image unavailable.</small>;
  return url ? <a href={url} target="_blank" rel="noreferrer"><img className="message-image" src={url} alt="Client message attachment" /></a> : <small>Loading image…</small>;
}

function ClientTableRow({ client, projects, busy, onProject, onEditProject, onStatus, onDeleteProject, onEditClient, onDeleteClient }: {
  client: TeamWorkspace['users'][number]; projects: StaffProject[]; busy: boolean;
  onProject: (id: string) => void; onEditProject: (id: string) => void; onStatus: (id: string) => void;
  onDeleteProject: (id: string, name: string) => void; onEditClient: () => void; onDeleteClient: () => void;
}) {
  const [selectedId, setSelectedId] = useState('');
  const project = projects.find(p => p.id === selectedId) ?? projects[0];
  return <tr className="client-table-row">
    <td><a className="text-link" href={'#/team/clients/' + encodeURIComponent(client.id)}><strong>{client.name}</strong></a><small>{client.email}</small></td>
    <td><small>{loginDateLabel(client.lastLoginAt)}</small></td>
    <td>{project ? <>
      {projects.length > 1 ? <select aria-label={'Projects for ' + client.name} value={project.id} onChange={e => setSelectedId(e.target.value)}>
        {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select> : <button className="text-link" onClick={() => onProject(project.id)}>{project.name} →</button>}
      <small>{project.status} · {formatDate(project.target)}</small>
      {projects.length > 1 && <button className="text-link" onClick={() => onProject(project.id)}>Open project →</button>}
    </> : <small>No projects</small>}</td>
    <td><details className="row-actions"><summary>Actions</summary><div onClick={e => { e.currentTarget.closest('details')?.removeAttribute('open'); }}>
      {project && <><button disabled={busy} onClick={() => onEditProject(project.id)}>Edit project</button>
        <button disabled={busy} onClick={() => onStatus(project.id)}>Change status</button>
        <button disabled={busy} className="danger-text" onClick={() => onDeleteProject(project.id, project.name)}>Delete project</button></>}
      <button disabled={busy} onClick={onEditClient}>Edit client</button>
      <button disabled={busy} className="danger-text" onClick={onDeleteClient}>Delete client</button>
    </div></details></td>
  </tr>;
}

function TeamInbox({ workspace, keyValue, run, refresh, initialProject }: { workspace: TeamWorkspace; keyValue: string; run: Action; refresh: () => Promise<void>; initialProject: string }) {
  const [selected, setSelected] = useState('');
  const [search, setSearch] = useState('');
  const [messageSearch, setMessageSearch] = useState('');
  const [matchIndex, setMatchIndex] = useState(0);
  const openedInitial = useRef('');
  const attemptedRead = useRef('');
  const [readError, setReadError] = useState('');
  const read = new Set(workspace.teamReadMessageIds);
  const project = workspace.projects.find(p => p.id === selected);
  const query = search.trim().toLowerCase();
  const threads = workspace.projects.filter(p => workspace.messages.some(m => m.projectId === p.id))
    .sort((a, b) => {
      const last = (id: string) => workspace.messages.filter(m => m.projectId === id).slice(-1)[0]?.time ?? '';
      return last(b.id).localeCompare(last(a.id));
    }).filter(p => [p.name, workspace.users.find(u => u.id === p.userId)?.name ?? '',
      workspace.users.find(u => u.id === p.userId)?.email ?? ''].join(' ').toLowerCase().includes(query)
      || workspace.messages.some(m => m.projectId === p.id && m.text.toLowerCase().includes(query)));
  const messages = workspace.messages.filter(m => m.projectId === selected);
  const localQuery = messageSearch.trim().toLowerCase();
  const matches = localQuery ? messages.filter(m => m.text.toLowerCase().includes(localQuery)) : [];
  const activeMatch = matches.length ? matches[matchIndex % matches.length] : undefined;
  const mutate: MessageMutation = async (path, method, data) => {
    await teamRequest(keyValue, path, method, data); await refresh();
  };
  const unreadKey = messages.filter(m => m.author === 'You' && !read.has(m.id)).map(m => m.id).join(',');
  async function markConversationRead() {
    if (!unreadKey) return;
    attemptedRead.current = unreadKey; setReadError('');
    try {
      await Promise.all(unreadKey.split(',').map(id => teamRequest(keyValue, '/messages/' + id + '/read', 'POST')));
      await refresh();
    } catch { setReadError('Could not mark messages as read. Please retry.'); }
  }
  useEffect(() => {
    const markVisible = () => {
      if (document.visibilityState === 'visible' && unreadKey && attemptedRead.current !== unreadKey) void markConversationRead();
    };
    markVisible();
    document.addEventListener('visibilitychange', markVisible);
    return () => document.removeEventListener('visibilitychange', markVisible);
  }, [unreadKey, keyValue, refresh]);
  async function open(id: string) {
    if (selected === id) { setSelected(''); return; }
    setSelected(id);
    setMessageSearch(query && workspace.messages.some(m => m.projectId === id && m.text.toLowerCase().includes(query)) ? search.trim() : '');
    setMatchIndex(0); setReadError('');
    try { await refresh(); } catch { /* The workspace will retry on the next poll. */ }
  }
  useEffect(() => {
    if (initialProject && openedInitial.current !== initialProject) {
      openedInitial.current = initialProject; void open(initialProject);
    }
  }, [initialProject]);
  return <section className="panel team-inbox"><h2>Messages</h2>
    <label className="field">Search conversations<input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Client, project, email or message text" /></label>
    {!threads.length && <p className="muted">No matching conversations.</p>}
    <div className="inbox-threads">{threads.map(p => {
      const unread = workspace.messages.filter(m => m.projectId === p.id && m.author === 'You' && !read.has(m.id)).length;
      const clientName = workspace.users.find(u => u.id === p.userId)?.name ?? 'Client';
      const matchedMessage = query ? workspace.messages.find(m => m.projectId === p.id && m.text.toLowerCase().includes(query)) : undefined;
      const matchStart = matchedMessage ? Math.max(0, matchedMessage.text.toLowerCase().indexOf(query) - 35) : 0;
      return <div key={p.id} className={'inbox-thread-row ' + (selected === p.id ? 'chosen' : '')}>
        <button aria-expanded={selected === p.id} className="inbox-thread" onClick={() => void open(p.id)}>
        <span><strong>{clientName}</strong><small>{p.name}</small>{matchedMessage && <small className="search-excerpt">
          {matchStart > 0 && '…'}<HighlightText text={matchedMessage.text.slice(matchStart, matchStart + 120)} query={search} />{matchedMessage.text.length > matchStart + 120 && '…'}
        </small>}</span>
        {!!unread && <span className="unread-count">{unread} new</span>}
      </button></div>;
    })}</div>
    {project && <div className="inbox-detail"><h3>{project.name}</h3>
      {readError && <p className="error" role="alert">{readError}</p>}
      {unreadKey && <button className="button secondary compact" onClick={() => void markConversationRead()}>Mark new messages as read</button>}
      <ChatSearch value={messageSearch} onChange={value => { setMessageSearch(value); setMatchIndex(0); }}
        count={matches.length} index={matchIndex} onNavigate={setMatchIndex} />
      <TeamConversation messages={messages} keyValue={keyValue} mutate={mutate} search={messageSearch} focusedId={activeMatch?.id} />
      <ClearConversation projectId={project.id} mutate={mutate} />
      <TeamMessageComposer key={project.id} onSend={(text, image) => run(
        () => teamRequest(keyValue, '/projects/' + project.id + '/messages', 'POST', { text, image }), 'Message sent.')} />
    </div>}
  </section>;
}

function TableAction({ kind, label, onClick, disabled }: {
  kind: 'edit' | 'delete' | 'status'; label: string; onClick: () => void; disabled?: boolean;
}) {
  return <button type="button" className={'table-action ' + kind} onClick={onClick} disabled={disabled}>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {kind === 'edit' ? <><path d="m15 5 4 4M4 20l4.5-1 12-12a2.8 2.8 0 0 0-4-4l-12 12L4 20Z" /></>
        : kind === 'status' ? <><path d="M20 7H4m0 0 4-4M4 7l4 4m-4 6h16m0 0-4-4m4 4-4 4" /></>
        : <><path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7" /></>}
    </svg>{label}
  </button>;
}

function StatusEditor({ project, keyValue, onSaved, onCancel }: {
  project: StaffProject; keyValue: string; onSaved: () => void; onCancel: () => void;
}) {
  const [status, setStatus] = useState(project.status);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError('');
    if (!confirmCancellation(status, project)) { setBusy(false); return; }
    try {
      const path = '/projects/' + encodeURIComponent(project.id);
      try {
        await teamRequest(keyValue, path + '/status', 'PATCH', { status });
      } catch (err) {
        // A previous server version may only expose the project settings endpoint.
        if (!(err instanceof Error) || !['Not Found', 'The request could not be completed (HTTP 404).'].includes(err.message)) throw err;
        const workspace = await teamRequest<TeamWorkspace>(keyValue, '/workspace');
        const current = workspace.projects.find(p => p.id === project.id);
        if (!current) throw new Error('Project no longer exists. Refresh the workspace.');
        await teamRequest(keyValue, path, 'PATCH', {
          status, target: current.target, milestone: current.milestone,
        });
      }
      onSaved();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not change status.'); }
    finally { setBusy(false); }
  }
  return <form className="panel team-form conversion-form" onSubmit={submit}>
    <div className="current-status"><span>Current status</span><TeamStatus status={project.status} /></div>
    <small>{project.statusChangedAt ? 'Last status change · ' + activityDate(project.statusChangedAt) : 'No status change date recorded'}</small>
    <p className="muted">The client will see the new status in project details and updates.</p>
    <label className="field">Project status<select value={status} onChange={e => setStatus(e.target.value as StaffProject['status'])}>
      {statuses.map(s => <option key={s} disabled={s === 'Confirmed' && !project.booking}>{s}</option>)}
    </select></label>
    {!project.booking && <small>Confirm a booking first to use Confirmed.</small>}
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions"><button className="button primary" disabled={busy || status === project.status}>Save status</button>
      <button type="button" className="button secondary" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </form>;
}

function EditPanel({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return <section className="team-edit-panel">
    <button type="button" className="team-edit-toggle" aria-expanded="true" onClick={onClose}>
      <span>{title}</span><span aria-hidden="true">−</span>
    </button>
    {children}
  </section>;
}

function ProjectEditor({ project, keyValue, onSaved, onCancel }: {
  project: StaffProject; keyValue: string; onSaved: () => void; onCancel: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    if (!confirmCancellation(value(data, 'status'), project)) return;
    setBusy(true); setError('');
    try {
      await teamRequest(keyValue, '/projects/' + encodeURIComponent(project.id), 'PATCH', {
        name: value(data, 'name'), service: value(data, 'service'),
        status: value(data, 'status'), target: value(data, 'target'), milestone: value(data, 'milestone'),
      });
      onSaved();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not update project.'); }
    finally { setBusy(false); }
  }
  return <form className="panel team-form conversion-form" onSubmit={submit}>
    <h3>Edit project</h3>
    <label className="field">Project name<input name="name" defaultValue={project.name} maxLength={150} required /></label>
    <label className="field">Service<select name="service" defaultValue={project.service}>{services.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
    <label className="field">Status<select name="status" defaultValue={project.status}>{statuses.filter(s => s !== 'Confirmed' || !!project.booking).map(s => <option key={s}>{s}</option>)}</select></label>
    <label className="field">Target date<input name="target" type="date" defaultValue={project.target} required /></label>
    <label className="field">Next milestone<input name="milestone" defaultValue={project.milestone} maxLength={200} required /></label>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions"><button className="button primary" disabled={busy}>Save project</button>
      <button className="button secondary" type="button" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </form>;
}

function ClientEditor({ client, keyValue, onSaved, onCancel }: {
  client: TeamWorkspace['users'][number]; keyValue: string; onSaved: () => void; onCancel: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const name = value(data, 'name'), email = value(data, 'email');
    if (email.toLowerCase() !== client.email.toLowerCase() &&
      !window.confirm('Changing the email signs the client out and invalidates existing invitation and reset links. Continue?')) return;
    setBusy(true); setError('');
    try {
      await teamRequest(keyValue, '/users/' + encodeURIComponent(client.id), 'PATCH', { name, email });
      onSaved();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not update client.'); }
    finally { setBusy(false); }
  }
  return <form className="panel team-form conversion-form" onSubmit={submit}>
    <h3>Edit client</h3>
    <label className="field">Name<input name="name" defaultValue={client.name} maxLength={100} required /></label>
    <label className="field">Email<input name="email" type="email" defaultValue={client.email} maxLength={254} required /></label>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions"><button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save client'}</button>
      <button className="button secondary" type="button" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </form>;
}

function CreateBookingFields({ enabled, onChange, defaultTime = '' }: {
  enabled: boolean; onChange: (enabled: boolean) => void; defaultTime?: string;
}) {
  const zone = useBookingZone();
  return <div className="ledger-documents">
    <label className="check-field"><input type="checkbox" checked={enabled} onChange={e => onChange(e.target.checked)} />
      Reserve target date when creating project</label>
    {enabled ? <><p className="muted">This confirms the project and adds the target date to the calendar · {zone || 'Loading time zone…'}</p>
      <label className="field">Booking time<input name="bookingTime" type="time" step="60" defaultValue={defaultTime} required /></label></>
      : <p className="muted">The project will be created without a calendar reservation.</p>}
  </div>;
}

function ConvertInquiry({ clientId, inquiry, keyValue, onCancel, onCreated }: {
  clientId: string; inquiry: ClientDetail['inquiries'][number]; keyValue: string;
  onCancel: () => void; onCreated: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [reserve, setReserve] = useState(!!(inquiry.bookingDate && inquiry.bookingTime));
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const data = new FormData(e.currentTarget);
    setBusy(true); setError('');
    try {
      await teamRequest(keyValue, `/clients/${encodeURIComponent(clientId)}/inquiries/${encodeURIComponent(inquiry.id)}/project`, 'POST', {
        name: value(data, 'name'), status: reserve ? 'Confirmed' : value(data, 'status'), target: value(data, 'target'), milestone: value(data, 'milestone'),
        booking: reserve ? { date: value(data, 'target'), time: value(data, 'bookingTime') } : null,
      });
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not create project.'); setBusy(false); return; }
    onCreated();
  }
  return <form className="panel team-form conversion-form" onSubmit={submit}>
    <h3>Review project details</h3><p className="muted">The client and service come from this inquiry.</p>
    <label className="field">Project name<input name="name" maxLength={150} defaultValue={serviceLabel(inquiry.service as Service) + ' project'} required /></label>
    <label className="field">Status<select name="status" defaultValue="Planning" disabled={reserve}>{statuses.filter(s => s !== 'Confirmed' && s !== 'Cancelled').map(s => <option key={s}>{s}</option>)}</select></label>
    <label className="field">Target date<input name="target" type="date" defaultValue={inquiry.bookingDate ?? inquiry.eventDate ?? ''} required /></label>
    <CreateBookingFields enabled={reserve} onChange={setReserve} defaultTime={inquiry.bookingTime ?? ''} />
    <label className="field">Next milestone<input name="milestone" maxLength={200} defaultValue="Project briefing" required /></label>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions"><button className="button primary" disabled={busy}>{busy ? 'Creating…' : 'Create project'}</button>
      <button type="button" className="button secondary" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </form>;
}

function ClientProfile({ clientId, keyValue, onBack, onProject, onChanged }: {
  clientId: string; keyValue: string; onBack: () => void; onProject: (id: string) => void; onChanged: () => void;
}) {
  const [detail, setDetail] = useState<ClientDetail | null>(null);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [converting, setConverting] = useState('');
  const [notice, setNotice] = useState('');
  const [editing, setEditing] = useState(false);
  const [messageProject, setMessageProject] = useState('');
  const activeProjectId = detail?.projects.find(p => p.id === messageProject)?.id ?? detail?.projects[0]?.id ?? '';
  useEffect(() => {
    let active = true;
    setDetail(null); setError('');
    teamRequest<ClientDetail>(keyValue, '/clients/' + encodeURIComponent(clientId))
      .then(data => { if (active) setDetail(data); })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Unable to load client.'); });
    return () => { active = false; };
  }, [clientId, keyValue, refresh]);
  return <div className="client-profile">
    <div className="profile-actions"><a className="text-link" href="#/team" onClick={onBack}><Icon name="back" size={16} /> Clients</a>
      <button className="button secondary compact" onClick={() => setRefresh(n => n + 1)}>Refresh</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="success-text" role="status">{notice}</p>}
    {!detail && !error && <p role="status">Loading client profile…</p>}
    {detail && <>
      <section className="panel profile-header"><div className="profile-identity">
        <span className="profile-avatar">{detail.client.name.trim().split(/\s+/).slice(0, 2).map(s => s[0]).join('').toUpperCase()}</span>
        <div><p className="eyebrow">Client profile</p><h1>{detail.client.name}</h1><a className="text-link" href={'mailto:' + detail.client.email}>{detail.client.email}</a></div>
      </div><div className="profile-login"><small>Last login</small><strong>{loginDateLabel(detail.client.lastLoginAt)}</strong></div></section>
      {editing ? <ClientEditor client={detail.client} keyValue={keyValue} onCancel={() => setEditing(false)}
        onSaved={() => { setEditing(false); setNotice('Client updated.'); setRefresh(n => n + 1); onChanged(); }} />
        : <div className="actions"><button className="button secondary" onClick={() => setEditing(true)}>Edit client</button></div>}
      {detail.client.invitationPending && <section className="panel profile-section">
        <h2>Account invitation</h2><p className="muted">This client has not activated their account.</p>
        <button className="button secondary" onClick={async () => {
          try {
            const result = await teamRequest<{ emailSent: boolean; inviteUrl: string }>(keyValue, '/users/' + clientId + '/invite', 'POST');
            setNotice((result.emailSent ? 'Invitation emailed. ' : 'Email not sent. Share this private link. ') + result.inviteUrl);
          } catch (err) { setError(err instanceof Error ? err.message : 'Invitation failed.'); }
        }}>Issue new invitation</button>
      </section>}
      <div className="profile-stats"><div><small>Assigned projects</small><strong>{detail.projects.length}</strong></div><div><small>Matching inquiries</small><strong>{detail.inquiries.length}</strong></div></div>
      <section className="panel profile-section"><h2>Projects</h2>
        {!detail.projects.length && <p className="muted">No projects assigned.</p>}
        {detail.projects.map(p => <div className="profile-entry" key={p.id}><div><p className="eyebrow">{serviceLabel(p.service)}</p>
          <h3>{p.name}</h3><p className="muted">{p.status} · Target {formatDate(p.target)}</p>
          <time>Created · {activityDate(p.createdAt)}</time></div><button className="button secondary compact" onClick={() => onProject(p.id)}>Open project <Icon name="arrow" size={16} /></button></div>)}
      </section>
      {activeProjectId && <section className="panel profile-section">
        <h2>Message client</h2>
        <label className="field">Project<select value={activeProjectId} onChange={e => setMessageProject(e.target.value)}>
          {detail.projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select></label>
        {(() => {
          const mutate: MessageMutation = async (path, method, data) => {
            await teamRequest(keyValue, path, method, data); setRefresh(n => n + 1); onChanged();
          };
          return <><TeamConversation messages={detail.messages.filter(m => m.projectId === activeProjectId)} keyValue={keyValue} mutate={mutate} />
            <ClearConversation projectId={activeProjectId} mutate={mutate} /></>;
        })()}
        <TeamMessageComposer key={activeProjectId} onSend={async (text, image) => {
          await teamRequest(keyValue, '/projects/' + encodeURIComponent(activeProjectId) + '/messages', 'POST', { text, image });
          setNotice('Message sent.'); setRefresh(n => n + 1); onChanged(); return true;
        }} />
      </section>}
      <section className="panel profile-section"><h2>Inquiry history</h2><p className="muted">Requests matched by email address. Email ownership is not verified for public inquiries.</p>
        {!detail.inquiries.length && <p className="muted">No matching inquiries.</p>}
        {detail.inquiries.map(i => <div className="profile-entry" key={i.id}><div><p className="eyebrow">{serviceLabel(i.service as Service)}</p>
          <h3>Project inquiry</h3><p className="profile-message">{i.message}</p><time>Received · {activityDate(i.createdAt)}</time>
          {i.eventDate && <small>Requested project date · {formatDate(i.eventDate)}</small>}
          {i.bookingDate && i.bookingTime && <small>Preferred booking · {i.bookingDate} {i.bookingTime}</small>}
          {i.projectId ? <button className="button secondary compact" onClick={() => onProject(i.projectId!)}>Open project <Icon name="arrow" size={16} /></button>
            : converting !== i.id && <button className="button secondary compact" onClick={() => { setConverting(i.id); setNotice(''); }}>Create project</button>}
          {converting === i.id && <ConvertInquiry clientId={clientId} inquiry={i} keyValue={keyValue} onCancel={() => setConverting('')}
            onCreated={() => { setConverting(''); setNotice('Project created.'); setRefresh(n => n + 1); onChanged(); }} />}
          </div></div>)}
      </section>
    </>}
  </div>;
}

function TeamBrand() {
  return <div className="sidebar-brand"><span className="brand-mark"><img src="/static/images/webshoot-inc-logo.png" alt="" /></span><span><strong>Webshoot Inc.</strong><small>Team workspace</small></span></div>;
}

function TeamLogin({ signIn }: { signIn: (key: string) => Promise<void> }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); const key = value(new FormData(e.currentTarget), 'key');
    setBusy(true); setError('');
    try { await signIn(key); } catch (err) { setError(err instanceof Error ? err.message : 'Access denied.'); }
    finally { setBusy(false); }
  }
  return <main className="login-page"><form className="panel login-panel" onSubmit={submit}>
    <TeamBrand /><h1>Team access</h1><p className="subtitle">Enter the admin key to manage clients and projects.</p>
    <label className="field">Admin key<input name="key" type="password" autoComplete="off" required /></label>
    {error && <p role="alert" className="error">{error}</p>}
    <button className="button primary" disabled={busy}>{busy ? 'Checking…' : 'Open workspace'}</button>
    <p className="muted"><a href="#/overview" className="text-link">Client portal</a></p>
  </form></main>;
}

function CreateClient({ keyValue, run }: { keyValue: string; run: Action }) {
  const [manual, setManual] = useState(false);
  const [result, setResult] = useState<{ emailSent: boolean; inviteUrl: string } | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); const form = e.currentTarget; const data = new FormData(form);
    setResult(null);
    const ok = await run(async () => {
      const identity = { name: value(data, 'name'), email: value(data, 'email') };
      if (manual) return teamRequest(keyValue, '/users', 'POST', { ...identity, password: String(data.get('password')) });
      const invitation = await teamRequest<{ emailSent: boolean; inviteUrl: string }>(keyValue, '/invitations', 'POST', identity);
      setResult(invitation);
      return invitation;
    }, manual ? 'Client account created.' : 'Client invitation created.');
    if (ok) form.reset();
  }
  return <form className="panel request-form team-form" onSubmit={submit}>
    <h2>Create client</h2>
    <label className="field">Name<input name="name" maxLength={100} required /></label>
    <label className="field">Email<input name="email" type="email" maxLength={254} required /></label>
    <label className="check-field"><input type="checkbox" checked={manual} onChange={e => setManual(e.target.checked)} /><span>Set password manually</span></label>
    {manual && <label className="field">Initial password<input name="password" type="password" minLength={12} maxLength={256} autoComplete="new-password" required /></label>}
    <button className="button primary">{manual ? 'Create client' : 'Create invitation'}</button>
    {result && <div role="status"><p>{result.emailSent ? 'Invitation emailed.' : 'Email was not sent. Share this private link securely.'}</p>
      <label className="field">Invitation link · valid for 24 hours<input readOnly value={result.inviteUrl} onFocus={e => e.currentTarget.select()} /></label></div>}
  </form>;
}

function CreateProject({ keyValue, workspace, run }: { keyValue: string; workspace: TeamWorkspace; run: Action }) {
  const [reserve, setReserve] = useState(true);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); const form = e.currentTarget; const data = new FormData(form);
    const ok = await run(() => teamRequest(keyValue, '/projects', 'POST', {
      user_id: value(data, 'client'), name: value(data, 'name'), service: value(data, 'service'),
      status: reserve ? 'Confirmed' : value(data, 'status'), target: value(data, 'target'), milestone: value(data, 'milestone'),
      booking: reserve ? { date: value(data, 'target'), time: value(data, 'bookingTime') } : null,
    }), 'Project created.');
    if (ok) { form.reset(); setReserve(true); }
  }
  return <form className="panel request-form team-form" onSubmit={submit}>
    <h2>Create project</h2>
    <label className="field">Client<select name="client" required defaultValue=""><option value="" disabled>Select client</option>{workspace.users.map(u => <option key={u.id} value={u.id}>{u.name} · {u.email}</option>)}</select></label>
    <label className="field">Project name<input name="name" maxLength={150} required /></label>
    <label className="field">Service<select name="service">{services.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
    <label className="field">Status<select name="status" defaultValue="Planning" disabled={reserve}>{statuses.filter(s => s !== 'Confirmed' && s !== 'Cancelled').map(s => <option key={s}>{s}</option>)}</select></label>
    <label className="field">Target date<input name="target" type="date" required /></label>
    <CreateBookingFields enabled={reserve} onChange={setReserve} />
    <label className="field">Next milestone<input name="milestone" maxLength={200} required /></label>
    <button className="button primary" disabled={!workspace.users.length}>Create project</button>
  </form>;
}

function ProjectManager({ project, keyValue, run, messages }: { project: StaffProject; keyValue: string; run: Action; messages: Message[] }) {
  const bookingZone = useBookingZone();
  const [files, setFiles] = useState<PortalFile[]>([]);
  const [fileError, setFileError] = useState('');
  const [messageDraft, setMessageDraft] = useState('');
  const messagePanel = useRef<HTMLElement>(null);
  function useAssistantDraft(draft: string) {
    if (messageDraft.trim() && messageDraft.trim() !== draft && !window.confirm('Replace the current message draft with the AI draft?')) return false;
    setMessageDraft(draft);
    messagePanel.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    messagePanel.current?.querySelector('textarea')?.focus({ preventScroll: true });
    return true;
  }
  async function loadFiles() {
    try { setFiles(await teamRequest<PortalFile[]>(keyValue, '/projects/' + project.id + '/files')); setFileError(''); }
    catch (err) { setFileError(err instanceof Error ? err.message : 'Unable to load files.'); }
  }
  useEffect(() => {
    void loadFiles();
    const timer = window.setInterval(() => void loadFiles(), 20000);
    return () => window.clearInterval(timer);
  }, [project.id, keyValue]);
  async function edit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); const data = new FormData(e.currentTarget);
    if (!confirmCancellation(value(data, 'status'), project)) return;
    await run(() => teamRequest(keyValue, '/projects/' + project.id, 'PATCH', {
      name: value(data, 'name'), service: value(data, 'service'),
      status: value(data, 'status'), target: value(data, 'target'), milestone: value(data, 'milestone'),
    }), 'Project updated.');
  }
  async function approve(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); const data = new FormData(e.currentTarget);
    await run(() => teamRequest(keyValue, '/projects/' + project.id + '/booking', 'POST', {
      date: value(data, 'date'), time: value(data, 'time'),
    }), 'Project approved and time reserved.');
  }
  async function update(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); const form = e.currentTarget; const data = new FormData(form);
    const ok = await run(() => teamRequest(keyValue, '/projects/' + project.id + '/updates', 'POST', {
      title: value(data, 'title'), detail: value(data, 'detail'),
    }), 'Client update published.');
    if (ok) form.reset();
  }
  async function message(text: string, image?: string) {
    return run(() => teamRequest(keyValue, '/projects/' + project.id + '/messages', 'POST', { text, image }), 'Message sent.');
  }
  async function upload(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); const form = e.currentTarget; const file = new FormData(form).get('file');
    if (!(file instanceof File) || !file.size) return;
    if (file.size > 10 * 1024 * 1024) { setFileError('File must be 10 MB or smaller.'); return; }
    const ok = await run(() => teamRequest(keyValue, '/projects/' + project.id + '/files?name=' + encodeURIComponent(file.name), 'POST', file), 'File shared with client.');
    if (ok) { form.reset(); await loadFiles(); }
  }
  return <div className="team-manager">
    <TeamTeasers key={project.id} projectId={project.id} keyValue={keyValue} />
    <ProjectAssistant key={'assistant-' + project.id} projectId={project.id} keyValue={keyValue} onUseDraft={useAssistantDraft} />
    <section className="panel team-form"><h2>Booking approval</h2>
      {project.booking ? <><p className="muted">Reserved · {project.booking.date} at {project.booking.time} · {project.booking.timeZone}</p>
        <button className="button secondary" onClick={() => {
          if (window.confirm('Release this reservation? The time will become available for other requests.'))
            void run(() => teamRequest(keyValue, '/projects/' + project.id + '/booking', 'DELETE'), 'Reservation released.');
        }}>Release reservation</button></> : <form onSubmit={approve}>
        <p className="muted">Reserve one exact time for this project · {bookingZone || 'Loading time zone…'}</p>
        <label className="field">Booking date<input name="date" type="date" required /></label>
        <label className="field">Booking time<input name="time" type="time" step="60" required /></label>
        <button className="button primary" disabled={!bookingZone}>Approve &amp; reserve</button>
      </form>}
    </section>
    <form className="panel team-form" onSubmit={edit}><h2>Project settings</h2>
      <label className="field">Project name<input name="name" defaultValue={project.name} maxLength={150} required /></label>
      <label className="field">Service<select name="service" defaultValue={project.service}>{services.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
      <label className="field">Status<select name="status" defaultValue={project.status}>{statuses.filter(s => s !== 'Confirmed' || !!project.booking).map(s => <option key={s}>{s}</option>)}</select></label>
      <label className="field">Target date<input name="target" type="date" defaultValue={project.target} required /></label>
      <label className="field">Next milestone<input name="milestone" defaultValue={project.milestone} maxLength={200} required /></label>
      <button className="button primary">Save settings</button>
    </form>
    <form className="panel team-form" onSubmit={update}><h2>Publish update</h2>
      <label className="field">Title<input name="title" maxLength={150} required /></label>
      <label className="field">Client-facing details<textarea name="detail" maxLength={4000} required /></label>
      <button className="button primary">Publish update</button>
    </form>
    <section className="panel team-form" ref={messagePanel}><h2>Message client</h2>
      {(() => {
        const mutate: MessageMutation = async (path, method, data) => {
          if (!await run(() => teamRequest(keyValue, path, method, data), 'Conversation updated.')) throw new Error('Could not update conversation.');
        };
        return <><TeamConversation messages={messages.filter(m => m.projectId === project.id)} keyValue={keyValue} mutate={mutate} />
          <ClearConversation projectId={project.id} mutate={mutate} /></>;
      })()}
      <TeamMessageComposer onSend={message} draft={messageDraft} onDraftChange={setMessageDraft} />
    </section>
    <section className="panel team-form"><h2>Project files</h2>
      <form onSubmit={upload}><label className="field">PDF, PNG, JPEG or ZIP up to 10 MB<input type="file" name="file" accept=".pdf,.png,.jpg,.jpeg,.zip" required /></label><button className="button primary">Share file</button></form>
      {fileError && <p className="error" role="alert">{fileError}</p>}
      {files.map(f => <div className="file-row" key={f.id}><span className="file-info"><strong>{f.name}</strong><small>{f.size}</small></span><button className="button secondary compact" onClick={() => void teamDownload(keyValue, f).catch(err => setFileError(err.message))}>Download</button></div>)}
    </section>
  </div>;
}

export function TeamConsole({ clientId, showMessages = false }: { clientId?: string; showMessages?: boolean }) {
  const [keyValue, setKeyValue] = useState('');
  const [workspace, setWorkspace] = useState<TeamWorkspace | null>(null);
  const [section, setSection] = useState<'overview' | 'projects' | 'calendar' | 'reports' | 'inventory' | 'accounting' | 'opportunities' | 'clients' | 'messages' | 'client' | 'create'>(showMessages ? 'messages' : 'overview');
  useEffect(() => { if (showMessages) setSection('messages'); }, [showMessages]);
  const [inboxProject, setInboxProject] = useState('');
  const [statusFilter, setStatusFilter] = useState<Status | ''>('');
  const [clientSearch, setClientSearch] = useState('');
  const [editingClient, setEditingClient] = useState('');
  const [editingProject, setEditingProject] = useState('');
  const [changingStatus, setChangingStatus] = useState('');
  const [loginYear, setLoginYear] = useState('');
  const [loginDate, setLoginDate] = useState('');
  const [projectSearch, setProjectSearch] = useState('');
  const [projectDate, setProjectDate] = useState('');
  const [projectYear, setProjectYear] = useState('');
  const [dateField, setDateField] = useState<'target' | 'created'>('target');
  const [selected, setSelected] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [connected, setConnected] = useState(true);
  useEffect(() => {
    if (!keyValue || busy) return;
    let active = true, fetching = false;
    const timer = window.setInterval(async () => {
      if (fetching) return;
      fetching = true;
      try {
        const data = await teamRequest<TeamWorkspace>(keyValue, '/workspace');
        if (active) { setWorkspace(data); setConnected(true); }
      } catch { if (active) setConnected(false); }
      finally { fetching = false; }
    }, 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [keyValue, busy]);
  async function signIn(key: string) {
    const data = await teamRequest<TeamWorkspace>(key, '/workspace');
    setKeyValue(key); setWorkspace(data);
  }
  async function refreshMessages() {
    setWorkspace(await teamRequest<TeamWorkspace>(keyValue, '/workspace'));
  }
  const run: Action = async (operation, message) => {
    setBusy(true); setError(''); setNotice('');
    try {
      await operation();
      setNotice(message);
      try { setWorkspace(await teamRequest<TeamWorkspace>(keyValue, '/workspace')); }
      catch { setError('Saved, but the workspace could not refresh. Sign out and reopen it to refresh.'); }
      return true;
    } catch (err) { setError(err instanceof Error ? err.message : 'Operation failed.'); return false; }
    finally { setBusy(false); }
  };
  if (!workspace) return <TeamLogin signIn={signIn} />;
  const unreadCount = workspace.messages.filter(m => m.author === 'You' && !workspace.teamReadMessageIds.includes(m.id)).length;
  const project = workspace.projects.find(p => p.id === selected);
  const loginYears = [...new Set(workspace.users.map(u => loginDateKey(u.lastLoginAt).slice(0, 4)).filter(Boolean))].sort().reverse();
  const matchingClients = workspace.users.filter(u => {
    const day = loginDateKey(u.lastLoginAt);
    return [u.name, u.email, ...workspace.projects.filter(p => p.userId === u.id).map(p => p.name)]
      .join(' ').toLowerCase().includes(clientSearch.trim().toLowerCase())
      && (!loginYear || day.startsWith(loginYear + '-')) && (!loginDate || day === loginDate);
  });
  const projectDay = (p: TeamWorkspace['projects'][number]) =>
    dateField === 'target' ? p.target : loginDateKey(p.createdAt ?? null);
  const projectYears = [...new Set(workspace.projects.map(p => projectDay(p).slice(0, 4)).filter(Boolean))].sort().reverse();
  const matchingProjects = workspace.projects.filter(p => {
    const client = workspace.users.find(u => u.id === p.userId);
    const text = [p.name, client?.name, client?.email].join(' ').toLowerCase();
    const day = projectDay(p);
    return (!statusFilter || p.status === statusFilter) && text.includes(projectSearch.trim().toLowerCase()) && (!projectDate || day === projectDate)
      && (!projectYear || day.startsWith(projectYear + '-'));
  });
  async function removeProject(id: string, name: string) {
    if (!window.confirm('Permanently delete "' + name + '"? All project files, teasers, messages and reservations will be removed. Download links will stop working.')) return;
    const ok = await run(() => teamRequest(keyValue, '/projects/' + encodeURIComponent(id), 'DELETE'), 'Project deleted.');
    if (ok && selected === id) setSelected('');
  }
  async function removeClient(id: string, name: string) {
    if (!window.confirm('Permanently delete client "' + name + '" and all their projects, files, teasers and messages? This cannot be undone.')) return;
    const ok = await run(() => teamRequest(keyValue, '/users/' + encodeURIComponent(id), 'DELETE'), 'Client and associated projects deleted.');
    if (ok) { setEditingClient(''); if (workspace?.projects.some(p => p.id === selected && p.userId === id)) setSelected(''); }
  }
  return <div className="team-shell">
    <header className="team-header"><TeamBrand /><div className="actions"><a href="#/overview" className="button secondary">Client portal</a><button className="button secondary" onClick={() => { setKeyValue(''); setWorkspace(null); setSelected(''); setSection('overview'); setInboxProject(''); setStatusFilter(''); setNotice(''); setError(''); }}>Sign out</button></div></header>
    <main className="content">
      {clientId ? <ClientProfile clientId={clientId} keyValue={keyValue}
        onBack={() => setSection('clients')} onProject={id => { setSelected(id); setSection('projects'); window.location.hash = '/team'; }}
        onChanged={() => { void teamRequest<TeamWorkspace>(keyValue, '/workspace').then(setWorkspace).catch(() => setConnected(false)); }} /> : <>
      <div className="page-heading"><div><p className="eyebrow">Webshoot Inc.</p><h1>Team workspace</h1><p className="subtitle">Manage client accounts and projects.</p></div><span className={'live-status ' + (connected ? 'live' : 'reconnecting')} role="status">{connected ? 'Auto-refresh on' : 'Refresh interrupted'}</span></div>
      <div className="filters">{(['overview', 'projects', 'calendar', 'opportunities', 'reports', 'inventory', 'accounting', 'clients', 'messages', 'client', 'create'] as const).map((s, i) => <button key={s} className={section === s ? 'selected' : ''} onClick={() => { setSection(s); setInboxProject(''); setStatusFilter(''); setNotice(''); setError(''); setChangingStatus(''); setEditingProject(''); setEditingClient(''); }}>{['Overview', 'Projects', 'Calendar', 'AI opportunities', 'Reports', 'Inventory', 'Accounting / Québec', 'Clients', 'Messages', 'Create client', 'Create project'][i]} {s === 'messages' && unreadCount > 0 && <span className="unread-count">{unreadCount}</span>}</button>)}</div>
      {unreadCount > 0 && section !== 'messages' && <div className="inbox-alert" role="status">You have {unreadCount} new {unreadCount === 1 ? 'message' : 'messages'}. <button className="text-link" onClick={() => { setInboxProject(''); setSection('messages'); }}>Open messages →</button></div>}
      {busy && <p role="status">Saving…</p>}{notice && <p className="success-text" role="status">{notice}</p>}{error && <p className="error" role="alert">{error}</p>}
      {section === 'client' && <CreateClient keyValue={keyValue} run={run} />}
      {section === 'reports' && <TeamReports keyValue={keyValue} />}
      {section === 'inventory' && <TeamInventory keyValue={keyValue} />}
      {section === 'accounting' && <TeamAccounting keyValue={keyValue} />}
      {section === 'opportunities' && <TeamOpportunities keyValue={keyValue} users={workspace.users}
        onWorkspaceChanged={() => { void refreshMessages().catch(() => setConnected(false)); }}
        onProject={id => { setStatusFilter(''); setProjectSearch(''); setProjectDate(''); setProjectYear('');
          setSelected(id); setSection('projects'); }} />}
      {section === 'calendar' && <TeamCalendar workspace={workspace} keyValue={keyValue} onProject={id => {
        setStatusFilter(''); setProjectSearch(''); setProjectDate(''); setProjectYear(''); setSelected(id); setSection('projects');
      }} />}
      {section === 'overview' && <TeamDashboard workspace={workspace}
        onStatus={status => { setStatusFilter(status); setProjectSearch(''); setProjectDate(''); setProjectYear(''); setSelected(''); setSection('projects'); }}
        onProject={id => { setStatusFilter(''); setProjectSearch(''); setProjectDate(''); setProjectYear(''); setSelected(id); setSection('projects'); }}
        onMessages={id => { setInboxProject(id ?? ''); setSection('messages'); }} />}
      {section === 'messages' && <TeamInbox workspace={workspace} keyValue={keyValue} run={run} refresh={refreshMessages} initialProject={inboxProject} />}
      {section === 'clients' && <section className="panel team-project-list">
        <h2>Clients ({workspace.users.length})</h2>
        <details className="project-search" open={!!(clientSearch || loginYear || loginDate) || undefined}>
          <summary>Search &amp; filter clients</summary>
        <div className="client-filters">
          <label className="field">Client or project<input type="search" value={clientSearch} onChange={e => setClientSearch(e.target.value)} placeholder="Name, email or project" /></label>
          <label className="field">Last login year<select value={loginYear} onChange={e => { setLoginYear(e.target.value); setLoginDate(''); }}>
            <option value="">All years</option>{loginYears.map(year => <option key={year} value={year}>{year}</option>)}
          </select></label>
          <label className="field">Last login date<input type="date" value={loginDate} onChange={e => { setLoginDate(e.target.value); setLoginYear(''); }} /></label>
          <button className="button secondary" onClick={() => { setClientSearch(''); setLoginYear(''); setLoginDate(''); }}>Clear filters</button>
        </div>
        </details>
        {!workspace.users.length && <p className="muted">No clients yet. Use Create client to add one.</p>}
        {!!matchingClients.length && <div className="client-table-wrap"><table className="client-table">
          <thead><tr><th>Client</th><th>Last login</th><th>Projects</th><th>Actions</th></tr></thead>
          <tbody>{matchingClients.map(u => <ClientTableRow key={u.id} client={u}
            projects={workspace.projects.filter(p => p.userId === u.id)} busy={busy}
            onProject={id => { setSelected(id); setSection('projects'); }}
            onEditProject={id => { setChangingStatus(''); setEditingClient(''); setEditingProject(id); }}
            onStatus={id => { setEditingClient(''); setEditingProject(''); setChangingStatus(id); }}
            onDeleteProject={(id, name) => void removeProject(id, name)}
            onEditClient={() => { setChangingStatus(''); setEditingProject(''); setEditingClient(u.id); }}
            onDeleteClient={() => void removeClient(u.id, u.name)} />)}</tbody>
        </table></div>}
        {workspace.users.filter(u => u.id === editingClient).map(u => <EditPanel key={u.id} title={'Edit client · ' + u.name} onClose={() => setEditingClient('')}>
          <ClientEditor client={u} keyValue={keyValue} onCancel={() => setEditingClient('')}
            onSaved={() => { setEditingClient(''); setNotice('Client updated.'); void teamRequest<TeamWorkspace>(keyValue, '/workspace').then(setWorkspace).catch(() => setConnected(false)); }} />
        </EditPanel>)}
        {workspace.users.length > 0 && !matchingClients.length && <p className="muted">No matching clients.</p>}
      </section>}
      {section === 'create' && <CreateProject keyValue={keyValue} workspace={workspace} run={run} />}
      {section === 'projects' && <>
        <section className="panel team-project-list"><h2>Projects</h2>
          {statusFilter && <div className="actions dashboard-filter"><span>Showing · {statusFilter}</span>
            <button className="button secondary compact" onClick={() => setStatusFilter('')}>Clear status filter</button></div>}
          <details className="project-search">
            <summary>Search &amp; filter projects</summary>
            <div className="client-filters">
              <label className="field">Project or client<input type="search" value={projectSearch} onChange={e => setProjectSearch(e.target.value)} placeholder="Project, client name or email" /></label>
              <label className="field">Date type<select value={dateField} onChange={e => { setDateField(e.target.value as 'target' | 'created'); setProjectDate(''); setProjectYear(''); }}>
                <option value="target">Target date</option><option value="created">Created date</option>
              </select></label>
              <label className="field">Year<select value={projectYear} onChange={e => { setProjectYear(e.target.value); setProjectDate(''); }}>
                <option value="">All years</option>{projectYears.map(y => <option key={y} value={y}>{y}</option>)}
              </select></label>
              <label className="field">Full date<input type="date" value={projectDate} onChange={e => { setProjectDate(e.target.value); setProjectYear(''); }} /></label>
              <button className="button secondary compact" onClick={() => { setProjectSearch(''); setProjectDate(''); setProjectYear(''); setDateField('target'); }}>Clear filters</button>
            </div>
          </details>
          {!workspace.projects.length && <p className="muted">No projects yet. Create a project to begin.</p>}
          {workspace.projects.length > 0 && !matchingProjects.length && <p className="muted">No matching projects.</p>}
          {matchingProjects.map(p => <div key={p.id} className="project-list-entry"><button className={'team-project-row ' + (selected === p.id ? 'chosen' : '')} aria-expanded={selected === p.id} aria-controls={selected === p.id ? "team-project-details" : undefined}
            onClick={() => setSelected(current => current === p.id ? "" : p.id)}>
              <span><strong>{p.name}</strong><small>{workspace.users.find(u => u.id === p.userId)?.name}</small></span>
              <TeamStatus status={p.status} /><span>{formatDate(p.target)} <span aria-hidden="true">{selected === p.id ? "−" : "+"}</span></span>
          </button><div className="table-actions">
              <TableAction kind="edit" label="Edit" disabled={busy} onClick={() => { setChangingStatus(''); setEditingProject(current => current === p.id ? '' : p.id); }} />
              <TableAction kind="status" label="Change status" disabled={busy} onClick={() => { setEditingProject(''); setChangingStatus(current => current === p.id ? '' : p.id); }} />
            <TableAction kind="delete" label="Delete" disabled={busy} onClick={() => void removeProject(p.id, p.name)} />
          </div></div>)}
        </section>
        {project && <div id="team-project-details">
          <div className="project-detail-actions"><button className="button secondary compact" onClick={() => setSelected('')}>Close project details</button></div>
          <ProjectManager key={project.id} project={project} keyValue={keyValue} run={run} messages={workspace.messages} />
        </div>}
      </>}
      {workspace.projects.filter(p => p.id === editingProject).map(p => <EditPanel key={p.id} title={'Edit project · ' + p.name} onClose={() => setEditingProject('')}>
        <ProjectEditor project={p} keyValue={keyValue} onCancel={() => setEditingProject('')}
          onSaved={() => { setEditingProject(''); setNotice('Project updated.'); void teamRequest<TeamWorkspace>(keyValue, '/workspace').then(setWorkspace).catch(() => setConnected(false)); }} />
      </EditPanel>)}
      {workspace.projects.filter(p => p.id === changingStatus).map(p => <EditPanel key={p.id} title={'Change status · ' + p.name} onClose={() => setChangingStatus('')}>
        <StatusEditor project={p} keyValue={keyValue} onCancel={() => setChangingStatus('')}
          onSaved={() => { setChangingStatus(''); setNotice('Project status updated.'); void teamRequest<TeamWorkspace>(keyValue, '/workspace').then(setWorkspace).catch(() => setConnected(false)); }} />
      </EditPanel>)}
      </>}
    </main>
  </div>;
}
