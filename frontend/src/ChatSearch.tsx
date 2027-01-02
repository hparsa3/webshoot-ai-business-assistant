import React from 'react';

export function ChatSearch({ value, onChange, count, index, onNavigate }: {
  value: string; onChange: (value: string) => void; count: number; index: number; onNavigate: (index: number) => void;
}) {
  return <div className="chat-search-tools">
    <label className="field">Search this conversation<input type="search" value={value} onChange={e => onChange(e.target.value)} placeholder="Message text" /></label>
    {value.trim() && <div className="chat-search-navigation" role="status">
      <span>{count ? `${index % count + 1} of ${count} matching messages` : 'No matches'}</span>
      <button type="button" className="button secondary compact" disabled={!count} aria-label="Previous match" onClick={() => onNavigate((index - 1 + count) % count)}>←</button>
      <button type="button" className="button secondary compact" disabled={!count} aria-label="Next match" onClick={() => onNavigate((index + 1) % count)}>→</button>
    </div>}
  </div>;
}
