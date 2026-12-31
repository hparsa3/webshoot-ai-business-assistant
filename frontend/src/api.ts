import type { Message, PortalFile, Project, Service } from './data';

export interface PortalUser { id: string; name: string; email: string }
export interface Workspace { user: PortalUser; projects: Project[]; messages: Message[]; files: PortalFile[]; readMessageIds: string[] }

export function uploadProjectFile(projectId: string, file: File, progress: (value: number) => void): Promise<PortalFile> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/portal-api/projects/' + encodeURIComponent(projectId) + '/files?name=' + encodeURIComponent(file.name));
    xhr.setRequestHeader('X-Portal-Request', '1');
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = e => { if (e.lengthComputable) progress(Math.round(e.loaded / e.total * 100)); };
    xhr.onerror = () => reject(new PortalError('Upload failed. Check your connection and retry.', 0));
    xhr.onabort = () => reject(new PortalError('Upload cancelled.', 0));
    xhr.onload = () => {
      let body: any;
      try { body = JSON.parse(xhr.responseText); } catch { body = null; }
      if (xhr.status >= 200 && xhr.status < 300 && body?.id) resolve(body as PortalFile);
      else reject(new PortalError(typeof body?.detail === 'string' ? body.detail : 'Upload failed. Please retry.', xhr.status));
    };
    xhr.send(file);
  });
}

export class PortalError extends Error {
  constructor(message: string, public status: number) { super(message); }
}
export function encodeMessageImage(file: File): Promise<string> {
  const type = file.type.toLowerCase();
  const supported = ['image/png', 'image/jpeg', 'image/jpg'].includes(type)
    || (!type && /\.(png|jpe?g)$/i.test(file.name));
  if (!supported || file.size > 5 * 1024 * 1024 || !file.size)
    return Promise.reject(new Error('Choose a JPG, JPEG or PNG image up to 5 MB.'));
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.onerror = () => reject(new Error('Could not read the image.'));
    reader.readAsDataURL(file);
  });
}
export async function portalRequest<T>(path: string, method = 'GET', data?: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/portal-api' + path, {
      method, credentials: 'same-origin', cache: 'no-store', signal,
      headers: { 'Content-Type': 'application/json', 'X-Portal-Request': '1' },
      body: data === undefined ? undefined : JSON.stringify(data),
    });
  } catch { throw new PortalError('Unable to connect. Please try again.', 0); }
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new PortalError(typeof body?.detail === 'string' ? body.detail : 'The request could not be completed.', response.status);
  return body as T;
}

export interface InquiryPayload {
  client_name: string;
  email: string;
  service_type: Service;
  event_date: string | null;
  booking_date: string | null;
  booking_time: string | null;
  message: string;
}
export async function submitInquiry(payload: InquiryPayload): Promise<{ id: string; status: string }> {
  let response: Response;
  try {
    response = await fetch('/inquiries', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
  } catch {
    throw new Error('Unable to connect. Check your connection and try again.');
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Please check your details and try again.');
  }
  if (!body?.id) throw new Error('The server returned an unexpected response. Please try again.');
  return body;
}
