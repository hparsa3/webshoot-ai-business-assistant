import React, { useEffect, useRef, useState } from 'react';
import { PurchaseForm } from './TeamInventory';
import type { Purchase, PurchaseData } from './TeamInventory';
import { teamRequest } from './team-api';
import { PdfExport } from './PdfExport';

interface Entry extends Purchase { cad_total: string | null; cad_gst: string | null; cad_qst: string | null; needsReview: boolean }
interface Ledger {
  entries: Entry[];
  totals: { kind: string; total: string; gst: string; qst: string; count: number; needsReview: number }[];
}
interface DocumentInfo { id: string; filename: string; sha256: string }
interface Audit { action: string; at: string }
interface Review {
  entryCount: number;
  entries: { id: string; name: string; date: string; issues: string[] }[];
  unmatchedBank: { id: string; name: string; date: string; account: string }[];
}

function PeriodReview({ keyValue, query, revision }: { keyValue: string; query: string; revision: number }) {
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true; setReview(null); setError('');
    if (!query) return;
    void teamRequest<Review>(keyValue, '/accountant/review' + query).then(r => { if (active) setReview(r); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [keyValue, query, revision, refresh]);
  return <section className="ledger-entry">
    <div className="section-heading"><div><h3>Accountant review checklist</h3>
      <p className="muted">Check recorded information before exporting the selected period.</p></div>
      <div className="actions"><button className="button secondary compact" disabled={!query}
        onClick={() => setRefresh(n => n + 1)}>Refresh</button>
        <PdfExport keyValue={keyValue} base="/portal-admin/accountant/" path={'review.pdf' + query}
          label="Checklist PDF" disabled={!review} /></div></div>
    {!query && <p className="muted">Select a start and end date.</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {review && <><p>{review.entryCount} ledger entries · {review.entries.length} need review · {review.unmatchedBank.length} unmatched bank transactions</p>
      <details><summary>Ledger items to review ({review.entries.length})</summary>
        {review.entries.map(r => <p key={r.id}><strong>{r.name}</strong> · {r.date}<br />{r.issues.join(' · ')}</p>)}</details>
      <details><summary>Unmatched bank transactions ({review.unmatchedBank.length})</summary>
        {review.unmatchedBank.map(r => <p key={r.id}>{r.date} · {r.account} · {r.name}</p>)}</details>
      <p className="muted">This checklist covers recorded data. Have the accountant verify tax treatment and filing requirements.</p></>}
  </section>;
}

async function download(keyValue: string, path: string, filename: string) {
  const response = await fetch('/portal-admin/ledger/' + path, { headers: { 'X-Admin-Key': keyValue } });
  if (!response.ok) throw new Error('Download failed.');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a'); link.href = url; link.download = filename; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function EntryDocuments({ keyValue, id }: { keyValue: string; id: string }) {
  const [docs, setDocs] = useState<DocumentInfo[]>([]);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    Promise.all([teamRequest<DocumentInfo[]>(keyValue, '/ledger/entries/' + id + '/documents'),
      teamRequest<Audit[]>(keyValue, '/ledger/entries/' + id + '/audit')]).then(([d, a]) => {
      if (active) { setDocs(d); setAudit(a); }
    }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [keyValue, id, revision]);
  async function upload(file?: File) {
    if (!file) return;
    setError('');
    if (file.size > 10 * 1024 * 1024) { setError('Maximum document size is 10 MB.'); return; }
    setBusy(true);
    try {
      await teamRequest(keyValue, '/ledger/entries/' + id + '/documents?filename=' + encodeURIComponent(file.name), 'POST', file);
      setRevision(n => n + 1);
    } catch (err) { setError(err instanceof Error ? err.message : 'Upload failed.'); }
    finally { setBusy(false); }
  }
  return <div className="ledger-documents"><label className="field">Attach original receipt or invoice (PDF, PNG, JPEG · 10 MB)
    <input type="file" accept=".pdf,.png,.jpg,.jpeg" disabled={busy} onChange={e => { void upload(e.target.files?.[0]); e.target.value = ''; }} /></label>
    {docs.map(d => <button key={d.id} className="button secondary compact" onClick={() => void download(keyValue, 'documents/' + d.id, d.filename)
      .catch(err => setError(err.message))}>{d.filename}</button>)}
    <details><summary>Change history ({audit.length})</summary>{audit.map((a, i) => <p key={i}>{a.action} · {new Date(a.at).toLocaleString()}</p>)}</details>
    {error && <p className="error" role="alert">{error}</p>}</div>;
}

export function TeamAccounting({ keyValue }: { keyValue: string }) {
  const year = new Date().getFullYear();
  const [start, setStart] = useState(`${year}-01-01`);
  const [end, setEnd] = useState(`${year}-12-31`);
  const [report, setReport] = useState<Ledger | null>(null);
  const [kind, setKind] = useState<'purchase' | 'sale'>('purchase');
  const [editing, setEditing] = useState<Purchase | null>(null);
  const [expanded, setExpanded] = useState('');
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [packaging, setPackaging] = useState(false);
  const form = useRef<HTMLDivElement>(null);
  const params = new URLSearchParams();
  if (start) params.set('start', start);
  if (end) params.set('end', end);
  const query = params.toString() ? '?' + params : '';
  useEffect(() => {
    let active = true; setReport(null); setError('');
    if (start && end && start > end) { setError('Start must be on or before end.'); return; }
    void teamRequest<Ledger>(keyValue, '/ledger/report' + query).then(r => { if (active) setReport(r); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [keyValue, query, start, end, revision]);
  async function save(data: PurchaseData, id?: string) {
    await teamRequest(keyValue, '/inventory/entries' + (id ? '/' + id : ''), id ? 'PUT' : 'POST', data);
    setEditing(null); setRevision(n => n + 1); setNotice('Ledger entry saved. Attach supporting documents from the entry row.');
    return true;
  }
  async function voidEntry(id: string) {
    if (!window.confirm('Void this entry? It will be excluded from reports and retained in the audit history.')) return;
    try {
      await teamRequest(keyValue, '/inventory/entries/' + id, 'DELETE');
      if (editing?.id === id) setEditing(null);
      setRevision(n => n + 1); setNotice('Entry voided.');
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not void entry.'); }
  }
  function edit(p: Entry) {
    setKind(p.entry_type ?? 'purchase'); setEditing(p); form.current?.scrollIntoView({ behavior: 'smooth' });
  }
  const setYear = (y: number) => { setStart(`${y}-01-01`); setEnd(`${y}-12-31`); };
  async function exportPackage() {
    if (!start || !end || start > end) return;
    setPackaging(true); setError('');
    try {
      const response = await fetch('/portal-admin/accountant/package.zip' + query, {
        headers: { 'X-Admin-Key': keyValue }, credentials: 'same-origin',
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === 'string' ? body.detail : 'Package export failed.');
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a'); link.href = url;
      link.download = `webshoot-accountant-${start}-${end}.zip`; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { setError(err instanceof Error ? err.message : 'Package export failed.'); }
    finally { setPackaging(false); }
  }
  return <section className="panel team-accounting">
    <div className="section-heading"><div><p className="eyebrow">Bookkeeping · Québec</p><h2>Accounting ledger</h2>
      <p className="muted">Record sales and purchases for accountant review. Use invoice dates for reporting periods.</p></div></div>
    <div className="filters">{(['purchase', 'sale'] as const).map(k => <button key={k} className={kind === k ? 'selected' : ''}
      onClick={() => { setKind(k); setEditing(null); }}>{k === 'purchase' ? 'Purchase' : 'Sale'}</button>)}</div>
    <div ref={form}><PurchaseForm key={kind + ':' + (editing?.id ?? 'new')} kind={kind} purchase={editing} onSave={save}
      onCancel={() => setEditing(null)} /></div>
    {notice && <p role="status" className="muted">{notice}</p>}
    <div className="section-heading"><h3>Accountant report</h3><div className="actions export-actions">
      <button className="button secondary compact" disabled={!report} onClick={() => void download(keyValue, 'report.csv' + query, 'webshoot-accounting.csv')
        .catch(err => setError(err.message))}>Export CSV</button>
      <PdfExport keyValue={keyValue} base="/portal-admin/ledger/" path={'report.pdf' + query} disabled={!report} /></div></div>
    <div className="filters"><button onClick={() => setYear(year)}>This year</button><button onClick={() => setYear(year - 1)}>Last year</button>
      <button onClick={() => { setStart(''); setEnd(''); }}>All time</button></div>
    <div className="report-toolbar"><label className="field">From<input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
      <label className="field">Through<input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label></div>
    <PeriodReview keyValue={keyValue} query={start && end && start <= end ? query : ''} revision={revision} />
    <div className="accountant-package">
      <div><strong>Accountant package</strong><p className="muted">Ledger and bank reports, receipts, audit history and a file integrity manifest for the selected dates.</p></div>
      <button className="button secondary compact" disabled={!report || !start || !end || start > end || packaging}
        onClick={() => void exportPackage()}>{packaging ? 'Preparing ZIP…' : 'Download ZIP'}</button>
    </div>
    {error && <p role="alert" className="error">{error}</p>}
    {report && <><div className="report-metrics">{report.totals.map(t => <div className="inventory-total" key={t.kind}>
      <span>{t.kind} · CAD gross</span><strong>{t.total}</strong><small>GST {t.gst} · QST {t.qst}</small>
      <small>{t.count} entries · {t.needsReview} need review</small></div>)}</div>
      {!report.entries.length && <p className="muted">No entries in this period.</p>}
      {report.entries.map(p => <div className="ledger-entry" key={p.id}><div className="section-heading">
        <div><strong>{p.item}</strong><small>{p.invoice_date || p.purchase_date} · {p.entry_type} · {p.vendor} · {p.currency} {p.total}
          {p.needsReview ? ' · Review needed' : ''}</small></div><div className="actions">
          <button className="button secondary compact" onClick={() => edit(p)}>Edit</button>
          <button className="button danger compact" onClick={() => void voidEntry(p.id)}>Void</button>
          <button className="button secondary compact" aria-expanded={expanded === p.id}
            onClick={() => setExpanded(expanded === p.id ? '' : p.id)}>Documents & history</button></div></div>
        {expanded === p.id && <EntryDocuments keyValue={keyValue} id={p.id} />}</div>)}</>}
    <p className="muted">Totals use recorded values. Unknown tax or exchange rates are excluded from their respective totals. Sales are entered manually and are not imported from portal payments. Have your accountant verify tax eligibility, fiscal dates and supporting documents.</p>
  </section>;
}
