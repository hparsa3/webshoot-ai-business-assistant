import React, { useEffect, useState } from 'react';
import { teamRequest } from './team-api';

interface Source { title: string; url: string; brief: string }
interface Assessment { fit: 'high' | 'medium' | 'low' | 'uncertain'; needs: string[]; evidence: string[];
  gaps: string[]; next_step: string; outreach_draft: string }
interface Result { source: Source; assessment: Assessment }
interface Saved extends Result { id: string; stage: string; notes: string; updatedAt: string }
interface Config { aiConfigured: boolean; searchConfigured: boolean; defaultFocus: string }
const stages = ['new', 'reviewing', 'contacted', 'proposal', 'won', 'lost', 'archived'];

function OpportunityCard({ result, saved, onSave, onUpdate, busy }: {
  result: Result; saved?: Saved; onSave?: (draft: string) => void; onUpdate?: (stage: string, notes: string, draft: string) => void; busy: boolean;
}) {
  const [stage, setStage] = useState(saved?.stage ?? 'new');
  const [notes, setNotes] = useState(saved?.notes ?? '');
  const [draft, setDraft] = useState(result.assessment.outreach_draft);
  useEffect(() => { setStage(saved?.stage ?? 'new'); setNotes(saved?.notes ?? ''); }, [saved?.stage, saved?.notes]);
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
      <label className="field">Team notes<textarea value={notes} maxLength={4000} onChange={e => setNotes(e.target.value)} /></label></>}
    <div className="actions">{onSave && <button className="button primary" disabled={busy} onClick={() => onSave(draft)}>Save opportunity</button>}
      {onUpdate && <button className="button secondary" disabled={busy} onClick={() => onUpdate(stage, notes, draft)}>Save changes</button>}</div>
  </article>;
}

export function TeamOpportunities({ keyValue }: { keyValue: string }) {
  const [config, setConfig] = useState<Config | null>(null);
  const [focus, setFocus] = useState('');
  const [query, setQuery] = useState('Montreal Quebec freelance video production RFP contract');
  const [results, setResults] = useState<Result[]>([]);
  const [saved, setSaved] = useState<Saved[]>([]);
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
  async function run(operation: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('');
    try { await operation(); } catch (e) { setError(e instanceof Error ? e.message : 'Request failed.'); }
    finally { setBusy(false); }
  }
  function discover() {
    if (!window.confirm('Run the AI agent? This sends the query and service focus to OpenAI and may incur API charges.')) return;
    void run(async () => {
      setResults([]);
      if (mode === 'search') {
        const sources = await teamRequest<Source[]>(keyValue, '/opportunities/search', 'POST', { query, focus });
        if (sources.length) setResults(await teamRequest<Result[]>(keyValue, '/opportunities/assess-batch', 'POST', { sources, focus }));
        else { setNotice('No cited opportunities found. Try a more specific query.'); return; }
      } else setResults([await teamRequest<Result>(keyValue, '/opportunities/assess?focus=' + encodeURIComponent(focus),
        'POST', { title, url, brief })]);
      setNotice('Review the source and assessment before saving.');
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
  function update(id: string, stage: string, notes: string, draft: string) {
    void run(async () => {
      const row = await teamRequest<Saved>(keyValue, '/opportunities/' + id, 'PATCH', { stage, notes, outreach_draft: draft });
      setSaved(rows => rows.map(r => r.id === id ? row : r)); setNotice('Changes saved.');
    });
  }
  return <section className="panel team-accounting">
    <p className="eyebrow">Team · AI agent</p><h2>Business opportunities</h2>
    <p className="muted">Find creative contracts and qualify company needs. Review every source before contacting a company.</p>
    {config && !config.aiConfigured && <p className="error">Set OPENAI_API_KEY on the server to enable the agent.</p>}
    <div className="filters">{(['search', 'brief'] as const).map(m => <button key={m} className={mode === m ? 'selected' : ''}
      onClick={() => { setMode(m); setResults([]); }}>{m === 'search' ? 'Web discovery' : 'Analyze a brief'}</button>)}</div>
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
    </div>
    {!!results.length && <section className="opportunity-section"><h3>Discovery results</h3>{results.map((r, i) =>
      <OpportunityCard key={r.source.url || i} result={r} busy={busy} onSave={draft => save(r, draft)} />)}</section>}
    <section className="opportunity-section">
    <h3>Saved opportunities ({saved.length})</h3>
    {!saved.length && <p className="muted">No saved opportunities yet.</p>}
    {saved.map(r => <OpportunityCard key={r.id} result={r} saved={r} busy={busy} onUpdate={(s, n, d) => update(r.id, s, n, d)} />)}
    </section>
  </section>;
}
