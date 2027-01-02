import React, { useEffect, useState } from 'react';
import { formatDate, statuses } from './data';
import type { Status } from './data';
import type { StaffProject, TeamWorkspace } from './team-api';

function localClock(now: Date, zone: string) {
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(now);
  } catch {
    parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(now);
  }
  const part = (type: string) => parts.find(p => p.type === type)?.value ?? '';
  return `${part('year')}-${part('month')}-${part('day')}T${part('hour')}:${part('minute')}`;
}

export function TeamDashboard({ workspace, onStatus, onProject, onMessages }: {
  workspace: TeamWorkspace; onStatus: (status: Status) => void; onProject: (id: string) => void; onMessages: (id?: string) => void;
}) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 60000);
    return () => window.clearInterval(timer);
  }, []);
  const read = new Set(workspace.teamReadMessageIds);
  const unread = workspace.messages.filter(m => m.author === 'You' && !read.has(m.id));
  const active = workspace.projects.filter(p => p.status !== 'Completed' && p.status !== 'Cancelled');
  const upcoming = workspace.projects.filter(p => p.booking &&
    (p.booking.date + 'T' + p.booking.time).slice(0, 16) >= localClock(now, p.booking.timeZone))
    .sort((a, b) => (a.booking!.date + a.booking!.time).localeCompare(b.booking!.date + b.booking!.time));
  const unreadProjects = workspace.projects.filter(p => unread.some(m => m.projectId === p.id));
  const clientName = (p: StaffProject) => workspace.users.find(u => u.id === p.userId)?.name ?? 'Client';
  return <section className="team-dashboard" aria-label="Team overview">
    <div className="team-metrics">
      <button onClick={() => onStatus('In progress')}><span>In progress</span><strong>{workspace.projects.filter(p => p.status === 'In progress').length}</strong><small>View projects →</small></button>
      <button onClick={() => onMessages()}><span>Unread messages</span><strong>{unread.length}</strong><small>Open inbox →</small></button>
      <div><span>Active projects</span><strong>{active.length}</strong><small>Excludes completed</small></div>
      <div><span>Upcoming bookings</span><strong>{upcoming.length}</strong><small>Reserved times</small></div>
    </div>
    <div className="dashboard-bottom">
      <section className="panel"><h2>Project status</h2>
        {statuses.map(status => <button className="dashboard-row" key={status} onClick={() => onStatus(status)}>
          <span>{status}</span><strong>{workspace.projects.filter(p => p.status === status).length} →</strong>
        </button>)}
      </section>
      <section className="panel"><h2>Upcoming bookings</h2>
        {!upcoming.length && <p className="muted">No upcoming reservations.</p>}
        {upcoming.slice(0, 5).map(p => <button className="dashboard-row" key={p.id} onClick={() => onProject(p.id)}>
          <span><strong>{p.name}</strong><small>{clientName(p)}</small></span>
          <span><small>{formatDate(p.booking!.date)} · {p.booking!.time}</small><small>{p.booking!.timeZone} →</small></span>
        </button>)}
      </section>
    </div>
    <section className="panel"><h2>Unread conversations</h2>
      {!unreadProjects.length && <p className="muted">All messages are read.</p>}
      {unreadProjects.map(p => <button className="dashboard-row" key={p.id} onClick={() => onMessages(p.id)}>
        <span><strong>{clientName(p)}</strong><small>{p.name}</small></span>
        <span className="unread-count">{unread.filter(m => m.projectId === p.id).length} new →</span>
      </button>)}
    </section>
  </section>;
}
