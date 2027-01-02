import React, { useEffect, useRef, useState } from 'react';
import { formatDate } from './data';
import { useBookingZone } from './booking';
import type { StaffProject, TeamWorkspace } from './team-api';
import { PdfExport } from './PdfExport';

const dayKey = (d: Date) => d.toISOString().slice(0, 10);
const utcDay = (year: number, month: number, day: number) => new Date(Date.UTC(year, month, day, 12));
function todayInZone(zone: string) {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', { timeZone: zone || undefined, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date());
    const part = (type: string) => parts.find(p => p.type === type)?.value ?? '';
    return `${part('year')}-${part('month')}-${part('day')}`;
  } catch { return dayKey(new Date()); }
}
function monthStart(day: string) { return day.slice(0, 7) + '-01'; }
function shiftMonth(day: string, amount: number) {
  const [year, month] = day.split('-').map(Number);
  return dayKey(utcDay(year, month - 1 + amount, 1));
}

type CalendarEvent = { project: StaffProject; date: string; kind: 'booking' | 'target' };
export function projectCalendarEvents(projects: StaffProject[]): CalendarEvent[] {
  const events: CalendarEvent[] = [];
  for (const project of projects) {
    if (project.status === 'Cancelled') continue;
    if (project.booking) events.push({ project, date: project.booking.date, kind: 'booking' });
    if (project.target && project.target !== project.booking?.date) {
      events.push({ project, date: project.target, kind: 'target' });
    }
  }
  return events.sort((a, b) => a.date.localeCompare(b.date) || a.kind.localeCompare(b.kind) ||
    (a.project.booking?.time ?? '').localeCompare(b.project.booking?.time ?? ''));
}

export function TeamCalendar({ workspace, keyValue, onProject }: { workspace: TeamWorkspace; keyValue: string; onProject: (id: string) => void }) {
  const zone = useBookingZone();
  const [today, setToday] = useState(() => todayInZone(''));
  const [month, setMonth] = useState(() => monthStart(today));
  const [selected, setSelected] = useState(today);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');
  const initialDay = useRef(today);
  useEffect(() => {
    const current = todayInZone(zone);
    const previous = initialDay.current;
    setToday(current);
    // The server time zone may arrive after the calendar first renders.
    setMonth(old => old === monthStart(previous) ? monthStart(current) : old);
    setSelected(old => old === previous ? current : old);
    initialDay.current = current;
  }, [zone]);
  const [year, monthNumber] = month.split('-').map(Number);
  const first = utcDay(year, monthNumber - 1, 1);
  const offset = (first.getUTCDay() + 6) % 7;
  const days = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  const cells = Array.from({ length: Math.ceil((offset + days) / 7) * 7 }, (_, i) => {
    const day = i - offset + 1;
    return day > 0 && day <= days ? dayKey(utcDay(year, monthNumber - 1, day)) : '';
  });
  const events = projectCalendarEvents(workspace.projects);
  const selectedEvents = events.filter(e => e.date === selected);
  function move(amount: number) {
    const next = shiftMonth(month, amount);
    setMonth(next); setSelected(next);
  }
  function goToday() { const current = todayInZone(zone); setToday(current); setMonth(monthStart(current)); setSelected(current); }
  async function exportCalendar(all: boolean) {
    setExporting(true); setExportError('');
    try {
      const response = await fetch('/portal-admin/calendar.ics' + (all ? '' : '?month=' + month), {
        headers: { 'X-Admin-Key': keyValue }, credentials: 'same-origin',
      });
      if (!response.ok) throw new Error('Calendar export failed. Please retry.');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url; link.download = 'webshoot-bookings' + (all ? '' : '-' + month.slice(0, 7)) + '.ics'; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { setExportError(err instanceof Error ? err.message : 'Calendar export failed. Please retry.'); }
    finally { setExporting(false); }
  }
  const monthLabel = new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(first);
  return <section className="panel team-calendar" aria-label="Booking calendar">
    <div className="calendar-heading"><div><p className="eyebrow">Scheduling</p><h2>Booking calendar</h2>
      <p className="muted">Project target dates and confirmed bookings · {zone || 'Loading time zone…'}</p>
      <p className="muted">Target dates are for planning and do not reserve a time slot. Calendar exports include confirmed bookings only.</p></div>
      <div className="actions"><button className="button secondary compact" onClick={() => move(-1)} aria-label="Previous month">←</button>
        <button className="button secondary compact" onClick={goToday}>Today</button>
        <button className="button secondary compact" onClick={() => move(1)} aria-label="Next month">→</button></div>
    </div>
    <div className="actions calendar-export"><button className="button secondary compact" disabled={exporting} onClick={() => void exportCalendar(false)}>Export month (.ics)</button>
      <button className="button secondary compact" disabled={exporting} onClick={() => void exportCalendar(true)}>Export all bookings (.ics)</button>
      <PdfExport keyValue={keyValue} path={'calendar.pdf?month=' + month} label="Month PDF" />
      <PdfExport keyValue={keyValue} path="calendar.pdf" label="All bookings PDF" /></div>
    {exportError && <p className="error" role="alert">{exportError}</p>}
    <h3 className="calendar-month" aria-live="polite">{monthLabel}</h3>
    <div className="calendar-grid">
      {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(d => <div className="calendar-weekday" key={d}>{d}</div>)}
      {cells.map((day, i) => {
        if (!day) return <div className="calendar-empty" key={'empty-' + i} />;
        const dayEvents = events.filter(e => e.date === day);
        const booked = dayEvents.filter(e => e.kind === 'booking').length;
        const targets = dayEvents.length - booked;
        return <button key={day} className={'calendar-day ' + (selected === day ? 'selected ' : '') + (today === day ? 'today' : '')}
          aria-pressed={selected === day} aria-label={formatDate(day) + ', ' + booked + ' bookings, ' + targets + ' targets'} onClick={() => setSelected(day)}>
          <strong>{Number(day.slice(-2))}</strong>{booked > 0 && <small>{booked} booked</small>}
          {targets > 0 && <small>{targets} target{targets === 1 ? '' : 's'}</small>}
        </button>;
      })}
    </div>
    <div className="calendar-details"><h3>{formatDate(selected)}</h3>
      {!selectedEvents.length && <p className="muted">No project dates or reservations for this date.</p>}
      {selectedEvents.map(({ project: p, kind }) => <button className="dashboard-row" key={p.id + kind} onClick={() => onProject(p.id)}>
        <span><strong>{p.name}</strong><small>{workspace.users.find(u => u.id === p.userId)?.name ?? 'Client'} · {p.status}</small></span>
        <span>{kind === 'booking' ? 'Reserved · ' + p.booking!.time + ' · ' + p.booking!.timeZone : 'Target date · Unreserved'} →</span>
      </button>)}
    </div>
  </section>;
}
