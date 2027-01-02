import React, { useEffect, useRef, useState } from 'react';
import { teamRequest } from './team-api';

interface Purchase {
  id: string; purchase_date: string; vendor: string; item: string; category: string;
  quantity: number; total: string; tax: string | null; currency: string; receipt: string; notes: string;
}
interface InventoryReport {
  count: number; purchases: Purchase[];
  totals: { currency: string; total: string; tax: string; count: number; unknownTax: number }[];
  categories: { category: string; currency: string; total: string }[];
}
type PurchaseData = Omit<Purchase, 'id'>;
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const blank = (): PurchaseData => ({ purchase_date: today(), vendor: '', item: '', category: '', quantity: 1,
  total: '', tax: null, currency: 'CAD', receipt: '', notes: '' });
const money = (currency: string, value: string) => {
  const [whole, fraction = ''] = value.split('.');
  return currency + ' ' + whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + fraction.padEnd(2, '0');
};

function PurchaseForm({ purchase, onSave, onCancel }: {
  purchase: Purchase | null; onSave: (data: PurchaseData, id?: string) => Promise<boolean>; onCancel: () => void;
}) {
  const [data, setData] = useState<PurchaseData>(() => purchase ? { ...purchase } : blank());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const change = (key: keyof PurchaseData, value: string | number | null) => setData(d => ({ ...d, [key]: value }));
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setError(''); setBusy(true);
    try {
      const { purchase_date, vendor, item, category, quantity, total, tax, currency, receipt, notes } = data;
      if (await onSave({ purchase_date, vendor, item, category, quantity, total, tax: tax || null, currency, receipt, notes }, purchase?.id)) {
        if (!purchase) setData(blank());
      }
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save purchase.'); }
    finally { setBusy(false); }
  }
  return <form className="inventory-form" onSubmit={submit}>
    <h3>{purchase ? 'Edit purchase' : 'Record a purchase'}</h3>
    <div className="inventory-fields">
      <label className="field">Purchase date<input type="date" required value={data.purchase_date} onChange={e => change('purchase_date', e.target.value)} /></label>
      <label className="field">Vendor<input required maxLength={200} value={data.vendor} onChange={e => change('vendor', e.target.value)} placeholder="Supplier name" /></label>
      <label className="field">Item or expense<input required maxLength={200} value={data.item} onChange={e => change('item', e.target.value)} placeholder="Camera, software…" /></label>
      <label className="field">Category<input required maxLength={100} list="inventory-categories" value={data.category} onChange={e => change('category', e.target.value)} placeholder="Equipment" /></label>
      <datalist id="inventory-categories">{['Equipment', 'Software', 'Supplies', 'Travel', 'Other'].map(c => <option key={c} value={c} />)}</datalist>
      <label className="field">Quantity<input type="number" min="1" max="1000000" step="1" required value={data.quantity || ''} onChange={e => change('quantity', Number(e.target.value))} /></label>
      <label className="field">Currency<input required pattern="[A-Z]{3}" maxLength={3} value={data.currency} onChange={e => change('currency', e.target.value.toUpperCase())} placeholder="CAD" /></label>
      <label className="field">Total paid (including tax)<input type="number" required min="0.01" max="999999999999.99" step="0.01" value={data.total} onChange={e => change('total', e.target.value)} /></label>
      <label className="field">Tax included (optional)<input type="number" min="0" step="0.01" value={data.tax ?? ''} onChange={e => change('tax', e.target.value || null)} /></label>
      <label className="field inventory-wide">Receipt or invoice reference<input maxLength={500} value={data.receipt} onChange={e => change('receipt', e.target.value)} placeholder="Invoice number or file reference" /></label>
      <label className="field inventory-wide">Notes<textarea maxLength={4000} value={data.notes} onChange={e => change('notes', e.target.value)} /></label>
    </div>
    {error && <p role="alert" className="error">{error}</p>}
    <div className="actions"><button className="button primary" disabled={busy}>{busy ? 'Saving…' : purchase ? 'Save changes' : 'Save purchase'}</button>
      {purchase && <button type="button" className="button secondary" onClick={onCancel}>Cancel</button>}</div>
  </form>;
}

export function TeamInventory({ keyValue }: { keyValue: string }) {
  const year = new Date().getFullYear();
  const [start, setStart] = useState(`${year}-01-01`);
  const [end, setEnd] = useState(`${year}-12-31`);
  const [report, setReport] = useState<InventoryReport | null>(null);
  const [editing, setEditing] = useState<Purchase | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [exporting, setExporting] = useState(false);
  const formRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (editing) formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [editing]);
  const valid = !start || !end || start <= end;
  const params = new URLSearchParams();
  if (start) params.set('start', start);
  if (end) params.set('end', end);
  const query = params.toString() ? '?' + params.toString() : '';
  useEffect(() => {
    let active = true;
    setReport(null); setError('');
    if (!valid) { setError('Start date must be on or before end date.'); return; }
    void teamRequest<InventoryReport>(keyValue, '/inventory/report' + query).then(r => {
      if (active) setReport(r);
    }).catch(err => { if (active) setError(err instanceof Error ? err.message : 'Could not load inventory.'); });
    return () => { active = false; };
  }, [keyValue, query, valid, reload]);
  async function save(data: PurchaseData, id?: string) {
    await teamRequest(keyValue, '/inventory/purchases' + (id ? '/' + encodeURIComponent(id) : ''), id ? 'PUT' : 'POST', data);
    setNotice(id ? 'Purchase updated.' : 'Purchase recorded. Adjust the report dates if it is outside this period.');
    setEditing(null); setFormKey(n => n + 1); setReload(n => n + 1);
    return true;
  }
  async function remove(p: Purchase) {
    if (!window.confirm('Delete this purchase record? This cannot be undone.')) return;
    try {
      await teamRequest(keyValue, '/inventory/purchases/' + encodeURIComponent(p.id), 'DELETE');
      if (editing?.id === p.id) { setEditing(null); setFormKey(n => n + 1); }
      setNotice('Purchase deleted.'); setReload(n => n + 1);
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not delete purchase.'); }
  }
  async function exportCsv() {
    setExporting(true); setError('');
    try {
      const response = await fetch('/portal-admin/inventory/report.csv' + query, { headers: { 'X-Admin-Key': keyValue } });
      if (!response.ok) throw new Error('Export failed. Please retry.');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a'); link.href = url;
      link.download = `webshoot-purchases-${start || 'all'}-${end || 'all'}.csv`; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { setError(err instanceof Error ? err.message : 'Export failed.'); }
    finally { setExporting(false); }
  }
  const setYear = (y: number) => { setStart(`${y}-01-01`); setEnd(`${y}-12-31`); };
  return <section className="panel team-inventory">
    <div className="section-heading"><div><p className="eyebrow">Company records</p><h2>Inventory & purchases</h2>
      <p className="muted">Record company purchases and export a dated ledger for bookkeeping.</p></div>
      <button className="button secondary" disabled={!report || exporting} onClick={exportCsv}>{exporting ? 'Exporting…' : 'Export CSV'}</button></div>
    {notice && <p role="status" className="muted">{notice}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    <div ref={formRef}><PurchaseForm key={formKey + ':' + (editing?.id ?? 'new')} purchase={editing} onSave={save}
      onCancel={() => { setEditing(null); setFormKey(n => n + 1); }} /></div>
    <section className="inventory-ledger"><h3>Purchase reports</h3>
      <div className="filters"><button onClick={() => setYear(year)}>This year</button><button onClick={() => setYear(year - 1)}>Last year</button>
        <button onClick={() => { setStart(''); setEnd(''); }}>All time</button></div>
      <div className="report-toolbar"><label className="field">From<input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
        <label className="field">Through (inclusive)<input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label></div>
      {!report && !error && <p role="status">Loading purchases…</p>}
      {report && <>
        <p className="muted">{report.count} purchase records in this period</p>
        <div className="report-metrics">{report.totals.map(t => <div className="inventory-total" key={t.currency}>
          <span>{t.currency} · Total paid</span><strong>{money(t.currency, t.total)}</strong>
          <small>Recorded tax: {money(t.currency, t.tax)}{t.unknownTax ? ` · ${t.unknownTax} without tax details` : ''}</small>
        </div>)}</div>
        {!!report.categories.length && <details className="inventory-categories"><summary>Totals by category</summary>
          {report.categories.map(c => <p key={c.category + c.currency}>{c.category} · {money(c.currency, c.total)}</p>)}</details>}
        {!report.purchases.length ? <p className="muted">No purchases in this period.</p> :
          <div className="report-table-wrap"><table className="report-table"><thead><tr><th>Date</th><th>Item / vendor</th><th>Category</th>
            <th>Qty</th><th>Total</th><th>Tax</th><th>Actions</th></tr></thead><tbody>
            {report.purchases.map(p => <tr key={p.id}><td>{p.purchase_date}</td><td><strong>{p.item}</strong><br /><small>{p.vendor}</small></td>
              <td>{p.category}</td><td>{p.quantity}</td><td>{money(p.currency, p.total)}</td><td>{p.tax === null ? '—' : money(p.currency, p.tax)}</td>
              <td><div className="actions"><button className="button secondary compact" onClick={() => { setEditing(p); setNotice(''); }}>Edit</button>
                <button className="button danger compact" onClick={() => void remove(p)}>Delete</button></div></td></tr>)}
          </tbody></table></div>}
      </>}
      <p className="muted">Keep original receipts and invoices. CSV exports the selected period. Currency totals are separate.</p>
    </section>
  </section>;
}
