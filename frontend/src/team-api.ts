import type { Message, PortalFile, Project } from './data';
import type { PortalUser } from './api';

export interface StaffProject extends Project { userId: string; createdAt?: string | null }
export interface StaffUser extends PortalUser { lastLoginAt: string | null; invitationPending?: boolean }
export interface TeamWorkspace { users: StaffUser[]; projects: StaffProject[]; messages: Message[]; teamReadMessageIds: string[] }
export interface ClientDetail {
  client: StaffUser;
  projects: (StaffProject & { createdAt: string | null })[];
  messages: Message[];
  inquiries: { id: string; service: string; message: string; eventDate: string | null; bookingDate: string | null; bookingTime: string | null; createdAt: string | null; projectId: string | null }[];
}

export async function teamRequest<T>(key: string, path: string, method = 'GET', data?: unknown): Promise<T> {
  const raw = data instanceof File;
  let response: Response;
  try {
    response = await fetch('/portal-admin' + path, {
      method, credentials: 'same-origin',
      headers: { 'X-Admin-Key': key, ...(data === undefined ? {} : { 'Content-Type': raw ? 'application/octet-stream' : 'application/json' }) },
      body: data === undefined ? undefined : raw ? data : JSON.stringify(data),
    });
  } catch { throw new Error('Unable to connect. Please retry.'); }
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `The request could not be completed (HTTP ${response.status}).`);
  return body as T;
}

export async function teamDownload(key: string, file: PortalFile) {
  const response = await fetch('/portal-admin/files/' + encodeURIComponent(file.id) + '/download', { headers: { 'X-Admin-Key': key } });
  if (!response.ok) throw new Error('Download failed. Please retry.');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url; link.download = file.name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
