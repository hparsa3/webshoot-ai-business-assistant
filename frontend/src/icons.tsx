import type { CSSProperties } from 'react';

const paths: Record<string, string> = {
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  folder: 'M3 7V5h7l2 3h9v11H3z',
  file: 'M6 3h8l5 5v13H6z M14 3v6h5 M9 13h7 M9 17h7',
  message: 'M4 4h16v12H9l-5 4z',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21a8 8 0 0 1 16 0',
  bell: 'M18 9a6 6 0 0 0-12 0c0 7-2 7-3 9h18c-1-2-3-2-3-9 M10 21h4',
  plus: 'M12 5v14 M5 12h14',
  menu: 'M3 6h18 M3 12h18 M3 18h18',
  close: 'M5 5l14 14 M19 5L5 19',
  arrow: 'M4 12h16 M14 6l6 6-6 6',
  back: 'M20 12H4 M10 6l-6 6 6 6',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 7v5l4 2',
  check: 'M4 12l5 5L20 6',
  download: 'M12 3v12 M7 10l5 5 5-5 M4 17v4h16v-4',
  camera: 'M3 7h5l2-3h4l2 3h5v13H3z M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  video: 'M3 6h13v12H3z M16 10l5-3v10l-5-3',
  web: 'M3 4h18v16H3z M3 9h18 M6 6.5h1 M9 6.5h1',
  music: 'M9 18V6l11-3v12 M9 18a3 3 0 1 1-3-3c2 0 3 1 3 3z M20 15a3 3 0 1 1-3-3c2 0 3 1 3 3z',
  search: 'M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M15 15l6 6',
};
export function Icon({ name, size = 20, style }: { name: string; size?: number; style?: CSSProperties }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={style}><path d={paths[name] ?? paths.file} /></svg>;
}
