import React, { useState } from 'react';
import { services, type Service } from './data';
import { teamRequest, type StaffUser } from './team-api';

export function OpportunityHandoff({ opportunityId, title, projectId, users, keyValue, busy, onCreated, onProject }: {
  opportunityId: string; title: string; projectId?: string | null; users: StaffUser[]; keyValue: string;
  busy: boolean; onCreated: (row: { id: string; projectId: string | null; stage: string }) => void;
  onProject: (id: string) => void;
}) {
  const [client, setClient] = useState('');
  const [name, setName] = useState(title.slice(0, 150));
  const [service, setService] = useState<Service>('both');
  const [target, setTarget] = useState('');
  const [reserve, setReserve] = useState(false);
  const [bookingDate, setBookingDate] = useState('');
  const [time, setTime] = useState('');
  const [milestone, setMilestone] = useState('Project briefing');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  if (projectId) return <div className="actions opportunity-actions">
    <span className="muted">Linked to a client project</span>
    <button className="button secondary" onClick={() => onProject(projectId)}>Open project</button>
  </div>;
  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!window.confirm('Create a client project and mark this opportunity as won?' +
      (reserve ? ' The selected time will be reserved.' : ' No time slot will be reserved.'))) return;
    setWorking(true); setError('');
    try {
      const result = await teamRequest<{ opportunity: { id: string; projectId: string; stage: string } }>(
        keyValue, '/opportunities/' + encodeURIComponent(opportunityId) + '/project', 'POST', {
          user_id: client, name, service, target, milestone,
          booking: reserve ? { date: bookingDate, time } : null,
        });
      onCreated(result.opportunity);
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not create project.'); }
    finally { setWorking(false); }
  }
  return <details className="opportunity-actions">
    <summary>Create client project</summary>
    <form onSubmit={create}>
      <p className="muted">Select an existing client after reviewing the opportunity. The project will appear in their portal.</p>
      <label className="field">Client<select required value={client} onChange={e => setClient(e.target.value)}>
        <option value="">Select client</option>{users.map(u => <option key={u.id} value={u.id}>{u.name} · {u.email}</option>)}
      </select></label>
      {!users.length && <p className="muted">Create a client in the team workspace first.</p>}
      <label className="field">Project name<input required maxLength={150} value={name} onChange={e => setName(e.target.value)} /></label>
      <label className="field">Service<select value={service} onChange={e => setService(e.target.value as Service)}>
        {services.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
      </select></label>
      <label className="field">Target date<input type="date" required value={target} onChange={e => setTarget(e.target.value)} /></label>
      <label className="field">Next milestone<input required maxLength={200} value={milestone} onChange={e => setMilestone(e.target.value)} /></label>
      <label><input type="checkbox" checked={reserve} onChange={e => setReserve(e.target.checked)} /> Reserve a date and time now</label>
      {reserve && <><label className="field">Booking date<input type="date" required value={bookingDate} onChange={e => setBookingDate(e.target.value)} /></label>
        <label className="field">Booking time (studio time zone)<input type="time" required value={time} onChange={e => setTime(e.target.value)} /></label></>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions"><button className="button primary" disabled={busy || working || !client}>{working ? 'Creating…' : 'Create project'}</button></div>
    </form>
  </details>;
}
