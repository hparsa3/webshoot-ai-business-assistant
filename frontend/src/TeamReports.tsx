import React, { useEffect, useState } from 'react';
import { formatTimestamp, serviceLabel } from './data';
import type { Service } from './data';
import { teamRequest } from './team-api';
import { PdfExport } from './PdfExport';

type Period = 'day' | 'week' | 'month' | 'year';
const metrics = ['created', 'confirmed', 'in_progress', 'awaiting_feedback', 'completed', 'cancelled', 'booking_released', 'planning'] as const;
type Metric = typeof metrics[number];
type Counts = Record<Metric, number>;
interface Report {
  period: Period; anchor: string; start: string; endExclusive: string; timeZone: string; totals: Counts;
  series: { label: string; counts: Counts }[]; services: { service: string; counts: Counts }[];
}
const labels: Record<Metric, string> = { created: 'Projects created', confirmed: 'Confirmed', in_progress: 'In progress',
  awaiting_feedback: 'Awaiting feedback', completed: 'Completed', cancelled: 'Cancelled', booking_released: 'Booking releases', planning: 'Planning' };
const periods: { id: Period; label: string }[] = [{ id: 'day', label: 'Daily' }, { id: 'week', label: 'Weekly' },
  { id: 'month', label: 'Monthly' }, { id: 'year', label: 'Yearly' }];

function shiftPeriod(start: string, period: Period, amount: number) {
  const date = new Date(start + 'T12:00:00Z');
  if (period === 'year') date.setUTCFullYear(date.getUTCFullYear() + amount);
  else if (period === 'month') date.setUTCMonth(date.getUTCMonth() + amount);
  else date.setUTCDate(date.getUTCDate() + amount * (period === 'week' ? 7 : 1));
  return date.toISOString().slice(0, 10);
}

function exportCsv(report: Report) {
  const rows = [['Period', ...metrics.map(m => labels[m])], ...report.series.map(row => [row.label, ...metrics.map(m => String(row.counts[m]))]),
    ['Total', ...metrics.map(m => String(report.totals[m]))]];
  const csv = rows.map(row => row.map(cell => '"' + cell.replace(/"/g, '""') + '"').join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a'); link.href = url; link.download = `webshoot-report-${report.period}-${report.start}.csv`; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function PerformanceReports({ keyValue }: { keyValue: string }) {
  const [period, setPeriod] = useState<Period>('month');
  const [anchor, setAnchor] = useState('');
  const [metric, setMetric] = useState<Metric>('completed');
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true;
    setReport(null); setError('');
    const params = new URLSearchParams({ period });
    if (anchor) params.set('anchor', anchor);
    void teamRequest<Report>(keyValue, '/reports?' + params.toString()).then(data => {
      if (active) { setReport(data); if (!anchor) setAnchor(data.anchor); }
    }).catch(err => { if (active) setError(err instanceof Error ? err.message : 'Could not load report.'); });
    return () => { active = false; };
  }, [keyValue, period, anchor, reload]);
  const max = Math.max(1, ...(report?.series.map(row => row.counts[metric]) ?? []));
  return <section className="panel team-reports"><div className="section-heading"><div><p className="eyebrow">Performance</p>
    <h2>Team reports</h2><p className="muted">Project activity by period and service.</p></div>
    <div className="actions export-actions"><button className="button secondary compact" disabled={!report} onClick={() => report && exportCsv(report)}>Export CSV</button>
    <PdfExport keyValue={keyValue} path={`performance.pdf?period=${period}&anchor=${anchor}`} disabled={!report} /></div></div>
    <div className="filters" aria-label="Report period">{periods.map(p => <button key={p.id} aria-pressed={period === p.id}
      className={period === p.id ? 'selected' : ''} onClick={() => setPeriod(p.id)}>{p.label}</button>)}</div>
    <div className="report-toolbar"><label className="field">Report date<input type="date" value={anchor} max="9998-12-31" onChange={e => { if (e.target.value) setAnchor(e.target.value); }} /></label>
      <div className="actions"><button className="button secondary compact" disabled={!report} onClick={() => report && setAnchor(shiftPeriod(report.start, period, -1))}>← Previous</button>
        <button className="button secondary compact" disabled={!report} onClick={() => report && setAnchor(shiftPeriod(report.start, period, 1))}>Next →</button>
        <button className="button secondary compact" onClick={() => { setAnchor(''); setReload(n => n + 1); }}>Current period</button>
        <button className="button secondary compact" onClick={() => setReload(n => n + 1)}>Refresh</button></div></div>
    {error && <p className="error" role="alert">{error}</p>}
    {!report && !error && <p role="status" className="muted">Loading report…</p>}
    {report && <><p className="muted report-range">{report.start} to {shiftPeriod(report.endExclusive, 'day', -1)} · {report.timeZone}</p>
      <div className="report-metrics">{metrics.map(m => <button key={m} className={metric === m ? 'chosen' : ''} onClick={() => setMetric(m)}>
        <span>{labels[m]}</span><strong>{report.totals[m]}</strong></button>)}</div>
      <section className="report-chart"><label className="field">Chart metric<select value={metric} onChange={e => setMetric(e.target.value as Metric)}>
        {metrics.map(m => <option key={m} value={m}>{labels[m]}</option>)}</select></label>
        <div className="report-bars" aria-label={labels[metric] + ' by period'}>{report.series.map(row => <div className="report-bar-column" key={row.label}
          title={`${row.label}: ${row.counts[metric]}`}><span>{row.counts[metric]}</span><div className="report-bar-track"><i style={{ height: `${row.counts[metric] / max * 100}%` }} /></div>
          <small>{row.label}</small></div>)}</div></section>
      <h3>By service</h3>{!report.services.length ? <p className="muted">No recorded activity in this period.</p> : <div className="report-table-wrap"><table className="report-table">
        <thead><tr><th>Service</th>{metrics.map(m => <th key={m}>{labels[m]}</th>)}</tr></thead><tbody>
          {report.services.map(row => <tr key={row.service}><th>{serviceLabel(row.service as Service)}</th>{metrics.map(m => <td key={m}>{row.counts[m]}</td>)}</tr>)}
        </tbody></table></div>}
      <p className="muted">Counts represent recorded events. A project entering the same status twice counts twice. Older activity is included only when history exists.</p>
    </>}
  </section>;
}

interface PaymentReport {
  period: Period; anchor: string; start: string; endExclusive: string; timeZone: string;
  totals: { currency: string; amount: string; count: number }[];
  series: { label: string; amounts: Record<string, string> }[];
  entries: { project: string; currency: string; amount: string; confirmedAt: string }[]; entryCount: number;
}

function moneyLabel(currency: string, amount: string) {
  const [whole, fraction = ''] = amount.split('.');
  return `${currency} ${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${fraction.padEnd(2, '0')}`;
}

function exportPayments(report: PaymentReport) {
  const currencies = report.totals.map(t => t.currency);
  const rows = [['Period', ...currencies], ...report.series.map(row => [row.label, ...currencies.map(c => row.amounts[c] ?? '0.00')]),
    ['Total', ...report.totals.map(t => t.amount)]];
  const csv = rows.map(row => row.map(cell => '"' + cell.replace(/"/g, '""') + '"').join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a'); link.href = url; link.download = `webshoot-payments-${report.period}-${report.start}.csv`; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function PaymentReports({ keyValue }: { keyValue: string }) {
  const [period, setPeriod] = useState<Period>('month');
  const [anchor, setAnchor] = useState('');
  const [currency, setCurrency] = useState('');
  const [report, setReport] = useState<PaymentReport | null>(null);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true;
    setReport(null); setError('');
    const params = new URLSearchParams({ period });
    if (anchor) params.set('anchor', anchor);
    void teamRequest<PaymentReport>(keyValue, '/reports/payments?' + params.toString()).then(data => {
      if (!active) return;
      setReport(data);
      if (!anchor) setAnchor(data.anchor);
      setCurrency(current => data.totals.some(t => t.currency === current) ? current : data.totals[0]?.currency ?? '');
    }).catch(err => { if (active) setError(err instanceof Error ? err.message : 'Could not load payments.'); });
    return () => { active = false; };
  }, [keyValue, period, anchor, reload]);
  const max = Math.max(1, ...(report?.series.map(row => Number(row.amounts[currency] ?? 0)) ?? []));
  return <section className="panel team-reports"><div className="section-heading"><div><p className="eyebrow">Payments</p>
    <h2>Confirmed payments</h2><p className="muted">Amounts confirmed by the team, grouped by currency.</p></div>
    <div className="actions export-actions"><button className="button secondary compact" disabled={!report} onClick={() => report && exportPayments(report)}>Export CSV</button>
    <PdfExport keyValue={keyValue} path={`payments.pdf?period=${period}&anchor=${anchor}`} disabled={!report} /></div></div>
    <div className="filters" aria-label="Payment report period">{periods.map(p => <button key={p.id} aria-pressed={period === p.id}
      className={period === p.id ? 'selected' : ''} onClick={() => setPeriod(p.id)}>{p.label}</button>)}</div>
    <div className="report-toolbar"><label className="field">Report date<input type="date" min="1900-01-01" max="9998-12-31" value={anchor}
      onChange={e => { if (e.target.value) setAnchor(e.target.value); }} /></label>
      <div className="actions"><button className="button secondary compact" disabled={!report} onClick={() => report && setAnchor(shiftPeriod(report.start, period, -1))}>← Previous</button>
        <button className="button secondary compact" disabled={!report} onClick={() => report && setAnchor(shiftPeriod(report.start, period, 1))}>Next →</button>
        <button className="button secondary compact" onClick={() => { setAnchor(''); setReload(n => n + 1); }}>Current period</button>
        <button className="button secondary compact" onClick={() => setReload(n => n + 1)}>Refresh</button></div></div>
    {error && <p className="error" role="alert">{error}</p>}{!report && !error && <p className="muted" role="status">Loading payments…</p>}
    {report && <><p className="muted report-range">{report.start} to {shiftPeriod(report.endExclusive, 'day', -1)} · {report.timeZone}</p>
      {!report.totals.length && <p className="muted">No confirmed payments in this period.</p>}
      <div className="report-metrics">{report.totals.map(t => <button key={t.currency} className={currency === t.currency ? 'chosen' : ''} onClick={() => setCurrency(t.currency)}>
        <span>{t.currency} · {t.count} confirmations</span><strong>{moneyLabel(t.currency, t.amount)}</strong></button>)}</div>
      {currency && <section className="report-chart"><label className="field">Chart currency<select value={currency} onChange={e => setCurrency(e.target.value)}>
        {report.totals.map(t => <option key={t.currency}>{t.currency}</option>)}</select></label>
        <div className="report-bars" aria-label={'Confirmed payments in ' + currency}>{report.series.map(row => <div className="report-bar-column" key={row.label}
          title={row.label + ': ' + moneyLabel(currency, row.amounts[currency] ?? '0.00')}><span>{Number(row.amounts[currency] ?? 0).toLocaleString()}</span>
          <div className="report-bar-track"><i style={{ height: `${Number(row.amounts[currency] ?? 0) / max * 100}%` }} /></div><small>{row.label}</small></div>)}</div></section>}
      {!!report.entries.length && <><h3>Recent confirmations</h3><div className="report-table-wrap"><table className="report-table"><thead><tr><th>Project</th><th>Confirmed at</th><th>Amount</th></tr></thead>
        <tbody>{report.entries.map((entry, i) => <tr key={i}><td>{entry.project}</td><td>{formatTimestamp(entry.confirmedAt)}</td><td>{moneyLabel(entry.currency, entry.amount)}</td></tr>)}</tbody></table></div>
        {report.entryCount > report.entries.length && <p className="muted">Showing the latest {report.entries.length} of {report.entryCount} confirmations. CSV includes all period totals.</p>}</>}
      <p className="muted">These are manually confirmed payments. Currency totals are separate and do not include exchange rates or refunds.</p>
    </>}
  </section>;
}

export function TeamReports({ keyValue }: { keyValue: string }) {
  const [view, setView] = useState<'performance' | 'payments'>('performance');
  return <><div className="filters" aria-label="Report type"><button className={view === 'performance' ? 'selected' : ''} onClick={() => setView('performance')}>Performance</button>
    <button className={view === 'payments' ? 'selected' : ''} onClick={() => setView('payments')}>Payments</button></div>
    {view === 'performance' ? <PerformanceReports keyValue={keyValue} /> : <PaymentReports keyValue={keyValue} />}</>;
}
