import { useEffect, useState } from 'react';

export function useBookingZone() {
  const [zone, setZone] = useState('');
  useEffect(() => {
    let active = true;
    fetch('/booking-config').then(r => r.ok ? r.json() : null)
      .then(data => { if (active && typeof data?.timeZone === 'string') setZone(data.timeZone); })
      .catch(() => {});
    return () => { active = false; };
  }, []);
  return zone;
}
