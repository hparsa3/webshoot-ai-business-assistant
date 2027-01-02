import React, { useEffect, useState } from 'react';
import { teamRequest } from './team-api';
import { PdfExport } from './PdfExport';

interface Transaction { id: string; account: string; reference: string; date: string; description: string;
  amount: string; status: 'unmatched' | 'matched' | 'ignored'; ledger_id: string | null; reason: string | null }
interface Candidate { id: string; date: string; description: string; counterparty: string; amount: string }
interface BankReport { transactions: Transaction[]; totals: Record<Transaction['status'], { count: number; amount: string }> }
interface BankEvent { action: string; at: string }

async function bankDownload(key: string, path: string, name: string) {
  const response = await fetch('/portal-admin/bank/' + path, { headers: { 'X-Admin-Key': key } });
  if (!response.ok) throw new Error('Download failed.');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a'); link.href = url; link.download = name; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function TransactionDetails({ row, keyValue, refresh }: { row: Transaction; keyValue: string; refresh: () => void }) {
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [events, setEvents] = useState<BankEvent[]>([]);
  const [selected, setSelected] = useState('');
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    Promise.all([teamRequest<Candidate[]>(keyValue, '/bank/transactions/' + row.id + '/candidates'),
      teamRequest<BankEvent[]>(keyValue, '/bank/transactions/' + row.id + '/audit')])
      .then(([c, a]) => { if (active) { setCandidates(c); setEvents(a); } })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [keyValue, row.id]);
  async function action(name: string, data?: unknown) {
    setBusy(true); setError('');
    try { await teamRequest(keyValue, '/bank/transactions/' + row.id + '/' + name, 'POST', data); refresh(); }
    catch (err) { setError(err instanceof Error ? err.message : 'Action failed.'); }
    finally { setBusy(false); }
  }
  return <div className="ledger-documents">
    {row.status === 'unmatched' ? <>
      <label className="field">Matching ledger entry<select value={selected} onChange={e => setSelected(e.target.value)}>
        <option value="">Select an exact CAD amount match</option>{candidates.map(c =>
          <option key={c.id} value={c.id}>{c.date} · {c.counterparty} · {c.description} · CAD {c.amount}</option>)}</select></label>
      {!candidates.length && <p className="muted">No exact amount matches found.</p>}
      <div className="actions"><button className="button primary compact" disabled={!selected || busy}
        onClick={() => void action('match', { ledger_id: selected })}>Match</button></div>
      <label className="field">Reason to exclude<input value={reason} maxLength={1000} onChange={e => setReason(e.target.value)} /></label>
      <button className="button secondary compact" disabled={!reason.trim() || busy} onClick={() => void action('ignore', { reason })}>Exclude</button>
    </> : <><p className="muted">{row.status === 'matched' ? 'Linked to ' + row.ledger_id : row.reason}</p>
      <button className="button secondary compact" disabled={busy} onClick={() => void action('reset')}>Return to unmatched</button></>}
    <details><summary>Reconciliation history</summary>{events.map((e, i) => <p key={i}>{e.action} · {new Date(e.at).toLocaleString()}</p>)}</details>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}

export function TeamBank({ keyValue, embedded = false }: { keyValue: string; embedded?: boolean }) {
  const year = new Date().getFullYear();
  const [start, setStart] = useState(`${year}-01-01`);
  const [end, setEnd] = useState(`${year}-12-31`);
  const [account, setAccount] = useState('');
  const [filter, setFilter] = useState('');
  const [status, setStatus] = useState('unmatched');
  const [report, setReport] = useState<BankReport | null>(null);
  const [expanded, setExpanded] = useState('');
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const params = new URLSearchParams();
  if (start) params.set('start', start);
  if (end) params.set('end', end);
  if (filter) params.set('account', filter);
  const query = params.toString() ? '?' + params.toString() : '';
  useEffect(() => {
    let active = true; setReport(null); setError('');
    if (start && end && start > end) { setError('Start must be on or before end.'); return; }
    void teamRequest<BankReport>(keyValue, '/bank/report' + query).then(r => { if (active) setReport(r); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [keyValue, query, start, end, revision]);
  async function importFile(e: React.FormEvent) {
    e.preventDefault(); setError(''); setNotice('');
    if (!file || !account.trim()) return;
    if (file.size > 2_000_000) { setError('CSV must be 2 MB or less.'); return; }
    setBusy(true);
    try {
      const result = await teamRequest<{ added: number; skipped: number }>(keyValue, '/bank/import', 'POST',
        { account: account.trim(), csv: await file.text() });
      setNotice(`Imported ${result.added}; skipped ${result.skipped} duplicates.`);
      setFilter(account.trim()); setRevision(n => n + 1); setFile(null); setFileKey(n => n + 1);
    } catch (err) { setError(err instanceof Error ? err.message : 'Import failed.'); }
    finally { setBusy(false); }
  }
  function getFile(path: string, name: string) {
    void bankDownload(keyValue, path, name).catch(err => setError(err.message));
  }
  return <section className={embedded ? 'team-accounting inventory-bank' : 'panel team-accounting'}>
    <div className="section-heading"><div><p className="eyebrow">Accounting</p><h2>Bank reconciliation</h2>
      <p className="muted">Import CAD bank transactions and manually match them to ledger entries.</p></div></div>
    <form className="inventory-form" onSubmit={importFile}><h3>Import bank CSV</h3>
      <p className="muted">Use date (YYYY-MM-DD), description, amount and reference. Deposits are positive, withdrawals negative. Use a unique bank reference per account.</p>
      <div className="inventory-fields"><label className="field">Account label (CAD)<input required maxLength={100} value={account}
        onChange={e => setAccount(e.target.value)} placeholder="Operating account" /></label>
        <label className="field">CSV file<input key={fileKey} type="file" required accept=".csv,text/csv" onChange={e => setFile(e.target.files?.[0] ?? null)} /></label></div>
      <div className="actions"><button className="button primary" disabled={busy || !file || !account.trim()}>{busy ? 'Importing…' : 'Import CSV'}</button>
        <button type="button" className="button secondary" onClick={() => getFile('template.csv', 'bank-import-template.csv')}>Download template</button></div>
    </form>
    {notice && <p role="status" className="muted">{notice}</p>}{error && <p role="alert" className="error">{error}</p>}
    <div className="section-heading"><h3>Transactions</h3><div className="actions export-actions">
      <button className="button secondary compact" disabled={!report} onClick={() => getFile('report.csv' + query, 'webshoot-reconciliation.csv')}>Export CSV</button>
      <PdfExport keyValue={keyValue} base="/portal-admin/bank/" path={'report.pdf' + query} disabled={!report} /></div></div>
    <div className="report-toolbar"><label className="field">From<input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
      <label className="field">Through<input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
      <label className="field">Account filter<input value={filter} onChange={e => setFilter(e.target.value)} placeholder="All accounts" /></label></div>
    <div className="actions"><button className="button secondary compact" onClick={() => { setStart(''); setEnd(''); }}>All dates</button>
      <button className="button secondary compact" onClick={() => { setStart(`${year}-01-01`); setEnd(`${year}-12-31`); }}>This year</button></div>
    {report && <><div className="report-metrics">{(['unmatched', 'matched', 'ignored'] as const).map(s => <button key={s}
      className={status === s ? 'chosen' : ''} onClick={() => setStatus(s)}><span>{s}</span><strong>{report.totals[s].count}</strong>
      <small>CAD {report.totals[s].amount}</small></button>)}</div>
      {!report.transactions.some(t => t.status === status) && <p className="muted">No transactions with this status.</p>}
      {report.transactions.filter(t => t.status === status).map(t => <div className="ledger-entry" key={t.id}>
        <button className="dashboard-row" aria-expanded={expanded === t.id} onClick={() => setExpanded(expanded === t.id ? '' : t.id)}>
          <span><strong>{t.description}</strong><small>{t.date} · {t.account} · {t.reference}</small></span><strong>CAD {t.amount} {expanded === t.id ? '−' : '+'}</strong></button>
        {expanded === t.id && <TransactionDetails row={t} keyValue={keyValue} refresh={() => { setExpanded(''); setRevision(n => n + 1); }} />}</div>)}</>}
    <p className="muted">Matching requires one exact CAD amount per entry. Fees, split payments and FX differences require accountant review.</p>
  </section>;
}
