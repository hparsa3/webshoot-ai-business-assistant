import React, { useEffect, useState } from 'react';
import { teamRequest } from './team-api';
import { teaserStatus, money } from './TeaserReview';
import type { Teaser } from './TeaserReview';

function normalizeAmount(value: string) {
  return value.trim().replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
    .replace(/[٠-٩]/g, digit => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit))).replace(/[،٫,]/g, '.');
}

export function TeamTeasers({ projectId, keyValue }: { projectId: string; keyValue: string }) {
  const [items, setItems] = useState<Teaser[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [link, setLink] = useState('');
  const [busy, setBusy] = useState(false);
  const [amount, setAmount] = useState('');
  const path = '/projects/' + encodeURIComponent(projectId) + '/teasers';
  async function load() {
    try { setItems(await teamRequest<Teaser[]>(keyValue, path)); }
    catch (err) { setError(err instanceof Error ? err.message : 'Unable to load teasers.'); }
  }
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 15000);
    return () => clearInterval(timer);
  }, [projectId, keyValue]);
  async function upload(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget, data = new FormData(form), file = data.get('video');
    if (!(file instanceof File) || !/\.mp4$/i.test(file.name) || !file.size || file.size > 100 * 1024 * 1024) {
      setError('Choose an MP4 up to 100 MB.'); return;
    }
    const normalizedAmount = normalizeAmount(amount);
    if (!/^\d{1,10}(?:\.\d{1,2})?$/.test(normalizedAmount) || Number(normalizedAmount) <= 0) {
      setError('Enter a positive amount with up to two decimal places, e.g. 1250.50.'); return;
    }
    const query = new URLSearchParams({ title: String(data.get('title')).trim(),
      amount: normalizedAmount, currency: String(data.get('currency')).trim().toUpperCase() });
    setBusy(true); setError(''); setNotice(''); setLink('');
    try {
      await teamRequest(keyValue, path + '?' + query, 'POST', file);
      form.reset(); setAmount(''); setNotice('Video uploaded. The watermarked preview is being prepared.'); await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Upload failed.'); }
    finally { setBusy(false); }
  }
  async function action(id: string, kind: 'confirm-payment' | 'send-link' | 'retry') {
    if (kind === 'confirm-payment' && !window.confirm('Confirm that the transfer has arrived and release the original download?')) return;
    setBusy(true); setError(''); setNotice(''); setLink('');
    try {
      const result = await teamRequest<{ emailSent?: boolean; deliveryUrl?: string }>(keyValue, '/teasers/' + id + '/' + kind, 'POST');
      if (result.deliveryUrl) {
        setLink(result.deliveryUrl);
        setNotice(result.emailSent ? 'Download link emailed to the client.' : 'Email was not sent. Copy and share the link with the client.');
      } else setNotice('Preview retry started.');
      await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Action failed.'); }
    finally { setBusy(false); }
  }
  return <section className="panel team-form teaser-panel"><h2>Teaser review &amp; delivery</h2>
    <p className="muted">Upload an original MP4. A watermarked preview is generated for the client. After requested changes, upload the revised video as a new teaser.</p>
    <form onSubmit={upload}>
      <label className="field">Teaser title<input name="title" maxLength={150} required /></label>
      <label className="field">Amount<input name="amount" type="text" inputMode="decimal" value={amount}
        onChange={e => setAmount(e.target.value)} placeholder="e.g. 1250.50" maxLength={14} required /></label>
      <label className="field">Currency code<input name="currency" placeholder="e.g. USD or CAD" pattern="[A-Za-z]{3}" maxLength={3} required /></label>
      <label className="field">Original video · up to 100 MB<input name="video" type="file" accept=".mp4,video/mp4" required /></label>
      <button className="button primary" disabled={busy}>Upload teaser</button>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="success-text" role="status">{notice}</p>}
    {link && <label className="field">Private download link · expires in 7 days<input readOnly value={link} onFocus={e => e.currentTarget.select()} /></label>}
    {items.map(t => <div className="profile-entry" key={t.id}><div><h3>{t.title}</h3>
      <p className="muted">{teaserStatus[t.status]} {money(t) && '· ' + money(t)}</p>
      {t.feedback && <p>Client feedback · {t.feedback}</p>}</div>
      {t.status === 'processing' && <button className="button secondary" disabled={busy} onClick={() => { if (window.confirm('Retry only if preview processing was interrupted. Continue?')) void action(t.id, 'retry'); }}>Retry interrupted preview</button>}
      {t.status === 'failed' && <button className="button secondary" disabled={busy} onClick={() => void action(t.id, 'retry')}>Retry preview</button>}
      {t.status === 'approved' && <button className="button primary" disabled={busy} onClick={() => void action(t.id, 'confirm-payment')}>Confirm payment</button>}
      {t.status === 'paid' && <button className="button secondary" disabled={busy} onClick={() => void action(t.id, 'send-link')}>Issue new link</button>}
    </div>)}
  </section>;
}
