import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Button, FileButton, Group, Paper, Stack, Text, Title } from '@mantine/core';
import { IconArrowLeft, IconCamera } from '@tabler/icons-react';
import { staffSend, trapName, useLive } from './lib.js';

// The egg counter works on a stick 400 pixels wide, so ask for a sharp picture. The phone gives the
// closest size it has.
const WISH = { video: { facingMode: 'environment', width: { ideal: 3840 }, height: { ideal: 2160 } }, audio: false };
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

/** For the phone: photographs the stick when the dashboard asks, or with the button. */
export default function CameraPage({ trap, staff, askStaff }) {
  const video = useRef(null);
  const { live, problem } = useCamera(video);
  const { data: state, load } = useLive(`/api/v1/state?device_id=${encodeURIComponent(trap.device_id)}`);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null); // { error } or { sent: true }
  const answered = useRef(null); // each request gets one photo, even if that photo is refused
  const request = state?.our_trap?.photo_request;
  const photo = state?.our_trap?.photo;

  const send = useCallback(async (image) => {
    if (!image) return;
    if (!staff) { askStaff(); return; }
    setBusy(true);
    const body = new FormData();
    body.append('image', image, 'stick.jpg');
    body.append('device_id', trap.device_id);
    const error = await staffSend(staff, '/api/v1/photos', body);
    await load();
    setResult(error ? { error } : { sent: true });
    setBusy(false);
  }, [staff, askStaff, load, trap.device_id]);
  const take = useCallback(async () => {
    if (!staff) { askStaff(); return; }
    send(await snapshot(video.current));
  }, [staff, askStaff, send]);

  useEffect(() => {
    if (!request || request === answered.current || !live || !staff || busy) return;
    answered.current = request;
    take();
  }, [request, live, staff, busy, take]);

  const waiting = request && request !== answered.current;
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
        <div className="camera" hidden={!live}><video ref={video} playsInline muted /><div className="stick-guide" /></div>
        {live && <Text size="sm">Keep the stick upright inside the line, with plain background on both sides.</Text>}
        <Button size="lg" leftSection={<IconCamera size={20} />} disabled={!live} loading={busy} onClick={take}>Take photo</Button>
        {live && staff && <Text size="xs" c="dimmed">Leave this page open. It also takes a photo when the dashboard asks.</Text>}
      </> : <>
        {waiting && <Alert color="yellow">The dashboard asked for a photo.</Alert>}
        <Text size="sm">The live camera needs an https address. This button opens the phone's own camera instead. Keep the stick upright, with plain background on both sides.</Text>
        {staff
          ? <FileButton accept="image/jpeg,image/png" capture="environment" onChange={send}>{(props) => <Button size="lg" leftSection={<IconCamera size={20} />} loading={busy} {...props}>Take photo</Button>}</FileButton>
          : <Button size="lg" leftSection={<IconCamera size={20} />} onClick={askStaff}>Take photo</Button>}
      </>}
      {result?.error && <Alert color="red" title="Photo not counted">{result.error}</Alert>}
      {result?.sent && photo && (
        <Paper withBorder p="sm" role="status">
          <Text fw={700}>{photo.aedes_count} eggs counted</Text>
          <Text size="xs" c="dimmed" mb="xs">It can be wrong, so check the marks on the picture.</Text>
          <img className="counted" src={photo.steps.checked_on_photo} alt="Counted eggs marked on the stick" />
        </Paper>)}
    </Stack>);
}
