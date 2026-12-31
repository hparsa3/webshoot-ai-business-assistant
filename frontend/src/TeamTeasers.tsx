import React, { useEffect, useState } from 'react';
import { teamRequest } from './team-api';
import { teaserStatus, money } from './TeaserReview';
import type { Teaser } from './TeaserReview';

function normalizeAmount(value: string) {
  return value.trim().replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
    .replace(/[٠-٩]/g, digit => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit))).replace(/[،٫,]/g, '.');
}

export function TeamTeasers({ projectId, keyValue }: { projectId: string; keyValue: string }) {
  const [items, setItems] = useState<(Teaser & { sourceType?: string; processingError?: string | null })[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [link, setLink] = useState('');
  const [busy, setBusy] = useState(false);
  const [amount, setAmount] = useState('');
  const [source, setSource] = useState<'upload' | 'drive'>('upload');
  const path = '/projects/' + encodeURIComponent(projectId) + '/teasers';
  async function load() {
    try { setItems(await teamRequest<(Teaser & { sourceType?: string; processingError?: string | null })[]>(keyValue, path)); }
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
    if (source === 'upload' && (!(file instanceof File) || !/\.mp4$/i.test(file.name) || !file.size)) {
      setError('Choose a non-empty MP4 video.'); return;
    }
    const normalizedAmount = normalizeAmount(amount);
    if (!/^\d{1,10}(?:\.\d{1,2})?$/.test(normalizedAmount) || Number(normalizedAmount) <= 0) {
      setError('Enter a positive amount with up to two decimal places, e.g. 1250.50.'); return;
    }
    const query = new URLSearchParams({ title: String(data.get('title')).trim(),
      amount: normalizedAmount, currency: String(data.get('currency')).trim().toUpperCase() });
    setBusy(true); setError(''); setNotice(''); setLink('');
    try {
      if (source === 'drive') {
        await teamRequest(keyValue, path + '/drive', 'POST', {
          title: query.get('title'), amount: normalizedAmount, currency: query.get('currency'), url: String(data.get('driveUrl')).trim(),
        });
      } else {
        await teamRequest(keyValue, path + '?' + query, 'POST', file);
      }
      form.reset(); setAmount('');
      setNotice(source === 'drive' ? 'Drive import queued. The watermarked preview is being prepared.' : 'Video uploaded. The watermarked preview is being prepared.');
      await load();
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
  async function removeTeaser(id: string, title: string) {
    if (!window.confirm('Permanently delete "' + title + '"? Its preview and original will be removed, and any download links will stop working.')) return;
    setBusy(true); setError(''); setNotice(''); setLink('');
    try {
      await teamRequest(keyValue, '/teasers/' + encodeURIComponent(id), 'DELETE');
      setItems(current => current.filter(item => item.id !== id));
      setNotice('Teaser deleted.');
      await load();
    } catch (err) { setError(err instanceof Error ? err.message : 'Delete failed.'); }
    finally { setBusy(false); }
  }
  return <section className="panel team-form teaser-panel"><h2>Teaser review &amp; delivery</h2>
    <p className="muted">Upload an MP4 or import a Google Drive file. A watermarked preview is generated for the client. Submit revised videos as a new teaser.</p>
    <form onSubmit={upload}>
      <label className="field">Teaser title<input name="title" maxLength={150} required /></label>
      <label className="field">Amount<input name="amount" type="text" inputMode="decimal" value={amount}
        onChange={e => setAmount(e.target.value)} placeholder="e.g. 1250.50" maxLength={14} required /></label>
      <label className="field">Currency code<input name="currency" placeholder="e.g. USD or CAD" pattern="[A-Za-z]{3}" maxLength={3} required /></label>
      <label className="field">Video source<select value={source} onChange={e => setSource(e.target.value as 'upload' | 'drive')}>
        <option value="upload">Upload MP4</option><option value="drive">Google Drive link</option>
      </select></label>
      {source === 'upload' ? <label className="field">Original MP4 video<input name="video" type="file" accept=".mp4,video/mp4" required /></label>
        : <><label className="field">Google Drive file link<input name="driveUrl" type="url" placeholder="https://drive.google.com/file/d/…/view" required /></label>
          <p className="muted">Use a file shared with anyone with the link. The portal imports the video and shows only its watermarked preview.</p></>}
      <button className="button primary" disabled={busy}>{source === 'drive' ? 'Import teaser' : 'Upload teaser'}</button>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="success-text" role="status">{notice}</p>}
    {link && <label className="field">Private download link · expires in 7 days<input readOnly value={link} onFocus={e => e.currentTarget.select()} /></label>}
    {items.map(t => <div className="profile-entry" key={t.id}><div><h3>{t.title}</h3>
      <p className="muted">{teaserStatus[t.status]} {money(t) && '· ' + money(t)}</p>
      {t.sourceType === 'drive' && <p className="muted">Google Drive</p>}
      {t.processingError && <p className="error">{t.processingError}</p>}
      {t.feedback && <p>Client feedback · {t.feedback}</p>}</div>
      <div className="teaser-actions">
      {t.status === 'processing' && <button className="button secondary" disabled={busy} onClick={() => { if (window.confirm('Retry only if preview processing was interrupted. Continue?')) void action(t.id, 'retry'); }}>Retry interrupted preview</button>}
      {t.status === 'failed' && <button className="button secondary" disabled={busy} onClick={() => void action(t.id, 'retry')}>Retry preview</button>}
      {t.status === 'approved' && <button className="button primary" disabled={busy} onClick={() => void action(t.id, 'confirm-payment')}>Confirm payment</button>}
      {t.status === 'paid' && <button className="button secondary" disabled={busy} onClick={() => void action(t.id, 'send-link')}>Issue new link</button>}
      <button className="button danger" disabled={busy} onClick={() => void removeTeaser(t.id, t.title)}>Delete teaser</button>
      </div>
    </div>)}
  </section>;
}
