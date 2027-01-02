import React, { useEffect, useState } from 'react';
import { teamRequest, type StaffUser } from './team-api';
import { OpportunitySchedule } from './OpportunitySchedule';
import { OpportunityHandoff } from './OpportunityHandoff';

interface Source { title: string; url: string; brief: string }
interface Assessment { fit: 'high' | 'medium' | 'low' | 'uncertain'; needs: string[]; evidence: string[];
  gaps: string[]; next_step: string; outreach_draft: string }
interface Result { source: Source; assessment: Assessment }
interface Saved extends Result { id: string; stage: string; notes: string; updatedAt: string;
  followUpDate: string | null; followUpAction: string; projectId?: string | null }
interface Config { aiConfigured: boolean; searchConfigured: boolean; defaultFocus: string }
const stages = ['new', 'reviewing', 'contacted', 'proposal', 'won', 'lost', 'archived'];
const closedStages = new Set(['won', 'lost', 'archived']);
function localDay() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
function followUpLabel(row: Saved, today: string) {
  if (closedStages.has(row.stage)) return 'Closed';
  if (!row.followUpDate) return 'No follow-up scheduled';
  if (row.followUpDate < today) return 'Overdue';
  if (row.followUpDate === today) return 'Due today';
  return 'Upcoming';
}
interface FollowUp { followUpDate: string | null; followUpAction: string }

function OpportunityCard({ result, saved, onSave, onUpdate, busy, today, children }: {
  result: Result; saved?: Saved; onSave?: (draft: string) => void;
  onUpdate?: (stage: string, notes: string, draft: string, followUp: FollowUp) => void; busy: boolean; today: string;
  children?: React.ReactNode;
}) {
  const [stage, setStage] = useState(saved?.stage ?? 'new');
  const [notes, setNotes] = useState(saved?.notes ?? '');
  const [draft, setDraft] = useState(result.assessment.outreach_draft);
  const [followUpDate, setFollowUpDate] = useState(saved?.followUpDate ?? '');
  const [followUpAction, setFollowUpAction] = useState(saved?.followUpAction ?? '');
  useEffect(() => { setStage(saved?.stage ?? 'new'); setNotes(saved?.notes ?? ''); }, [saved?.stage, saved?.notes]);
  useEffect(() => { setFollowUpDate(saved?.followUpDate ?? ''); setFollowUpAction(saved?.followUpAction ?? ''); },
    [saved?.followUpDate, saved?.followUpAction]);
  const { source, assessment: a } = result;
  return <article className="ledger-entry">
    <div className="section-heading"><div><h3>{source.title}</h3><small>Fit · {a.fit}</small></div>
      {source.url && <a className="button secondary compact" href={source.url} target="_blank" rel="noreferrer">Open source ↗</a>}</div>
    <p>{source.brief}</p>
    <h4>Company needs</h4><ul>{a.needs.map((v, i) => <li key={i}>{v}</li>)}</ul>
    {!!a.evidence.length && <><h4>Evidence from brief</h4><ul>{a.evidence.map((v, i) => <li key={i}>{v}</li>)}</ul></>}
    {!!a.gaps.length && <><h4>Questions and gaps</h4><ul>{a.gaps.map((v, i) => <li key={i}>{v}</li>)}</ul></>}
    <p><strong>Suggested next step</strong> · {a.next_step}</p>
    <details><summary>Outreach draft</summary><textarea aria-label="Outreach draft" maxLength={6000} value={draft}
      onChange={e => setDraft(e.target.value)} /></details>
    {saved && <><label className="field">Stage<select value={stage} onChange={e => setStage(e.target.value)}>
      {stages.map(s => <option key={s}>{s}</option>)}</select></label>
      <p className="muted">{followUpLabel(saved, today)}{saved.followUpDate && ' · ' + saved.followUpDate}</p>
      <label className="field">Follow-up date<input type="date" value={followUpDate} onChange={e => setFollowUpDate(e.target.value)} /></label>
      <label className="field">Follow-up action<input value={followUpAction} maxLength={500}
        placeholder="e.g. Review proposal with client" onChange={e => setFollowUpAction(e.target.value)} /></label>
      <label className="field">Team notes<textarea value={notes} maxLength={4000} onChange={e => setNotes(e.target.value)} /></label></>}
    <div className="actions">{onSave && <button className="button primary" disabled={busy} onClick={() => onSave(draft)}>Save opportunity</button>}
      {onUpdate && <button className="button secondary" disabled={busy}
        onClick={() => onUpdate(stage, notes, draft, { followUpDate: followUpDate || null, followUpAction })}>Save changes</button>}</div>
    {children}
  </article>;
}

export function TeamOpportunities({ keyValue, users, onProject, onWorkspaceChanged }: {
  keyValue: string; users: StaffUser[]; onProject: (id: string) => void; onWorkspaceChanged: () => void;
}) {
  const [config, setConfig] = useState<Config | null>(null);
  const [focus, setFocus] = useState('');
  const [query, setQuery] = useState('Montreal Quebec freelance video production RFP contract');
  const [results, setResults] = useState<Result[]>([]);
  const [pendingSources, setPendingSources] = useState<Source[]>([]);
  const [pendingFocus, setPendingFocus] = useState('');
  const [saved, setSaved] = useState<Saved[]>([]);
  const [filter, setFilter] = useState<'all' | 'due' | 'upcoming' | 'unscheduled' | 'closed'>('all');
  const [savedSearch, setSavedSearch] = useState('');
  const [reloadSaved, setReloadSaved] = useState(0);
  const [today, setToday] = useState(localDay);
  useEffect(() => {
    const timer = window.setInterval(() => setToday(localDay()), 60000);
    return () => window.clearInterval(timer);
  }, []);
  const [mode, setMode] = useState<'search' | 'brief'>('search');
  const [title, setTitle] = useState(''); const [url, setUrl] = useState(''); const [brief, setBrief] = useState('');
  const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const [notice, setNotice] = useState('');
  useEffect(() => {
    let active = true;
    Promise.all([teamRequest<Config>(keyValue, '/opportunities/config'), teamRequest<Saved[]>(keyValue, '/opportunities')])
      .then(([c, rows]) => { if (active) { setConfig(c); setFocus(c.defaultFocus); setSaved(rows); } })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [keyValue]);
  useEffect(() => {
    if (!reloadSaved) return;
    let active = true;
    teamRequest<Saved[]>(keyValue, '/opportunities').then(rows => { if (active) setSaved(rows); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [keyValue, reloadSaved]);
  async function run(operation: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('');
    try { await operation(); } catch (e) { setError(e instanceof Error ? e.message : 'Request failed.'); }
    finally { setBusy(false); }
  }
  function discover() {
    const disclosure = mode === 'search' ? 'The query and service focus will be sent to OpenAI.' :
      'The title, source URL, brief and service focus will be sent to OpenAI.';
    if (!window.confirm('Run the AI agent? ' + disclosure + ' API charges may apply.')) return;
    void run(async () => {
      setResults([]); setPendingSources([]);
      if (mode === 'search') {
        const sources = await teamRequest<Source[]>(keyValue, '/opportunities/search', 'POST', { query, focus });
        if (sources.length) {
          setPendingSources(sources); setPendingFocus(focus);
          const assessed = await teamRequest<Result[]>(keyValue, '/opportunities/assess-batch', 'POST', { sources, focus });
          setResults(assessed); setPendingSources([]);
        }
        else { setNotice('No cited opportunities found. Try a more specific query.'); return; }
      } else setResults([await teamRequest<Result>(keyValue, '/opportunities/assess?focus=' + encodeURIComponent(focus),
        'POST', { title, url, brief })]);
      setNotice('Review the source and assessment before saving.');
    });
  }
  function retryAssessment() {
    if (!window.confirm('Retry analysis of the found sources with OpenAI? API charges may apply.')) return;
    void run(async () => {
      const assessed = await teamRequest<Result[]>(keyValue, '/opportunities/assess-batch', 'POST',
        { sources: pendingSources, focus: pendingFocus });
      setResults(assessed); setPendingSources([]); setNotice('Review the source and assessment before saving.');
    });
  }
  function save(result: Result, draft: string) {
    void run(async () => {
      const row = await teamRequest<Saved>(keyValue, '/opportunities', 'POST', {
        ...result.source, assessment: { ...result.assessment, outreach_draft: draft },
      });
      setSaved(rows => [row, ...rows]); setResults(rows => rows.filter(r => r !== result)); setNotice('Opportunity saved.');
    });
  }
  function update(id: string, stage: string, notes: string, draft: string, followUp: FollowUp) {
    void run(async () => {
      const row = await teamRequest<Saved>(keyValue, '/opportunities/' + id, 'PATCH', {
        stage, notes, outreach_draft: draft, follow_up_date: followUp.followUpDate, follow_up_action: followUp.followUpAction,
      });
      setSaved(rows => rows.map(r => r.id === id ? row : r)); setNotice('Changes saved.');
    });
  }
  const dueCount = saved.filter(r => ['Overdue', 'Due today'].includes(followUpLabel(r, today))).length;
  const visible = saved.filter(r => {
    const label = followUpLabel(r, today);
    const matches = filter === 'all' || (filter === 'due' && ['Overdue', 'Due today'].includes(label)) ||
      (filter === 'upcoming' && label === 'Upcoming') || (filter === 'unscheduled' && label === 'No follow-up scheduled') ||
      (filter === 'closed' && label === 'Closed');
    return matches && [r.source.title, r.source.url, r.stage, r.notes, r.followUpAction].join(' ').toLowerCase()
      .includes(savedSearch.trim().toLowerCase());
  }).sort((a, b) => (closedStages.has(a.stage) ? 1 : 0) - (closedStages.has(b.stage) ? 1 : 0) ||
    (a.followUpDate || '9999').localeCompare(b.followUpDate || '9999'));
  return <section className="panel team-accounting">
    <p className="eyebrow">Team · AI agent</p><h2>Business opportunities</h2>
    <p className="muted">Find creative contracts and qualify company needs. Review every source before contacting a company.</p>
    {config && !config.aiConfigured && <p className="error">Set OPENAI_API_KEY on the server to enable the agent.</p>}
    <div className="filters">{(['search', 'brief'] as const).map(m => <button key={m} className={mode === m ? 'selected' : ''}
      disabled={busy} onClick={() => { setMode(m); setResults([]); setPendingSources([]); setError(''); setNotice(''); }}>{m === 'search' ? 'Web discovery' : 'Analyze a brief'}</button>)}</div>
    <label className="field">Service focus<textarea value={focus} maxLength={1000} onChange={e => setFocus(e.target.value)} /></label>
    {mode === 'search' ? <label className="field">Search query<input value={query} maxLength={300} onChange={e => setQuery(e.target.value)} /></label> : <>
      <label className="field">Opportunity title<input value={title} maxLength={300} onChange={e => setTitle(e.target.value)} /></label>
      <label className="field">Source URL (optional)<input type="url" value={url} onChange={e => setUrl(e.target.value)} /></label>
      <label className="field">Company brief<textarea value={brief} maxLength={12000} onChange={e => setBrief(e.target.value)} /></label>
    </>}
    <div className="opportunity-actions">
    <p className="muted">Search and analysis use OpenAI API credits. Brief text is sent only when you run the agent. No outreach is sent automatically.</p>
    <button className="button primary" disabled={busy || !config?.aiConfigured || !focus.trim() ||
      (mode === 'search' ? query.trim().length < 3 : !title.trim() || !brief.trim())} onClick={discover}>
      {busy ? 'Working…' : mode === 'search' ? 'Find and assess opportunities' : 'Assess brief'}</button>
    {error && <p className="error" role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {!!pendingSources.length && !busy && <div className="actions">
      <p className="muted">Found {pendingSources.length} sources. Retry analysis without repeating the web search.</p>
      <button className="button secondary" onClick={retryAssessment}>Retry analysis</button>
    </div>}
    </div>
    {!!results.length && <section className="opportunity-section"><h3>Discovery results</h3>{results.map((r, i) =>
      <OpportunityCard key={r.source.url || i} result={r} busy={busy} today={today} onSave={draft => save(r, draft)} />)}</section>}
    <OpportunitySchedule keyValue={keyValue} onRefresh={() => setReloadSaved(n => n + 1)} />
    <section className="opportunity-section">
    <h3>Saved opportunities ({saved.length})</h3>
    <p className="muted">Follow-up dates use your local calendar date. Review and update each opportunity below.</p>
    {dueCount > 0 && <div className="inbox-alert" role="status">{dueCount} follow-up{dueCount === 1 ? '' : 's'} due or overdue.
      <button className="text-link" onClick={() => { setFilter('due'); setSavedSearch(''); }}>Show due</button></div>}
    <label className="field">Search saved opportunities<input type="search" value={savedSearch}
      placeholder="Title, stage or notes" onChange={e => setSavedSearch(e.target.value)} /></label>
    <div className="filters">{(['all', 'due', 'upcoming', 'unscheduled', 'closed'] as const).map(f =>
      <button key={f} className={filter === f ? 'selected' : ''} onClick={() => setFilter(f)}>
        {{ all: 'All', due: 'Due / overdue', upcoming: 'Upcoming', unscheduled: 'Unscheduled', closed: 'Closed' }[f]}</button>)}</div>
    {!saved.length && <p className="muted">No saved opportunities yet.</p>}
    {!!saved.length && !visible.length && <p className="muted">No opportunities match these filters.</p>}
    {visible.map(r => <OpportunityCard key={r.id} result={r} saved={r} busy={busy} today={today}
      onUpdate={(s, n, d, f) => update(r.id, s, n, d, f)}>
      <OpportunityHandoff opportunityId={r.id} title={r.source.title} projectId={r.projectId} users={users}
        keyValue={keyValue} busy={busy} onProject={onProject} onCreated={row => {
          setSaved(rows => rows.map(item => item.id === row.id ? { ...item, ...row } : item));
          setNotice('Client project created.'); onWorkspaceChanged();
        }} />
    </OpportunityCard>)}
    </section>
  </section>;
}
