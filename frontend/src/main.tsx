import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Icon } from './icons';
import { ImageAttachment } from './ImageAttachment';
import { ClearConversation } from './MessageControls';
import { ChatThread } from './ChatThread';
import { ChatSearch } from './ChatSearch';
import type { MessageMutation } from './MessageControls';
import { formatDate, formatTimestamp, serviceLabel, services, statuses } from './data';
import type { FileStatus, Message, PortalFile, Project, Service, Status } from './data';
import { submitInquiry, portalRequest, PortalError, uploadProjectFile, encodeMessageImage } from './api';
import type { PortalUser, Workspace } from './api';
import { TeamConsole } from './TeamConsole';
import { TeaserReviews, DeliveryPage } from './TeaserReview';
import { AccountAccess } from './AccountAccess';
import { useBookingZone } from './booking';
import './style.css';

type Page = 'overview' | 'projects' | 'files' | 'messages' | 'account' | 'notifications' | 'request' | 'reviews';
const navigation: { page: Page; label: string; icon: string }[] = [
  { page: 'overview', label: 'Overview', icon: 'grid' },
  { page: 'request', label: 'Start a Project', icon: 'plus' },
  { page: 'projects', label: 'My projects', icon: 'folder' },
  { page: 'files', label: 'Files', icon: 'file' },
  { page: 'reviews', label: 'Teaser reviews', icon: 'video' },
  { page: 'messages', label: 'Messages', icon: 'message' },
  { page: 'account', label: 'Account', icon: 'user' },
];
function go(path: string) { window.location.hash = '/' + path; }
function BrandMark() {
  return <span className="brand-mark"><img src="/static/images/webshoot-inc-logo.png" alt="" /></span>;
}
function currentPath() { return window.location.hash.replace(/^#\/?/, '') || 'overview'; }
function Badge({ status }: { status: Status | FileStatus }) {
  const tone = status === 'Cancelled' ? 'red' : status === 'In progress' || status === 'Ready' || status === 'Completed' ? 'green' : status === 'Awaiting feedback' || status === 'In review' ? 'amber' : 'blue';
  return <span className={'badge ' + tone}><span className="dot" />{status}</span>;
}
function StatusKey({ files = false }: { files?: boolean }) {
  return <div className="status-key"><span className="key-title">Status key</span>{(files ? ['Ready', 'In review', 'Processing'] : statuses).map(s => <Badge key={s} status={s as Status | FileStatus} />)}</div>;
}
function LinkButton({ to, children, icon = 'arrow', secondary = false }: { to: string; children: React.ReactNode; icon?: string; secondary?: boolean }) {
  return <a className={secondary ? 'button secondary' : 'button primary'} href={'#/' + to}>{children}<Icon name={icon} size={17} /></a>;
}
function Heading({ eyebrow, title, subtitle, action }: { eyebrow: string; title: string; subtitle: string; action?: React.ReactNode }) {
  return <div className="page-heading"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="subtitle">{subtitle}</p></div>{action}</div>;
}
function ProjectCard({ project }: { project: Project }) {
  return <a className="project-card" href={'#/project/' + project.id}>
    <div className="card-top"><span className="square-icon"><Icon name={project.service === 'website_design' ? 'web' : project.service === 'music_video' ? 'video' : 'camera'} /></span><Badge status={project.status} /></div>
    <div><p className="small-label">{serviceLabel(project.service)}</p><h3>{project.name}</h3></div>
    <div className="card-bottom"><span><Icon name="clock" size={15} /> {formatDate(project.target)}</span><Icon name="arrow" size={18} /></div>
  </a>;
}
function Overview({ projects, files, messages, user }: { projects: Project[]; files: PortalFile[]; messages: Message[]; user: PortalUser }) {
  return <>
    <Heading eyebrow="Client workspace" title={'Welcome, ' + user.name.split(' ')[0]} subtitle="Here’s what’s happening across your projects." action={<LinkButton to="request" icon="plus">Start a Project</LinkButton>} />
    <div className="summary-strip">
      <div><span>Active projects</span><strong>{projects.filter(p => p.status !== 'Completed' && p.status !== 'Cancelled').length.toString().padStart(2, '0')}</strong></div>
      <div><span>Awaiting feedback</span><strong>{projects.filter(p => p.status === 'Awaiting feedback').length.toString().padStart(2, '0')}</strong></div>
      <div><span>Shared files</span><strong>{files.length.toString().padStart(2, '0')}</strong></div>
    </div>
    <section className="section"><div className="section-heading"><h2>Your projects</h2><a href="#/projects" className="text-link">View all <Icon name="arrow" size={16} /></a></div>
      {projects.length ? <div className="project-grid">{projects.map(p => <ProjectCard key={p.id} project={p} />)}</div> : <Empty title="No projects yet" text="Send a project request to get started." />}
      <StatusKey />
    </section>
    <div className="dashboard-bottom">
      <section className="panel"><div className="section-heading"><h2>Recent activity</h2><Icon name="clock" /></div>
        {!messages.length && <p className="muted">No messages yet.</p>}
        {messages.slice(-4).reverse().map(m => <a className="activity" key={m.id} href={'#/messages/' + m.projectId}><span className="activity-dot" /><span><strong>{projects.find(p => p.id === m.projectId)?.name ?? 'Project'}</strong><small>{m.text}</small><time dateTime={m.time}>{formatTimestamp(m.time)}</time></span></a>)}
      </section>
      <section className="panel"><div className="section-heading"><h2>Next milestones</h2><Icon name="clock" /></div>
        {projects.map(p => <a className="milestone" href={'#/project/' + p.id} key={p.id}><span><strong>{p.milestone}</strong><small>{p.name}</small></span><Icon name="arrow" size={16} /></a>)}
      </section>
    </div>
  </>;
}
function Empty({ title, text }: { title: string; text: string }) { return <div className="empty"><Icon name="folder" size={28} /><h3>{title}</h3><p>{text}</p></div>; }
function Projects({ projects, onChange, onDelete }: {
  projects: Project[]; onChange: (project: Project) => void; onDelete: (id: string) => void;
}) {
  const [filter, setFilter] = useState('All projects');
  const [search, setSearch] = useState('');
  const [date, setDate] = useState('');
  const [amount, setAmount] = useState('');
  const [editing, setEditing] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const visible = projects.filter(p => (filter === 'All projects' || p.status === filter)
    && p.name.toLowerCase().includes(search.trim().toLowerCase())
    && (!date || p.target === date)
    && (!amount || (p.price && Number(p.price.amount) === Number(amount))));
  async function save(e: React.FormEvent<HTMLFormElement>, p: Project) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setBusy(true); setError('');
    try {
      const result = await portalRequest<Project>('/projects/' + encodeURIComponent(p.id), 'PATCH', {
        name: String(data.get('name')).trim(), target: data.get('target'),
      });
      onChange({ ...p, ...result }); setEditing('');
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save project.'); }
    finally { setBusy(false); }
  }
  async function remove(p: Project) {
    if (!window.confirm('Permanently delete "' + p.name + '" and its files, messages, teasers and reservation? Download links will stop working.')) return;
    setBusy(true); setError('');
    try {
      await portalRequest('/projects/' + encodeURIComponent(p.id), 'DELETE');
      onDelete(p.id); if (editing === p.id) setEditing('');
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not delete project.'); }
    finally { setBusy(false); }
  }
  return <><Heading eyebrow="Workspace" title="My projects" subtitle="Track progress and see the next step for each project." action={<LinkButton to="request" icon="plus">Start a Project</LinkButton>} />
    <div className="filters" aria-label="Filter projects">{['All projects', ...statuses].map(s => <button key={s} className={filter === s ? 'selected' : ''} aria-pressed={filter === s} onClick={() => setFilter(s)}>{s}</button>)}</div>
    <details className="project-search"><summary>Search &amp; filter projects</summary>
      <div className="client-filters">
        <label className="field">Project name<input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search project" /></label>
        <label className="field">Target date<input type="date" value={date} onChange={e => setDate(e.target.value)} /></label>
        <label className="field">Amount<input type="number" min="0" step="0.01" value={amount} onChange={e => setAmount(e.target.value)} placeholder="Exact amount" /></label>
        <button className="button secondary compact" onClick={() => { setSearch(''); setDate(''); setAmount(''); setFilter('All projects'); }}>Clear filters</button>
      </div>
    </details>
    <StatusKey />
    {error && <p className="error" role="alert">{error}</p>}
    {visible.length ? <div className="client-project-list">{visible.map(p => <section className="panel client-project-item" key={p.id}>
      <div className="client-project-row">
        <a className="client-project-name" href={'#/project/' + p.id}><strong>{p.name}</strong><small>{serviceLabel(p.service)}</small></a>
        <Badge status={p.status} /><span className="project-meta"><small>Target date</small>{formatDate(p.target)}</span>
        <span className="project-meta"><small>Amount</small>{p.price ? p.price.amount + ' ' + p.price.currency : '—'}</span>
        <div className="table-actions"><button className="button secondary compact" disabled={busy} onClick={() => { setError(''); setEditing(editing === p.id ? '' : p.id); }}>Edit</button>
          <button className="button danger compact" disabled={busy} onClick={() => void remove(p)}>Delete</button></div>
      </div>
      {editing === p.id && <form className="client-project-edit" onSubmit={e => void save(e, p)}>
        <label className="field">Project name<input name="name" defaultValue={p.name} maxLength={150} required /></label>
        <label className="field">Target date<input name="target" type="date" defaultValue={p.target} required /></label>
        <div className="actions"><button className="button primary compact" disabled={busy}>Save</button>
          <button type="button" className="button secondary compact" onClick={() => setEditing('')}>Cancel</button></div>
      </form>}
    </section>)}</div> : <Empty title="No matching projects" text="Change the filters or start a new project." />}
  </>;
}
function UploadForm({ projectId, upload }: { projectId: string; upload: (id: string, file: File, progress: (n: number) => void) => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const busy = progress !== null;
  async function submit(e: React.FormEvent) {
    e.preventDefault(); if (!file || busy) return;
    setError(''); setSuccess(false);
    if (!/\.(pdf|png|jpe?g|zip)$/i.test(file.name) || file.size > 10 * 1024 * 1024 || !file.size) {
      setError('Choose a PDF, PNG, JPEG or ZIP file up to 10 MB.'); return;
    }
    setProgress(0);
    try {
      await upload(projectId, file, setProgress);
      setFile(null); if (input.current) input.current.value = '';
      setSuccess(true);
    } catch (err) { setError(err instanceof Error ? err.message : 'Upload failed. Please retry.'); }
    finally { setProgress(null); }
  }
  return <form className="panel upload-form" onSubmit={submit}>
    <h3>Upload a project file</h3><p className="muted">PDF, PNG, JPEG or ZIP · maximum 10 MB</p>
    <label className="field">Choose file<input ref={input} type="file" accept=".pdf,.png,.jpg,.jpeg,.zip" disabled={busy}
      onChange={e => { setFile(e.target.files?.[0] ?? null); setError(''); setSuccess(false); }} /></label>
    {busy && <div role="status"><progress value={progress} max={100} /> {progress}% uploaded</div>}
    {error && <p className="error" role="alert">{error}</p>}
    {success && <p className="success-text" role="status">File saved to this project.</p>}
    <button className="button primary" disabled={!file || busy}>{busy ? 'Uploading…' : 'Upload file'}</button>
  </form>;
}
function ProjectDetail({ project, files, onPreview, upload }: { project: Project; files: PortalFile[]; onPreview: (f: PortalFile) => void; upload: (id: string, file: File, progress: (n: number) => void) => Promise<void> }) {
  return <><a href="#/projects" className="back-link"><Icon name="back" size={16} /> My projects</a>
    <Heading eyebrow={serviceLabel(project.service)} title={project.name} subtitle="Project details and shared updates." action={<LinkButton to={'messages/' + project.id} secondary icon="message">Message team</LinkButton>} />
    <div className="detail-grid"><section className="panel"><h2>Project overview</h2><dl className="details"><div><dt>Status</dt><dd><Badge status={project.status} /></dd></div><div><dt>Target date</dt><dd>{formatDate(project.target)}</dd></div>{project.booking && <div><dt>Confirmed booking</dt><dd>{project.booking.date} {project.booking.time} · {project.booking.timeZone}</dd></div>}<div><dt>Next milestone</dt><dd>{project.milestone}</dd></div></dl></section>
      <section className="panel"><h2>Project updates</h2>{project.updates.map((u, i) => <div className="activity" key={i}><span className="activity-dot" /><span><strong>{u.title}</strong><small>{u.detail}</small><time>{formatTimestamp(u.date)}</time></span></div>)}</section></div>
    <section className="section"><div className="section-heading"><h2>Shared files</h2><a className="text-link" href="#/files">All files <Icon name="arrow" size={16} /></a></div><FileList files={files.filter(f => f.projectId === project.id)} onPreview={onPreview} /></section>
    <UploadForm key={project.id} projectId={project.id} upload={upload} />
  </>;
}
function FileList({ files, onPreview }: { files: PortalFile[]; onPreview: (f: PortalFile) => void }) {
  if (!files.length) return <Empty title="No files yet" text="Shared files will appear here when the team adds them." />;
  return <div className="file-list">{files.map(f => <div className="file-row" key={f.id}><span className="square-icon"><Icon name="file" /></span><div className="file-info"><strong>{f.name}</strong><small>{f.size} · {f.description}</small></div><Badge status={f.status} /><button className="button secondary compact" disabled={f.status === 'Processing'} onClick={() => onPreview(f)}>{f.status === 'Processing' ? 'Pending' : 'Preview'}</button></div>)}</div>;
}
function Files({ files, onPreview }: { files: PortalFile[]; onPreview: (f: PortalFile) => void }) {
  const [filter, setFilter] = useState('All files');
  return <><Heading eyebrow="Workspace" title="Files" subtitle="Preview shared project deliverables." />
    <div className="filters">{['All files', 'Ready', 'In review', 'Processing'].map(s => <button key={s} aria-pressed={s === filter} className={s === filter ? 'selected' : ''} onClick={() => setFilter(s)}>{s}</button>)}</div>
    <FileList files={files.filter(f => filter === 'All files' || f.status === filter)} onPreview={onPreview} /><StatusKey files />
  </>;
}
function FilePreview({ file, close }: { file: PortalFile; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { const el = dialog.current; el?.showModal(); return () => el?.close(); }, []);
  return <dialog ref={dialog} className="preview-dialog" onCancel={close} onClick={e => { if (e.target === e.currentTarget) close(); }}>
    <div className="dialog-header"><div><p className="eyebrow">File preview</p><h2>{file.name}</h2></div><button className="icon-button" aria-label="Close preview" onClick={close}><Icon name="close" /></button></div>
    <div className="preview-surface"><Icon name="file" size={44} /><strong>{file.name}</strong><span>{file.size} · {file.description}</span></div>
    <div className="actions"><a className="button primary" href={'/portal-api/files/' + encodeURIComponent(file.id) + '/download'}><Icon name="download" size={16} /> Download file</a></div>
  </dialog>;
}
function Messages({ projects, messages, id, send, mutate, sync, readIds, onRead, embedded = false, initialSearch = '' }: {
  projects: Project[]; messages: Message[]; id?: string; send: (id: string, text: string, image?: string) => Promise<boolean>;
  mutate: MessageMutation; sync: () => Promise<void>; readIds: string[]; onRead: (ids: string[]) => Promise<void>; embedded?: boolean; initialSearch?: string;
}) {
  const [draft, setDraft] = useState('');
  const [image, setImage] = useState<File | null>(null);
  const [search, setSearch] = useState(initialSearch);
  const [matchIndex, setMatchIndex] = useState(0);
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [expanded, setExpanded] = useState(true);
  const [selected, setSelected] = useState('');
  const project = projects.find(p => p.id === id);
  useEffect(() => { setDraft(''); setImage(null); setSearch(initialSearch); setMatchIndex(0); setError(''); setExpanded(true); }, [id]);
  const unreadIds = new Set(readIds);
  const visibleUnread = expanded && project ? messages.filter(m => m.projectId === project.id && m.author === 'Webshoot Inc.' && !unreadIds.has(m.id)).map(m => m.id).join(',') : '';
  useEffect(() => {
    if (!visibleUnread) return;
    const markVisible = () => { if (document.visibilityState === 'visible') void onRead(visibleUnread.split(',')); };
    markVisible();
    document.addEventListener('visibilitychange', markVisible);
    return () => document.removeEventListener('visibilitychange', markVisible);
  }, [visibleUnread, onRead]);
  const query = search.trim().toLowerCase();
  const conversationMessages = messages.filter(m => m.projectId === project?.id);
  const matches = query ? conversationMessages.filter(m => m.text.toLowerCase().includes(query)) : [];
  const focusedId = matches.length ? matches[matchIndex % matches.length].id : undefined;
  const searchField = <label className={'field' + (project ? ' conversation-search' : '')}>Search messages<input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Project name or message text" /></label>;
  if (!project) return <><Heading eyebrow="Workspace" title="Messages" subtitle="Conversations with your project team." />{searchField}<div className="file-list">{projects.filter(p =>
    p.name.toLowerCase().includes(query) || messages.some(m => m.projectId === p.id && m.text.toLowerCase().includes(query))
  ).map(p => {
    const last = messages.filter(m => m.projectId === p.id).slice(-1)[0];
    const unread = messages.filter(m => m.projectId === p.id && m.author === 'Webshoot Inc.' && !unreadIds.has(m.id)).length;
    return <div key={p.id}><button className="file-row conversation-row" aria-expanded={selected === p.id} onClick={() => {
      if (selected === p.id) setSelected('');
      else { setSelected(p.id); void sync().catch(err => setError(err.message)); }
    }}><span className="square-icon"><Icon name="message" /></span><span className="file-info"><strong>{p.name}</strong><small>{last?.text || (last?.hasImage ? 'Photo attachment' : 'Start a conversation')}</small></span>{unread > 0 && <span className="unread-count">{unread} new</span>}<span>{selected === p.id ? '−' : '+'}</span></button>
      {selected === p.id && <Messages projects={projects} messages={messages} id={p.id} send={send} mutate={mutate} sync={sync} readIds={readIds} onRead={onRead} embedded
        initialSearch={query && messages.some(m => m.projectId === p.id && m.text.toLowerCase().includes(query)) ? search.trim() : ''} />}
    </div>;
  })}</div></>;
  return <>{!embedded && <><a className="back-link" href="#/messages"><Icon name="back" size={16} /> All conversations</a><Heading eyebrow="Messages" title={project.name} subtitle="Project conversation" /></>}
    <section className="panel conversation">
      <button className="conversation-toggle" aria-expanded={expanded} onClick={() => {
        setExpanded(!expanded); if (!expanded) void sync().catch(err => setError(err.message));
      }}>Project conversation <span>{expanded ? '−' : '+'}</span></button>
      {expanded && <>
      <ChatSearch value={search} onChange={value => { setSearch(value); setMatchIndex(0); }} count={matches.length} index={matchIndex} onNavigate={setMatchIndex} />
      <ChatThread messages={conversationMessages} search={search} focusedId={focusedId}
        ownAuthor="You" mutate={mutate} attachment={m => <a href={'/portal-api/messages/' + encodeURIComponent(m.id) + '/image'} target="_blank" rel="noreferrer"><img className="message-image" src={'/portal-api/messages/' + encodeURIComponent(m.id) + '/image'} alt="Message attachment" /></a>} />
      <ClearConversation projectId={project.id} mutate={mutate} />
      <form onSubmit={async e => {
        e.preventDefault(); if (sending || (!draft.trim() && !image)) return;
        setSending(true); setError('');
        try {
          const encoded = image ? await encodeMessageImage(image) : undefined;
          if (await send(project.id, draft.trim(), encoded)) {
            setDraft(''); setImage(null);
          }
        } catch (err) { setError(err instanceof Error ? err.message : 'Could not attach image.'); }
        finally { setSending(false); }
      }}><label className="field">Your message<textarea value={draft} maxLength={2000} onChange={e => setDraft(e.target.value)} placeholder="Write a message…" /></label>
        <ImageAttachment image={image} onChange={file => { setImage(file); setError(''); }} />
        {error && <p className="error" role="alert">{error}</p>}
        <button className="button primary" disabled={sending || (!draft.trim() && !image)}>{sending ? 'Sending…' : 'Send message'} <Icon name="arrow" size={16} /></button></form></>}
    </section></>;
}
function RequestForm({ user }: { user: PortalUser }) {
  const bookingZone = useBookingZone();
  const [bookingDay, setBookingDay] = useState('');
  const [bookingClock, setBookingClock] = useState('');
  const [service, setService] = useState<Service | ''>('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState('');
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); if (!service || busy) return;
    const data = new FormData(e.currentTarget); setBusy(true); setError('');
    try {
      const result = await submitInquiry({ client_name: String(data.get('name')).trim(), email: String(data.get('email')).trim(), service_type: service, event_date: String(data.get('date') || '') || null, booking_date: bookingDay || null, booking_time: bookingClock || null, message: String(data.get('message')).trim() });
      setReceipt(result.id);
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save your request.'); }
    finally { setBusy(false); }
  }
  return <><Heading eyebrow="Creative services" title="Start a Project" subtitle="Choose a service and tell us what you have in mind." />
    {receipt ? <div className="panel success-panel"><span className="square-icon"><Icon name="check" /></span><h2>Request received</h2><p>Your request was saved for the Webshoot Inc. team to review.</p><small>Reference {receipt}</small><div className="actions"><LinkButton to="overview">Back to overview</LinkButton><button className="button secondary" onClick={() => { setReceipt(''); setService(''); setBookingDay(''); setBookingClock(''); }}>New request</button></div></div> :
      <form className="panel request-form" onSubmit={submit}>
        <fieldset><legend>1. Choose a service</legend><div className="service-grid">{services.map(s => <label key={s.id} className={'service-option ' + (service === s.id ? 'active' : '')}><input type="radio" name="service" value={s.id} checked={service === s.id} onChange={() => setService(s.id)} required /><span><strong>{s.label}</strong><small>{s.description}</small></span></label>)}</div></fieldset>
        <fieldset><legend>2. Project details</legend><div className="form-grid"><label className="field">Your name<input name="name" minLength={2} maxLength={100} autoComplete="name" defaultValue={user.name} readOnly required /></label><label className="field">Email address<input name="email" type="email" maxLength={254} autoComplete="email" defaultValue={user.email} readOnly required /></label></div>
          <label className="field">Target date (optional)<input name="date" type="date" /></label>
          <p className="muted">Preferred booking time (optional) · {bookingZone || 'Loading time zone…'}</p>
          <div className="form-grid"><label className="field">Booking date<input type="date" value={bookingDay} onChange={e => setBookingDay(e.target.value)} required={!!bookingClock} disabled={!bookingZone} /></label>
            <label className="field">Booking time<input type="time" step="60" value={bookingClock} onChange={e => setBookingClock(e.target.value)} required={!!bookingDay} disabled={!bookingZone} /></label></div>
          <label className="field">Project brief<textarea name="message" minLength={10} maxLength={2000} required placeholder={services.find(s => s.id === service)?.prompt ?? 'Share the details you have so far…'} /></label>
        </fieldset>
        {error && <p role="alert" className="error">{error}</p>}
        <div className="actions"><button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Send request'} <Icon name="arrow" size={16} /></button><a className="button secondary" href="#/overview">Cancel</a></div>
      </form>}
  </>;
}
function LoginScreen({ onLogin }: { onLogin: () => Promise<void> }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setBusy(true); setError('');
    try {
      await portalRequest('/login', 'POST', { email: data.get('email'), password: data.get('password') });
      await onLogin();
    } catch (err) { setError(err instanceof Error ? err.message : 'Sign-in failed.'); }
    finally { setBusy(false); }
  }
  return <main className="login-page"><form className="panel login-panel" onSubmit={submit}>
    <div className="sidebar-brand"><BrandMark /><span><strong>Webshoot Inc.</strong><small>Client portal</small></span></div>
    <h1>Sign in</h1><p className="subtitle">Access your private project workspace.</p>
    <label className="field">Email address<input type="email" name="email" autoComplete="username" required /></label>
    <label className="field">Password<input type="password" name="password" autoComplete="current-password" required /></label>
    {error && <p role="alert" className="error">{error}</p>}
    <button className="button primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
    <p className="muted"><a className="text-link" href="#/forgot">Forgot password?</a></p>
    <p className="muted">Contact your project team if you need an invitation.</p>
    <p className="muted"><a href="#/team" className="text-link">Team access</a></p>
  </form></main>;
}
function App() {
  const [path, setPath] = useState(currentPath);
  const [menu, setMenu] = useState(false);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [markingRead, setMarkingRead] = useState(false);
  const [preview, setPreview] = useState<PortalFile | null>(null);
  const [notice, setNotice] = useState('');
  const [live, setLive] = useState<'connecting' | 'live' | 'reconnecting'>('connecting');
  const authGeneration = useRef(0);
  const pendingReads = useRef(new Set<string>());
  const signingOut = useRef(false);
  const [logoutBusy, setLogoutBusy] = useState(false);
  const userId = workspace?.user.id;
  const markVisibleRead = useCallback(async (ids: string[]) => {
    const fresh = [...new Set(ids)].filter(id => !pendingReads.current.has(id));
    if (!fresh.length) return;
    fresh.forEach(id => pendingReads.current.add(id));
    try {
      for (let i = 0; i < fresh.length; i += 200) {
        const result = await portalRequest<{ readMessageIds: string[] }>('/notifications/read', 'POST', { message_ids: fresh.slice(i, i + 200) });
        setWorkspace(old => old ? { ...old, readMessageIds: [...new Set([...(old.readMessageIds ?? []), ...result.readMessageIds])] } : old);
      }
    } catch { setNotice('Could not mark messages as read. Open the conversation again to retry.'); }
    finally { fresh.forEach(id => pendingReads.current.delete(id)); }
  }, []);
  async function refresh() {
    if (signingOut.current) return;
    const generation = authGeneration.current;
    setLoading(true); setError('');
    try {
      const data = await portalRequest<Workspace>('/workspace');
      if (generation === authGeneration.current && !signingOut.current) setWorkspace(data);
    } catch (err) {
      if (generation !== authGeneration.current || signingOut.current) return;
      setWorkspace(null);
      if (!(err instanceof PortalError && err.status === 401)) setError(err instanceof Error ? err.message : 'Unable to load workspace.');
    } finally { if (generation === authGeneration.current) setLoading(false); }
  }
  useEffect(() => { void refresh(); }, []);
  useEffect(() => {
    if (!userId) return;
    let active = true, fetching = false, pending = false, connected = false;
    async function sync() {
      if (!active || signingOut.current) return;
      const generation = authGeneration.current;
      if (fetching) { pending = true; return; }
      fetching = true;
      do {
        pending = false;
        try {
          const data = await portalRequest<Workspace>('/workspace');
          if (active && !signingOut.current && generation === authGeneration.current) setWorkspace(data);
        } catch (err) {
          if (active && !signingOut.current && generation === authGeneration.current && err instanceof PortalError && err.status === 401) setWorkspace(null);
        }
      } while (active && pending);
      fetching = false;
    }
    setLive('connecting');
    const events = new EventSource('/portal-api/events');
    events.addEventListener('ready', () => { connected = true; if (active) setLive('live'); void sync(); });
    events.addEventListener('change', () => { void sync(); });
    events.addEventListener('expired', () => { events.close(); if (active && !signingOut.current) setWorkspace(null); });
    events.onerror = () => { connected = false; if (active) setLive('reconnecting'); };
    // Keep data fresh while the event connection is unavailable.
    const fallback = window.setInterval(() => { if (!connected) void sync(); }, 20000);
    return () => { active = false; events.close(); window.clearInterval(fallback); };
  }, [userId]);
  useEffect(() => { const change = () => { setPath(currentPath()); setMenu(false); setPreview(null); setNotice(''); window.scrollTo(0, 0); }; window.addEventListener('hashchange', change); return () => window.removeEventListener('hashchange', change); }, []);
  async function logout() {
    if (signingOut.current) return;
    signingOut.current = true;
    authGeneration.current += 1;
    setLogoutBusy(true); setLoading(false); setNotice('');
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 75000);
    try {
      await portalRequest('/logout', 'POST', undefined, controller.signal);
      setWorkspace(null); setError(''); setMenu(false); setPreview(null);
      window.location.hash = '/overview';
    } catch {
      setNotice('Sign-out could not be confirmed. Check your connection and try again.');
    } finally {
      window.clearTimeout(timeout);
      signingOut.current = false; setLogoutBusy(false);
    }
  }
  async function send(projectId: string, text: string, image?: string): Promise<boolean> {
    try {
      const message = await portalRequest<Message>('/projects/' + projectId + '/messages', 'POST', { text, image });
      setWorkspace(old => old ? { ...old, messages: [...old.messages, message] } : old);
      setNotice('Message saved.');
      return true;
    } catch (err) {
      if (err instanceof PortalError && err.status === 401) { setWorkspace(null); }
      setNotice(err instanceof Error ? err.message : 'Message could not be saved.');
      return false;
    }
  }
  async function syncMessages() {
    const generation = authGeneration.current;
    const data = await portalRequest<Workspace>('/workspace');
    if (generation === authGeneration.current && !signingOut.current) setWorkspace(data);
  }
  const mutateMessages: MessageMutation = async (path, method, data) => {
    await portalRequest(path, method, data); await syncMessages();
  };
  async function upload(projectId: string, file: File, progress: (n: number) => void) {
    try {
      const saved = await uploadProjectFile(projectId, file, progress);
      setWorkspace(old => old ? { ...old, files: [saved, ...old.files] } : old);
    } catch (err) {
      if (err instanceof PortalError && err.status === 401) setWorkspace(null);
      throw err;
    }
  }
  const [accessMode, accessToken] = path.split('/');
  if (accessMode === 'forgot' || accessMode === 'activate' || accessMode === 'reset')
    return <AccountAccess key={path} mode={accessMode} token={accessToken} />;
  if (accessMode === 'account-access-complete') return <main className="login-page"><section className="panel login-panel">
    <h1>Password saved</h1><a className="button primary" href="#/overview">Continue to sign in</a></section></main>;
  if (path.split('/')[0] === 'delivery') return <DeliveryPage token={path.split('/')[1] || ''} />;
  if (path.split('/')[0] === 'team') return <TeamConsole clientId={path.split('/')[1] === 'clients' ? path.split('/')[2] : undefined} showMessages={path.split('/')[1] === 'messages'} />;
  if (loading) return <main className="login-page"><p role="status">Loading workspace…</p></main>;
  if (!workspace && error) return <main className="login-page"><div className="panel"><p role="alert" className="error">{error}</p><button className="button primary" onClick={refresh}>Retry</button></div></main>;
  if (!workspace) return <LoginScreen onLogin={refresh} />;
  const { user, projects, messages, files } = workspace;
  const readIds = new Set(workspace.readMessageIds ?? []);
  const notifications = messages.filter(m => m.author === 'Webshoot Inc.').slice().reverse();
  const unreadCount = notifications.filter(m => !readIds.has(m.id)).length;
  async function markRead(messageId?: string) {
    setMarkingRead(true);
    try {
      const result = await portalRequest<{ readMessageIds: string[] }>('/notifications/read', 'POST', { message_id: messageId ?? null });
      setWorkspace(old => old ? { ...old, readMessageIds: [...new Set([...(old.readMessageIds ?? []), ...result.readMessageIds])] } : old);
    } catch (err) { setNotice(err instanceof Error ? err.message : 'Could not mark notifications as read.'); }
    finally { setMarkingRead(false); }
  }
  const [page, id] = path.split('/');
  const project = projects.find(p => p.id === id);
  const initials = user.name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join('').toUpperCase();
  let content: React.ReactNode;
  if (page === 'overview') content = <Overview projects={projects} files={files} messages={messages} user={user} />;
  else if (page === 'projects') content = <Projects projects={projects}
    onChange={project => setWorkspace(old => old ? { ...old, projects: old.projects.map(p => p.id === project.id ? { ...p, ...project } : p) } : old)}
    onDelete={id => setWorkspace(old => old ? { ...old, projects: old.projects.filter(p => p.id !== id), files: old.files.filter(f => f.projectId !== id), messages: old.messages.filter(m => m.projectId !== id) } : old)} />;
  else if (page === 'project' && project) content = <ProjectDetail project={project} files={files} onPreview={setPreview} upload={upload} />;
  else if (page === 'reviews' || page === 'review' || page === 'payment') content = <TeaserReviews key={page + (id || '')} id={page === 'reviews' ? undefined : id} payment={page === 'payment'} />;
  else if (page === 'files') content = <Files files={files} onPreview={setPreview} />;
  else if (page === 'messages') content = <Messages projects={projects} messages={messages} id={id} send={send} mutate={mutateMessages} sync={syncMessages} readIds={workspace.readMessageIds ?? []} onRead={markVisibleRead} />;
  else if (page === 'request') content = <RequestForm user={user} />;
  else if (page === 'account') content = <><Heading eyebrow="Workspace" title="Account" subtitle="Your client account details." /><section className="panel request-form"><h2>{user.name}</h2><p>{user.email}</p><div className="actions"><LinkButton to="request" icon="plus">Start a Project</LinkButton><button className="button secondary" disabled={logoutBusy} onClick={() => void logout()}>{logoutBusy ? 'Signing out…' : 'Sign out'}</button></div></section></>;
  else if (page === 'notifications') content = <><Heading eyebrow="Workspace" title="Notifications" subtitle="Recent messages from your project team." action={<button className="button secondary" onClick={() => void markRead()} disabled={!unreadCount || markingRead}>Mark all as read</button>} /><section className="panel">{notifications.map(m => <a className="activity" key={m.id} href={'#/messages/' + m.projectId} onClick={() => { if (!readIds.has(m.id)) void markRead(m.id); }}><span className={'activity-dot ' + (readIds.has(m.id) ? 'read' : '')} /><span><strong>{projects.find(p => p.id === m.projectId)?.name}</strong><small>{m.text}</small><time dateTime={m.time}>{formatTimestamp(m.time)}</time></span></a>)}{!notifications.length && <p>No notifications yet.</p>}</section></>;
  else content = <Empty title="Page not found" text="Choose a section from the navigation." />;
  return <div className="app-shell">
    <aside className={'sidebar ' + (menu ? 'open' : '')}>
      <a className="sidebar-brand" href="#/overview" onClick={() => setMenu(false)}><BrandMark /><span><strong>Webshoot Inc.</strong><small>Client portal</small></span></a>
      <nav aria-label="Main navigation">{navigation.map(n => <a key={n.page} href={'#/' + n.page} className={(page === n.page || (page === 'project' && n.page === 'projects') || ((page === 'review' || page === 'payment') && n.page === 'reviews')) ? 'active' : ''} onClick={() => setMenu(false)}><Icon name={n.icon} />{n.label}{n.page === 'messages' && unreadCount > 0 && <span className="unread-count nav-unread" aria-label={unreadCount + ' unread messages'}>{unreadCount}</span>}</a>)}</nav>
      <div className="sidebar-foot"><span className="avatar">{initials}</span><span><strong>{user.name}</strong><small>Client</small></span></div>
    </aside>
    {menu && <button className="scrim" aria-label="Close navigation" onClick={() => setMenu(false)} />}
    <div className="workspace"><header className="topbar"><button className="icon-button mobile-menu" aria-label="Open navigation" aria-expanded={menu} onClick={() => setMenu(!menu)}><Icon name="menu" /></button><span className="top-title">Client workspace</span><div className="top-actions"><span className={'live-status ' + live} role="status">{live === 'live' ? 'Live' : live === 'connecting' ? 'Connecting' : 'Reconnecting'}</span><a className="text-link" href="#/team">Team</a><button className="button secondary compact" onClick={refresh}>Refresh</button><a className="icon-button" href="#/notifications" aria-label="Notifications"><Icon name="bell" /></a><a className="avatar" href="#/account" aria-label="Account">{initials}</a><button className="button secondary compact" disabled={logoutBusy} onClick={() => void logout()}>{logoutBusy ? 'Signing out…' : 'Sign out'}</button></div></header>
      <main className="content" id="main-content">{notice && <p role="status">{notice}</p>}{content}</main>
    </div>
    {preview && <FilePreview file={preview} close={() => setPreview(null)} />}
  </div>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);
