import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Button, FileButton, Group, Paper, Stack, Text, Title } from '@mantine/core';
import { IconArrowLeft, IconCamera } from '@tabler/icons-react';
import { staffSend, trapName, useLive } from './lib.js';

// The egg counter works on a stick 400 pixels wide, so ask for a sharp picture. The phone gives the
// closest size it has.
const WISH = { video: { facingMode: 'environment', width: { ideal: 3840 }, height: { ideal: 2160 } }, audio: false };
// Scanning compares small grey copies of the picture, so the phone only sends a photo worth counting.
// These numbers are our choice, tried on moving, shaking and still test pictures. moved: average
// change, out of 255. A picture that is still for 1 second is sent. A hand always shakes a little, so
// after 3 seconds a calm moment is good enough.
const SCAN = { width: 64, height: 48, everyMs: 250, moved: 5, stillChecks: 4, shakyChecks: 12 };
const canGoLive = () => window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;

/** Live picture from the back camera. It starts again when the phone comes back to this page. */
function useCamera(video) {
  const [live, setLive] = useState(false);
  const [problem, setProblem] = useState(null);
  useEffect(() => {
    if (!canGoLive()) return undefined;
    let stream = null, lock = null, closed = false, starting = false;
    const stop = () => { stream?.getTracks().forEach((track) => track.stop()); stream = null; setLive(false); };
    const start = async () => {
      if (document.hidden || starting || stream?.active) return;
      starting = true;
      try {
        const opened = await navigator.mediaDevices.getUserMedia(WISH);
        if (closed) { opened.getTracks().forEach((track) => track.stop()); return; }
        stream = opened;
        video.current.srcObject = stream;
        await video.current.play();
        setLive(true);
        setProblem(null);
        // Keep the screen on, because a sleeping phone cannot take photos. Older phones cannot do this.
        lock = await navigator.wakeLock?.request('screen').catch(() => null);
      } catch (e) {
        if (!closed) setProblem(e.name === 'NotAllowedError' ? 'The browser may not use the camera. Allow it in the browser settings, then reload this page.' : 'The camera did not start.');
      } finally { starting = false; }
    };
    const shown = () => { if (document.hidden) stop(); else start(); };
    start();
    document.addEventListener('visibilitychange', shown);
    return () => { closed = true; stop(); lock?.release(); document.removeEventListener('visibilitychange', shown); };
  }, [video]);
  return { live, problem };
}

const snapshot = (video) => new Promise((done) => {
  const canvas = document.createElement('canvas');
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext('2d').drawImage(video, 0, 0);
  canvas.toBlob(done, 'image/jpeg', 0.92);
});

/** While on: calls onReady when the picture is still, or calm enough. Not again until it has moved. */
function useCalmPicture(video, on, onReady) {
  const newest = useRef(onReady); // so a refresh of the page does not start the scan again
  useEffect(() => { newest.current = onReady; });
  useEffect(() => {
    if (!on) return undefined;
    const canvas = document.createElement('canvas');
    canvas.width = SCAN.width;
    canvas.height = SCAN.height;
    const brush = canvas.getContext('2d', { willReadFrequently: true });
    let before = null, changes = []; // changes since the last photo
    let sent = false;
    const timer = setInterval(() => {
      brush.drawImage(video.current, 0, 0, SCAN.width, SCAN.height);
      const { data } = brush.getImageData(0, 0, SCAN.width, SCAN.height);
      const grey = Float32Array.from({ length: data.length / 4 }, (_, i) => (data[4 * i] + data[4 * i + 1] + data[4 * i + 2]) / 3);
      if (before) {
        const change = grey.reduce((sum, value, i) => sum + Math.abs(value - before[i]), 0) / grey.length;
        changes.push(change);
        const last = changes.slice(-SCAN.shakyChecks);
        const still = changes.length >= SCAN.stillChecks && changes.slice(-SCAN.stillChecks).every((c) => c < SCAN.moved);
        const calm = last.length === SCAN.shakyChecks && last.filter((c) => c < change).length < SCAN.shakyChecks / 4;
        const moved = !sent || last.some((c) => c >= SCAN.moved);
        if ((still || calm) && moved && newest.current()) { sent = true; changes = []; }
      }
      before = grey;
    }, SCAN.everyMs);
    return () => clearInterval(timer);
  }, [video, on]);
}

/** For the phone: photographs the stick by itself, when the dashboard asks, or with the button. */
export default function CameraPage({ trap, staff, askStaff }) {
  const video = useRef(null);
  const { live, problem } = useCamera(video);
  const { data: state, load } = useLive(`/api/v1/state?device_id=${encodeURIComponent(trap.device_id)}`);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null); // { error }, { looking: true } or { sent: true }
  const [again, setAgain] = useState(true); // opening this page starts a scan, also if the stick already has a photo
  const answered = useRef(null); // each request gets one photo, even if that photo is refused
  const request = state?.our_trap?.photo_request;
  const photo = state?.our_trap?.photo;
  // Like a QR scanner: it stops after one count, so moving the phone away cannot replace a good photo.
  const inUse = ['IDLE', 'ALERTED'].includes(state?.our_trap?.phase) && !state.saved;
  const wanted = inUse && (again || !photo) && !result?.error;
  const scanning = Boolean(wanted && live && staff);

  const send = useCallback(async (image, scanned = false) => {
    if (!image) return;
    if (!staff) { askStaff(); return; }
    setBusy(true);
    const body = new FormData();
    body.append('image', image, 'stick.jpg');
    body.append('device_id', trap.device_id);
    body.append('scanned', scanned);
    const error = await staffSend(staff, '/api/v1/photos', body);
    await load();
    if (!error) setAgain(false);
    // A scan goes on until a stick is counted. Only a refusal, like a wrong password, stops it.
    const goOn = scanned && /^(No stick found|Could not send)/.test(error ?? '');
    setResult(!error ? { sent: true } : goOn ? { looking: true } : { error });
    setBusy(false);
  }, [staff, askStaff, load, trap.device_id]);
  const take = useCallback(async () => {
    if (!staff) { askStaff(); return; }
    send(await snapshot(video.current));
  }, [staff, askStaff, send]);

  useCalmPicture(video, scanning, () => {
    if (busy || request) return false;
    snapshot(video.current).then((image) => send(image, true));
    return true;
  });

  useEffect(() => {
    if (!request || request === answered.current || !live || !staff || busy) return;
    answered.current = request;
    take();
  }, [request, live, staff, busy, take]);

  useEffect(() => { setResult(null); }, [staff]); // a new password may solve the problem

  const waiting = request && request !== answered.current;
  const eggs = photo && `${photo.aedes_count} ${photo.aedes_count === 1 ? 'egg' : 'eggs'} counted`;
  const message = !staff ? 'Enter the staff password first'
    : busy ? 'Counting…'
      : result?.error ? 'Photo not counted. See below'
        : result?.sent && photo ? `${eggs}. Check it below`
          : scanning ? (result?.looking ? 'No stick found yet. Show both sides of the stick, on a plain background' : 'Point at the stick. It does not have to be straight')
            : state && !inUse ? 'The scan starts when the trap has water and a clean stick' : null;
  return (
    <Stack gap="sm" maw={560} mx="auto">
      <Group gap="sm">
        <Button variant="default" leftSection={<IconArrowLeft size={16} />} component="a" href={`#/trap/${trap.number}`}>{trapName(trap)}</Button>
        <Title order={1} fz={24}>Camera</Title>
      </Group>
      {!staff && <Alert color="yellow">
        <Group justify="space-between"><Text size="sm">{waiting ? 'A photo was asked for. ' : ''}Photos need the staff password.</Text><Button size="xs" onClick={askStaff}>Enter it</Button></Group>
      </Alert>}
      {canGoLive() ? <>
        {problem && <Alert color="red">{problem}</Alert>}
        <div className="camera" hidden={!live}><video ref={video} playsInline muted /><div className="scan-corners" />
          {message && <div className={`camera-message ${result?.sent && !busy ? 'done' : ''}`} role="status">{message}</div>}</div>
        <Button size="lg" leftSection={<IconCamera size={20} />} disabled={!live} loading={busy} onClick={take}>Take photo</Button>
      </> : <>
        {waiting && <Alert color="yellow">The dashboard asked for a photo.</Alert>}
        <Text size="sm">The live camera needs an https address. This button opens the phone's own camera instead. Show both sides of the stick, on a plain background.</Text>
        {staff
          ? <FileButton accept="image/jpeg,image/png" capture="environment" onChange={send}>{(props) => <Button size="lg" leftSection={<IconCamera size={20} />} loading={busy} {...props}>Take photo</Button>}</FileButton>
          : <Button size="lg" leftSection={<IconCamera size={20} />} onClick={askStaff}>Take photo</Button>}
      </>}
      {result?.error && <Alert color="red" title="Photo not counted">{result.error}</Alert>}
      {result?.sent && photo && (
        <Paper withBorder p="sm">
          <Text fw={700}>{eggs}</Text>
          <Text size="xs" c="dimmed" mb="xs">It can be wrong, so check the marks on the picture.</Text>
          <img className="counted" src={photo.steps.checked_on_photo} alt="Counted eggs marked on the stick" />
        </Paper>)}
    </Stack>);
}
