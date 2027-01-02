export type Status = 'In progress' | 'Awaiting feedback' | 'Planning' | 'Completed' | 'Confirmed' | 'Cancelled';
export type FileStatus = 'Ready' | 'In review' | 'Processing';
export type Service = 'photography' | 'videography' | 'both' | 'website_design' | 'music_production' | 'music_video';

export const services: { id: Service; label: string; description: string; prompt: string }[] = [
  { id: 'photography', label: 'Photography', description: 'Portraits, events and brand imagery', prompt: 'Describe the shoot, location and desired images.' },
  { id: 'videography', label: 'Videography', description: 'Films, interviews and content', prompt: 'Describe what you want filmed and the intended format.' },
  { id: 'both', label: 'Photo + video', description: 'Combined photo and video coverage', prompt: 'Describe the event and the photo and video coverage needed.' },
  { id: 'website_design', label: 'Website design', description: 'New sites and redesigns', prompt: 'Share your site goals, pages and features.' },
  { id: 'music_production', label: 'Music production', description: 'Composition, recording and mixing', prompt: 'Share the genre, production needs and any references.' },
  { id: 'music_video', label: 'Music video', description: 'Creative concepts and filming', prompt: 'Describe the song, visual concept and filming plans.' },
];

export interface Project {
  id: string;
  name: string;
  service: Service;
  status: Status;
  statusChangedAt?: string | null;
  target: string;
  milestone: string;
  price?: { amount: string; currency: string } | null;
  booking?: { date: string; time: string; timeZone: string } | null;
  updates: { title: string; detail: string; date: string }[];
}
export interface PortalFile {
  id: string;
  projectId: string;
  name: string;
  size: string;
  status: FileStatus;
  description: string;
}
export interface Message {
  id: string;
  projectId: string;
  author: 'Webshoot Inc.' | 'You';
  text: string;
  time: string;
  hasImage?: boolean;
    pinned?: boolean;
    editedAt?: string | null;
}

// Illustrative data for the first front-end release. No account data is included.
export const initialProjects: Project[] = [
  {
    id: 'website', name: 'Website redesign', service: 'website_design', status: 'In progress',
    target: '2027-02-20', milestone: 'Homepage direction review',
    updates: [
      { title: 'Homepage direction shared', detail: 'The first visual direction is ready for your review.', date: 'Dec 18, 2026' },
      { title: 'Discovery completed', detail: 'The page structure and goals have been agreed.', date: 'Dec 12, 2026' },
    ],
  },
  {
    id: 'photoshoot', name: 'Brand photoshoot', service: 'photography', status: 'Awaiting feedback',
    target: '2027-02-28', milestone: 'Select final image direction',
    updates: [
      { title: 'References added', detail: 'The reference collection is ready for feedback.', date: 'Dec 17, 2026' },
      { title: 'Creative brief received', detail: 'The team has reviewed the brief.', date: 'Dec 10, 2026' },
    ],
  },
  {
    id: 'music', name: 'Music video', service: 'music_video', status: 'Planning',
    target: '2027-03-15', milestone: 'Concept and location planning',
    updates: [
      { title: 'Brief received', detail: 'The production team is preparing the concept discussion.', date: 'Dec 16, 2026' },
    ],
  },
];
export const initialFiles: PortalFile[] = [
  { id: 'direction', projectId: 'website', name: 'Website direction.pdf', size: '4.2 MB', status: 'In review', description: 'Homepage direction and visual references.' },
  { id: 'references', projectId: 'photoshoot', name: 'Brand references.zip', size: '12 files', status: 'Ready', description: 'Reference collection for the brand photoshoot.' },
  { id: 'brief', projectId: 'music', name: 'Music video brief.pdf', size: '2.1 MB', status: 'Ready', description: 'Creative brief and production notes.' },
  { id: 'selects', projectId: 'photoshoot', name: 'Campaign selects.jpg', size: '18 MB', status: 'Processing', description: 'Image selection is being prepared.' },
];
export const initialMessages: Message[] = [
  { id: 'm1', projectId: 'website', author: 'Webshoot Inc.', text: 'The first direction is ready for your review. Please share your feedback when you can.', time: 'Dec 18 · 10:42 AM' },
  { id: 'm2', projectId: 'photoshoot', author: 'Webshoot Inc.', text: 'We have added the brand references to your files.', time: 'Dec 17 · 4:18 PM' },
  { id: 'm3', projectId: 'music', author: 'Webshoot Inc.', text: 'We received the creative brief and will follow up with the next steps.', time: 'Dec 16 · 9:05 AM' },
];
export const statuses: Status[] = ['In progress', 'Awaiting feedback', 'Planning', 'Completed', 'Confirmed', 'Cancelled'];
export function serviceLabel(id: Service) { return services.find(service => service.id === id)?.label ?? id; }
export function formatDate(date: string) {
  return new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(new Date(date + 'T12:00:00Z'));
}

export function parseTimestamp(timestamp?: string | null) {
  if (!timestamp) return null;
  // SQLite may return UTC timestamps without an offset.
  const normalized = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(timestamp) ? timestamp + 'Z' : timestamp;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatTimestamp(timestamp?: string | null) {
  const date = parseTimestamp(timestamp);
  if (!date) return 'Date not recorded';
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
  }).format(date);
}
