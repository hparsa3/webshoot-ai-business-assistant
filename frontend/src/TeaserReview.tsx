import React, { useEffect, useState } from 'react';
import { portalRequest } from './api';

export interface Teaser {
  id: string; projectId: string; projectName: string; title: string; status: string;
  createdAt: string; approvedAt: string | null; paidAt: string | null; feedback: string | null;
  amount: string | null; currency: string | null; transferEmail: string | null;
}
export const teaserStatus: Record<string, string> = {
  processing: 'Preparing preview', failed: 'Preview failed', review: 'Ready for review',
  changes_requested: 'Changes requested', approved: 'Awaiting payment', paid: 'Paid · ready to download',
};
export function money(t: Teaser) {
  if (!t.amount || !t.currency) return '';
  try { return new Intl.NumberFormat(undefined, { style: 'currency', currency: t.currency }).format(Number(t.amount)); }
  catch { return t.amount + ' ' + t.currency; }
}

export function TeaserReviews({ id, payment = false }: { id?: string; payment?: boolean }) {
  const [items, setItems] = useState<Teaser[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [editing, setEditing] = useState(false);
  const [watched, setWatched] = useState(false);
  useEffect(() => {
    let active = true;
    const load = () => portalRequest<Teaser[]>('/teasers').then(data => {
      if (active) { setItems(data); setLoading(false); }
    }).catch(err => { if (active) { setError(err.message); setLoading(false); } });
    void load();
    const timer = window.setInterval(() => void load(), 15000);
    return () => { active = false; clearInterval(timer); };
  }, []);
  const item = items.find(t => t.id === id);
  async function action(kind: 'approve' | 'feedback') {
    if (!item || busy) return;
    setBusy(true); setError('');
    try {
      const updated = await portalRequest<Teaser>('/teasers/' + item.id + '/' + kind, 'POST',
        kind === 'feedback' ? { text: feedback.trim() } : undefined);
      setItems(old => old.map(t => t.id === updated.id ? updated : t));
      setEditing(false); setFeedback('');
      if (kind === 'approve') window.location.hash = '/payment/' + updated.id;
    } catch (err) { setError(err instanceof Error ? err.message : 'Request failed.'); }
    finally { setBusy(false); }
  }
  if (payment && item && ['approved', 'paid'].includes(item.status)) return <>
    <a className="back-link" href={'#/review/' + item.id}>← Teaser review</a>
    <div className="page-heading"><div><p className="eyebrow">Webshoot Inc.</p><h1>Payment details</h1>
      <p className="subtitle">{item.projectName} · {item.title}</p></div></div>
    <section className="panel teaser-panel"><p className="eyebrow">Amount due</p>
      <p className="payment-amount">{money(item)}</p>
      {item.status === 'approved' ? <><h2>Transfer payment</h2>
        <p>Please transfer this amount to <strong>{item.transferEmail}</strong>.</p>
        <p>Payment reference: <strong>{item.title} · {item.id.slice(0, 8)}</strong></p>
        <p className="muted">Your download link will be sent after the Webshoot Inc. team confirms payment.</p></>
        : <><h2>Payment confirmed</h2><p>Your teaser is ready.</p>
          <a className="button primary" href={'/portal-api/teasers/' + item.id + '/download'}>Download teaser</a></>}
    </section>
  </>;
  if (payment && !loading) return <><a className="back-link" href="#/reviews">← Teaser reviews</a>
    <p>Payment details are not available for this teaser.</p></>;
  return <>
    {id && <a className="back-link" href="#/reviews">← All teaser reviews</a>}
    <div className="page-heading"><div><p className="eyebrow">Client workspace</p>
      <h1>{item ? item.title : 'Teaser reviews'}</h1><p className="subtitle">Review your project previews and delivery status.</p></div></div>
    {error && <p className="error" role="alert">{error}</p>}
    {loading && <p role="status">Loading previews…</p>}
    {!loading && !id && !items.length && <section className="panel"><h2>No previews yet</h2><p className="muted">Your team will share a teaser here when it is ready.</p></section>}
    {!id && <div className="project-grid">{items.map(t => <a className="project-card" key={t.id} href={'#/review/' + t.id}>
      <p className="eyebrow">{t.projectName}</p><h3>{t.title}</h3><div className="card-bottom"><span>{teaserStatus[t.status]}</span><span>→</span></div>
    </a>)}</div>}
    {id && !loading && !item && <p>Teaser not found.</p>}
    {item && <>
      <section className="panel teaser-panel"><p className="eyebrow">{item.projectName}</p>
        <h2>{teaserStatus[item.status]}</h2>
        {!['processing', 'failed'].includes(item.status) && <video key={item.id} className="teaser-video" controls
          controlsList="nodownload" disablePictureInPicture preload="metadata" onEnded={() => setWatched(true)} src={'/portal-api/teasers/' + item.id + '/preview'} />}
        {item.status === 'processing' && <p>Watermarked preview is being prepared.</p>}
        {item.status === 'failed' && <p>The team needs to retry this preview.</p>}
        {item.status === 'review' && <div className="actions">
          <button className="button secondary" disabled={busy} onClick={() => setEditing(!editing)}>Request changes</button>
          <button className="button primary" disabled={busy || !watched} onClick={() => void action('approve')}>Approve teaser</button>
        </div>}
        {item.status === 'review' && !watched && <p className="muted">Play the preview to the end to enable approval.</p>}
        {item.status === 'review' && editing && <form onSubmit={e => { e.preventDefault(); void action('feedback'); }}>
          <label className="field">Describe the changes<textarea required maxLength={4000} value={feedback} onChange={e => setFeedback(e.target.value)} /></label>
          <button className="button primary" disabled={busy || !feedback.trim()}>Send to team</button>
        </form>}
        {item.status === 'changes_requested' && <p>Your changes were sent to the team. {item.feedback}</p>}
      </section>
      {!payment && ['approved', 'paid'].includes(item.status) && <section className="panel teaser-panel">
        <a className="text-link" href={'#/payment/' + item.id}>View payment &amp; delivery →</a><p className="eyebrow">Payment &amp; delivery</p><h2>{item.status === 'paid' ? 'Payment confirmed' : 'Transfer payment'}</h2>
        <p className="payment-amount">{money(item)}</p>
        {item.status === 'approved' ? <><p>Please transfer this amount to <strong>{item.transferEmail}</strong>.</p>
          <p className="muted">Your download link will be sent after the Webshoot Inc. team confirms payment. Reference: {item.title} · {item.id.slice(0, 8)}</p></>
          : <a className="button primary" href={'/portal-api/teasers/' + item.id + '/download'}>Download teaser</a>}
      </section>}
    </>}
  </>;
}

export function DeliveryPage({ token }: { token: string }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true); setError('');
    try {
      const response = await fetch('/portal-api/teaser-delivery', { method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Portal-Request': '1' }, body: JSON.stringify({ token }) });
      if (!response.ok) throw new Error('This link is invalid or expired. Contact Webshoot Inc.');
      const url = URL.createObjectURL(await response.blob());
      const a = document.createElement('a'); a.href = url; a.download = 'teaser.mp4'; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { setError(err instanceof Error ? err.message : 'Download failed.'); }
    finally { setBusy(false); }
  }
  return <main className="login-page"><section className="panel login-panel delivery-panel"><p className="eyebrow">Webshoot Inc.</p>
    <h1>Teaser delivery</h1><p>Your confirmed teaser is ready to download.</p>
    {error && <p className="error" role="alert">{error}</p>}
    <button className="button primary" disabled={busy} onClick={() => void download()}>{busy ? 'Downloading…' : 'Download teaser'}</button>
  </section></main>;
}
