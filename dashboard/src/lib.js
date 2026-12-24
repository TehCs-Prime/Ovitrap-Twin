import { useCallback, useEffect, useState } from 'react';

// While a trap drains it sends every 5 seconds. Asking more often would show nothing new.
const REFRESH_MS = 5000;
const ZONE = 'Asia/Kuala_Lumpur';

// Same meaning as the LED on the trap. Offline is grey, because the LED cannot be known.
export const STATUS = {
  attention: { label: 'Needs attention', color: '#d6293a', rank: 0 },
  offline: { label: 'Offline', color: '#6c757d', rank: 1 },
  draining: { label: 'Draining', color: '#1c6fd1', rank: 2 },
  fine: { label: 'Fine', color: '#2b8a3e', rank: 3 },
  no_data: { label: 'No data yet', color: '#adb5bd', rank: 4 },
};
const ALERTS = { near_hatching: 'Near hatching', hatched: 'May have hatched', empty: 'Change the stick' };

/** A more exact word than "Needs attention", when we know it. */
export function statusLabel(t) {
  if (t.status !== 'attention') return STATUS[t.status].label;
  return ALERTS[t.alert?.kind] ?? t.attention[0] ?? 'Waiting for water';
}
export const trapName = (t) => `Trap ${t.number}`;
export const signed = (n) => {
  const size = Math.abs(n).toFixed(1);
  return `${size === '0.0' ? '' : n > 0 ? '+' : '\u2212'}${size}%`;
};
export const clock = (iso) => new Date(iso).toLocaleString('en-GB', { timeZone: ZONE, day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
/** Calendar day in Malaysia, some days back: 2026-12-24 */
export const dayKey = (back) => new Date(Date.now() - back * 864e5).toLocaleDateString('en-CA', { timeZone: ZONE });
export const dayLabel = (back) => (back === 0 ? 'Today' : new Date(Date.now() - back * 864e5).toLocaleDateString('en-GB', { timeZone: ZONE, day: '2-digit', month: 'short' }));

/** Loads a server address again and again. It rests while the browser tab is hidden. */
export function useLive(path) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    try {
      const reply = await fetch(path);
      if (!reply.ok) throw new Error(`The server answered ${reply.status}`);
      setData(await reply.json());
      setError(null);
    } catch (e) { setError(e.message); }
  }, [path]);
  useEffect(() => {
    load();
    const timer = setInterval(() => { if (!document.hidden) load(); }, REFRESH_MS);
    const shown = () => { if (!document.hidden) load(); };
    document.addEventListener('visibilitychange', shown);
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', shown); };
  }, [load]);
  return { data, error, load };
}

/** Sends something that needs the staff password. Returns an error text, or null. */
export async function staffSend(staff, path, body) {
  try {
    const reply = await fetch(path, { method: 'POST', body,
      headers: { 'X-Staff-Password': staff.password, 'X-Staff-Name': staff.name || 'staff' } });
    if (reply.ok) return null;
    const { detail } = await reply.json();
    return typeof detail === 'string' ? detail : 'The server refused the request';
  } catch { return 'Could not send. Check the server, and use plain letters in the name and password.'; }
}
