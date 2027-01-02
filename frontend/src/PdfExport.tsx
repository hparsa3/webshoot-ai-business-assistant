import React, { useState } from 'react';

export function PdfExport({ keyValue, path, disabled = false, label = 'Export PDF', base = '/portal-admin/exports/' }: {
  keyValue: string; path: string; disabled?: boolean; label?: string; base?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function download() {
    setBusy(true); setError('');
    try {
      const response = await fetch(base + path, { headers: { 'X-Admin-Key': keyValue }, credentials: 'same-origin' });
      if (!response.ok) throw new Error('PDF export failed. Please retry.');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a'); link.href = url; link.download = path.split('?')[0]; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { setError(err instanceof Error ? err.message : 'PDF export failed.'); }
    finally { setBusy(false); }
  }
  return <span className="pdf-export"><button type="button" className="button secondary compact" disabled={disabled || busy}
    onClick={() => void download()}>{busy ? 'Exporting…' : label}</button>{error && <small role="alert" className="error">{error}</small>}</span>;
}
