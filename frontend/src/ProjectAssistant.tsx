import React, { useState } from 'react';
import { teamRequest } from './team-api';

interface FeedbackSummary {
  summary: string;
  action_items: string[];
  questions: string[];
  draft_reply: string;
}

export function ProjectAssistant({ projectId, keyValue, onUseDraft }: {
  projectId: string; keyValue: string; onUseDraft: (draft: string) => boolean;
}) {
  const [result, setResult] = useState<FeedbackSummary | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [loaded, setLoaded] = useState(false);

  async function generate() {
    if (!window.confirm('Send recent project messages and teaser feedback to OpenAI to prepare a summary?')) return;
    setBusy(true); setError(''); setCopied(false); setLoaded(false); setResult(null);
    try {
      const data = await teamRequest<FeedbackSummary>(keyValue,
        '/projects/' + encodeURIComponent(projectId) + '/assistant/feedback-summary', 'POST');
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to generate a summary.');
    } finally { setBusy(false); }
  }

  async function copyReply() {
    if (!result) return;
    try { await navigator.clipboard.writeText(result.draft_reply); setCopied(true); }
    catch { setError('Copy is unavailable. Select the draft text to copy it manually.'); }
  }

  return <section className="panel team-form assistant-panel" aria-labelledby="assistant-heading">
    <p className="eyebrow">Team only</p><h2 id="assistant-heading">AI feedback assistant</h2>
    <p className="muted">Summarize recent messages and teaser feedback, identify next steps, and prepare a reply for review.</p>
    <p className="muted">Generating sends recent message and feedback text to OpenAI. Files are excluded. Usage may incur charges.</p>
    <button className="button primary" disabled={busy} onClick={() => void generate()}>{busy ? 'Generating…' : 'Generate summary'}</button>
    {busy && <p role="status">Preparing your summary…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {result && <div className="assistant-result">
      <h3>Summary</h3><p>{result.summary}</p>
      <h3>Suggested next steps</h3>
      {result.action_items.length ? <ul>{result.action_items.map((item, i) => <li key={i}>{item}</li>)}</ul> : <p className="muted">No clear action items.</p>}
      <h3>Open questions</h3>
      {result.questions.length ? <ul>{result.questions.map((item, i) => <li key={i}>{item}</li>)}</ul> : <p className="muted">No open questions identified.</p>}
      <label className="field">Draft reply · review before sending<textarea value={result.draft_reply}
        onChange={e => { setResult({ ...result, draft_reply: e.target.value }); setCopied(false); setLoaded(false); }} /></label>
      {result.draft_reply.length > 2000 && <p className="error">Shorten the draft to 2,000 characters to use it in a message.</p>}
      <div className="actions">
        <button className="button primary" disabled={!result.draft_reply.trim() || result.draft_reply.length > 2000}
          onClick={() => { if (onUseDraft(result.draft_reply.trim())) setLoaded(true); }}>Use in message</button>
        <button className="button secondary" onClick={() => void copyReply()}>{copied ? 'Copied' : 'Copy draft'}</button>
      </div>
      <p className="muted" role="status">{loaded ? 'Draft loaded into Message client. Review and send when ready.' : 'This draft is for your review. No message has been sent.'}</p>
    </div>}
  </section>;
}
