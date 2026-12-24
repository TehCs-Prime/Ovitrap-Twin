import { useEffect, useState, useRef } from 'react';
import { ActionIcon, Anchor, Alert, Badge, Button, Center, FileInput, Grid, Group, Loader, Paper, Progress, SegmentedControl, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core';
import { IconArrowDown, IconArrowLeft, IconArrowUp, IconBell, IconClock, IconDeviceMobile, IconFile, IconListNumbers, IconPhoto, IconPlayerTrackNextFilled } from '@tabler/icons-react';
import { CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import ZoomPhoto from './ZoomPhoto.jsx';
import { STATUS, clock, signed, staffSend, statusLabel, trapName, useLive } from './lib.js';

export const NONE = '\u2013';
const HEADLINE = { NO_WATER: 'Waiting for water. The egg clock starts when water is added.', IDLE: 'The trap is fine. Nothing to do.', ALERTED: 'Eggs need draining.',
  ALLOWED: 'Drain command sent.', DRAINING: 'The trap is draining now.', EMPTY: 'The trap is empty. Change the stick.', FAILED: 'The drain failed. Empty the trap by hand.' };

export const Card = ({ title, sub, right, className, children }) => (
  <Paper withBorder p="md" h="100%" className={className}>
    <Group justify="space-between" mb="xs"><div><Title order={2} fz="md">{title}</Title>{sub && <Text size="xs" c="dimmed">{sub}</Text>}</div>{right}</Group>
    {children}
  </Paper>);
const Big = ({ label, value, sub, color }) => (
  <Paper withBorder p="sm"><Text size="sm" c="dimmed" fw={600}>{label}</Text><Text fz={26} fw={700} lh={1.25} c={color}>{value}</Text><Text size="xs" c="dimmed">{sub}</Text></Paper>);
export const Facts = ({ rows }) => (
  <Table fz="sm"><Table.Tbody>{rows.map(([name, value, note]) => (
    <Table.Tr key={name}><Table.Td c="dimmed">{name}</Table.Td><Table.Td ta="right" fw={600}>{value}{note && <Text size="xs" c="dimmed">{note}</Text>}</Table.Td></Table.Tr>))}
  </Table.Tbody></Table>);

function Decision({ trap, state, staff, askStaff, onSent }) {
  const [problem, setProblem] = useState(null);
  const [busy, setBusy] = useState(false);
  const ours = state.our_trap;
  const alert = ours?.alert;
  const press = async (choice) => {
    if (!staff) { askStaff(); return; }
    setBusy(true);
    setProblem(await staffSend(staff, `/api/v1/alerts/${alert.id}/${choice}`));
    await onSent();
    setBusy(false);
  };
  const offline = trap.status === 'offline';
  const problems = [...(offline ? ['The trap is offline. The readings below are old.'] : []), ...(ours?.attention ?? [])];
  const words = alert ? alert.text : !ours ? 'This trap has not reported yet.' : problems.length ? problems[0] : HEADLINE[ours.phase];
  // Do not say the same thing twice, for example "The trap is dry".
  const label = statusLabel(trap) === words ? STATUS[trap.status].label : statusLabel(trap);
  return (
    <Paper withBorder p="md" style={alert ? { background: '#fff5f5', borderColor: STATUS.attention.color } : undefined}>
      <Group justify="space-between">
        <div className="headline"><Badge size="lg" color="dark" style={{ background: STATUS[trap.status].color, flex: 'none' }}>{label}</Badge><div>
          <Text fz="lg" fw={600} lh={1.35}>{words}</Text>
          {(alert ? problems : problems.slice(1)).map((p) => <Text key={p} size="sm">{p}</Text>)}
          {alert?.decision === 'wait' && <Text size="sm">Staff chose Wait. The safety limit still applies.</Text>}
          {problem && <Text size="sm" c="red.8" role="alert">{problem}</Text>}
        </div></div>
        {alert && trap.saved && <Text size="sm" c="dimmed">Saved example data. Try the buttons on trap 1.</Text>}
        {alert && !trap.saved && (
          <Group gap="xs">
            <Button loading={busy} onClick={() => press('allow')}>Allow</Button>
            {alert.kind !== 'empty' && alert.decision !== 'wait' && <Button variant="default" disabled={busy} onClick={() => press('wait')}>Wait</Button>}
          </Group>
        )}
      </Group>
    </Paper>
  );
}

const STAGES = ['egg', 'larva', 'pupa', 'adult'];
// Not red or green: those mean up and down on this card.
export const STAGE_COLOR = { egg: '#f08c00', larva: '#0c8599', pupa: '#ae3ec9', adult: '#3b5bdb' };
const StageName = ({ stage }) => <Group gap={6} wrap="nowrap"><span style={{ width: 12, height: stage === 'adult' ? 4 : 2, background: STAGE_COLOR[stage] }} />{capital(stage)}</Group>;
const capital = (word) => word[0].toUpperCase() + word.slice(1);
/** Red: more mosquitoes than 7 days ago. Green: fewer. No colour: the same. */
const Change = ({ value }) => {
  const text = signed(value);
  return <Text span inherit fw={600} c={text === '0.0%' ? undefined : value > 0 ? 'red.8' : 'green.9'}>{text}</Text>;
};
/** The same, with an arrow for the direction. */
const Trend = ({ value }) => {
  const same = signed(value) === '0.0%';
  const Arrow = value > 0 ? IconArrowUp : IconArrowDown;
  return <Text span inherit c={same ? undefined : value > 0 ? 'red.8' : 'green.9'} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
    {!same && <Arrow size={26} stroke={2.5} aria-label={value > 0 ? 'Going up' : 'Going down'} />}{signed(value)}</Text>;
};
const StageTip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <Paper withBorder shadow="sm" p="xs" miw={150}>
      <Text size="xs" c="dimmed" mb={4}>{row.day ? `${(-row.day).toFixed(1)} days ago` : 'Now'}</Text>
      {STAGES.map((s) => <Group key={s} justify="space-between" gap="lg"><Text size="sm" component="div"><StageName stage={s} /></Text><Text size="sm" component="div"><Change value={row[s]} /></Text></Group>)}
    </Paper>);
};

function Population({ state }) {
  const p = state.population;
  if (!p) return <Card title="Estimated Population (%)"><Text>Past weather is not loaded. Run load_past_weather.py.</Text></Card>;
  const rows = p.history_pct.adult.map((_, i, all) => ({ day: (i - all.length + 1) / 24, ...Object.fromEntries(STAGES.map((s) => [s, p.history_pct[s][i]])) }));
  const band = p.normal_change_pct;
  return (
    <Card className="stretch" title="Estimated Population (%)">
      <div className="stretch-chart"><ResponsiveContainer>
        <ComposedChart data={rows} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="#e9ecef" vertical={false} />
          <ReferenceArea y1={-band} y2={band} ifOverflow="extendDomain" fill="#868e96" fillOpacity={0.15} label={{ value: `Grey: normal weekly change of adults (\u00b1${band}%)`, fontSize: 11, position: 'insideTopRight', fill: '#495057' }} />
          <ReferenceLine y={0} stroke="#868e96" />
          <XAxis dataKey="day" type="number" domain={[-7, 0]} ticks={[-7, -5, -3, -1, 0]} tickFormatter={(v) => (v ? `${-v} d ago` : 'now')} fontSize={12} />
          <YAxis unit="%" fontSize={12} width={48} />
          <Tooltip content={<StageTip />} />
          {STAGES.map((s) => <Line key={s} dataKey={s} stroke={STAGE_COLOR[s]} strokeWidth={s === 'adult' ? 3 : 1.5} dot={false} isAnimationActive={false} />)}
        </ComposedChart></ResponsiveContainer></div>
      <Table fz="sm" mt="xs">
        <Table.Thead><Table.Tr><Table.Th>Stage</Table.Th><Table.Th>Portion</Table.Th><Table.Th w="45%" /><Table.Th ta="right">Changes</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>{STAGES.map((s) => (
          <Table.Tr key={s}>
            <Table.Td><StageName stage={s} /></Table.Td><Table.Td>{p.stages[s].share_pct.toFixed(1)}%</Table.Td>
            <Table.Td><Progress value={p.stages[s].share_pct} aria-label={`${s} share`} /></Table.Td><Table.Td ta="right"><Change value={p.stages[s].change_pct} /></Table.Td>
          </Table.Tr>))}</Table.Tbody>
      </Table>
    </Card>
  );
}

const ALERT_WORDS = { near_hatching: 'eggs near hatching', hatched: 'eggs may have hatched', empty: 'clean stick is in' };
const LOG_LINES = 50; // more than anyone scrolls through on this page
const withSeconds = (iso) => `${clock(iso)}:${iso.slice(17, 19)}`;

/** The newest reading on the left, and a log of the staff decisions on the right. */
function Details({ state }) {
  const { trap, our_trap: ours } = state;
  const box = (name, key, unit, digits) => {
    const s = trap.sensors[key];
    const bad = s.status !== 'ok';
    return { name, value: s.value == null ? NONE : `${s.value.toFixed(digits)}${unit}`, problem: bad && s.status, bad };
  };
  const boxes = trap && [box('Water temperature', 'water_temp_c', ' \u00b0C', 1), box('Air temperature', 'air_temp_c', ' \u00b0C', 1), box('Humidity', 'humidity_pct', '%', 0),
    { name: 'Water level', value: capital(trap.level_state), bad: trap.level_state !== 'normal' }];
  const decisions = [...(ours?.decisions ?? [])].reverse().slice(0, LOG_LINES);
  return (
    <div className="details">
      <div>
        <Group justify="space-between" mb="xs"><Text fw={700} size="sm">Reading</Text>
          {trap && <Group gap={6} wrap="nowrap"><IconClock size={20} /><Text fz={18} fw={700} lh={1.2}>Taken {withSeconds(trap.last_seen)}{!trap.online && ' (trap offline)'}</Text></Group>}</Group>
        {boxes ? <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="xs">{boxes.map((b) => (
          <div key={b.name} className={`reading ${b.bad ? 'bad' : ''}`}><Text size="xs" c="dimmed" fw={600}>{b.name}</Text><Text fz={22} fw={700} lh={1.3}>{b.value}</Text>{b.problem && <Text size="xs" c="red.8" fw={600}>{capital(b.problem)}</Text>}</div>))}</SimpleGrid>
          : <Text size="sm" c="dimmed">No reading yet.</Text>}
        <div className="reminder"><IconBell size={18} /><div>
          <Text size="sm"><b>Advise draining:</b> 1 day before hatching</Text>
          <Text size="sm"><b>Safety limit:</b> the trap drains by itself 1 day before the first pupa</Text></div></div>
      </div>
      <div>
        <Text fw={700} size="sm" mb="xs">Decisions</Text>
        <div className="log" role="log" aria-label="Staff decisions, newest first" tabIndex={0}>
          {decisions.length ? decisions.map((d, i) => (
            <div key={`${d.time}-${i}`}><time>{withSeconds(d.time)}</time> <b className={d.decision}>{d.decision.toUpperCase()}</b> {d.who} <span>({ALERT_WORDS[d.alert] ?? d.alert})</span></div>))
            : <span>No decisions yet.</span>}
        </div>
      </div>
    </div>
  );
}

function Climate({ state }) {
  const [hours, setHours] = useState('24');
  const n = Number(hours);
  const p = state.population;
  if (!p?.climate.length) return <Card title="Climate Measured" sub="Past weather is not loaded."><Details state={state} /></Card>;
  const rows = p.climate.slice(-n).map(([Water, Air, Humidity], i, all) => ({ hour: i - all.length + 1, Water, Air, Humidity }));
  // Hours before this trap started come from the weather service, so mark where its own readings begin.
  const first = p.trap_hours < rows.length ? rows[rows.length - p.trap_hours - 1].hour : null;
  return (
    <Card title="Climate Measured"
      right={<SegmentedControl size="xs" value={hours} onChange={setHours} data={[{ label: '24 hours', value: '24' }, { label: '7 days', value: '168' }]} />}>
      <div style={{ height: 240 }}><ResponsiveContainer>
        <ComposedChart data={rows} margin={{ top: 6, right: 0, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="#e9ecef" vertical={false} />
          <XAxis dataKey="hour" tickFormatter={(h) => (h === 0 ? 'now' : n === 24 ? `${-h} h ago` : `${(-h / 24).toFixed(1)} d ago`)} minTickGap={50} fontSize={12} />
          <YAxis yAxisId="c" domain={['auto', 'auto']} unit="°" fontSize={12} width={44} /><YAxis yAxisId="h" orientation="right" domain={[0, 100]} unit="%" fontSize={12} width={48} />
          <Tooltip labelFormatter={(h) => `${-h} twin hours ago`} formatter={(v, name) => [name === 'Humidity' ? `${v}%` : `${v} \u00b0C`, name]} /><Legend wrapperStyle={{ fontSize: 12 }} />
          {first != null && <ReferenceLine yAxisId="c" x={first} stroke="#495057" strokeDasharray="3 3" label={{ fontSize: 11, fill: '#495057', ...(p.trap_hours < n / 2 ? { value: '\u2190 weather data', position: 'insideBottomRight' } : { value: 'trap readings \u2192', position: 'insideBottomLeft' }) }} />}
          <Line yAxisId="c" dataKey="Air" stroke="#d9480f" dot={false} strokeWidth={2} isAnimationActive={false} />
          <Line yAxisId="c" dataKey="Water" stroke="#1971c2" strokeDasharray="6 4" dot={false} strokeWidth={2} isAnimationActive={false} />
          <Line yAxisId="h" dataKey="Humidity" stroke="#868e96" dot={false} strokeWidth={1.4} isAnimationActive={false} />
        </ComposedChart></ResponsiveContainer></div>
      <Details state={state} />
    </Card>
  );
}

export const EggCount = ({ count }) => <div className={`egg-count ${count ? 'some' : ''}`} role="status"><b>{count}</b> {count === 1 ? 'egg' : 'eggs'} counted</div>;

/** Demo only: jumps to the alert, and after that to the trap draining by itself. */
function Skip({ state, staff, askStaff, onSent }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(null);
  const next = state.our_trap?.alert ? 'the trap draining by itself' : 'the egg alert';
  const press = async () => {
    if (!staff) { askStaff(); return; }
    const body = new FormData();
    body.append('device_id', state.device_id);
    setBusy(true);
    setProblem(await staffSend(staff, '/api/v1/skip', body));
    await onSent();
    setBusy(false);
  };
  return <>
    {problem && <Text size="sm" c="red.8" role="alert">{problem}</Text>}
    <Button variant="default" leftSection={<IconPlayerTrackNextFilled size={16} />} loading={busy} onClick={press} title={`Skip time to ${next}`}>Skip</Button>
  </>;
}

function EggPhoto({ trap, state, staff, askStaff, onSent }) {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(null);
  const photo = state.our_trap?.photo;
  const request = state.our_trap?.photo_request;
  // The big box shows the chosen file first, then the latest photo.
  const [preview, setPreview] = useState(null);
  useEffect(() => {
    if (!file) { setPreview(null); return undefined; }
    const link = URL.createObjectURL(file);
    setPreview(link);
    return () => URL.revokeObjectURL(link);
  }, [file]);
  const shown = preview ?? photo?.steps.checked_on_photo;
  // Remember which photo was there when we asked, to know whether a new one came.
  const before = useRef(undefined);
  useEffect(() => {
    if (before.current === undefined || request) return;
    if ((photo?.id ?? null) === before.current) setProblem('No new photo came. Check that the camera page is open on the phone and shows no message.');
    before.current = undefined;
  }, [request, photo?.id]);
  const ask = async () => {
    if (!staff) { askStaff(); return; }
    const body = new FormData();
    body.append('device_id', state.device_id);
    setBusy(true);
    const error = await staffSend(staff, '/api/v1/capture', body);
    setProblem(error);
    await onSent();
    if (!error) before.current = photo?.id ?? null;
    setBusy(false);
  };
  const send = async (event) => {
    event.preventDefault();
    if (!staff) { askStaff(); return; }
    const body = new FormData();
    body.append('image', file);
    body.append('device_id', state.device_id);
    setBusy(true);
    const error = await staffSend(staff, '/api/v1/photos', body);
    setProblem(error);
    if (!error) setFile(null);
    await onSent();
    setBusy(false);
  };
  return (
    <Card title="Egg photo" right={photo && <EggCount count={photo.aedes_count} />}>
      <figure className="photo-box">
        {shown ? <ZoomPhoto src={shown} alt={preview ? 'The photo you chose' : 'Latest photo with the counted eggs marked'} />
          : <div className="photo-empty"><IconPhoto size={48} stroke={1.2} /><Text size="sm">No photo yet</Text></div>}
        {shown && <figcaption>{preview ? 'Chosen photo, not processed yet' : 'Marked'}</figcaption>}
      </figure>
      {!trap.saved && <form onSubmit={send}><Group gap="xs" justify="center" my="sm">
        <ActionIcon size={30} variant="default" aria-label="Take a photo with the phone" title="Take a photo with the phone" loading={busy || !!request} onClick={ask}><IconDeviceMobile size={18} /></ActionIcon>
        <FileInput aria-label="Photo of the stick" placeholder="Choose a photo" accept="image/jpeg,image/png" value={file} onChange={setFile} w={150} size="xs"
          clearable rightSection={file ? undefined : <IconFile size={16} />} rightSectionPointerEvents={file ? 'all' : 'none'} />
        <Button type="submit" size="xs" loading={busy} disabled={!file}>Process</Button></Group></form>}
      {request && <Text size="sm" mb="xs">Asked the phone for a photo. Waiting for it.</Text>}
      {problem && <Text size="sm" c="red.8" role="alert" mb="xs">{problem}</Text>}
      {photo && <Text size="xs" c="dimmed" ta="center">The count can be wrong, so check the marks on the picture.</Text>}
      {!trap.saved && <Text size="sm" ta="center" mt={6}>On your phone? <Anchor href={`#/trap/${trap.number}/camera`}>Open the camera page</Anchor></Text>}
    </Card>
  );
}

const statusNote = (trap) => ({
  fine: 'nothing to do', draining: 'water is going out', no_data: 'no reading yet',
  offline: `last seen ${clock(trap.last_seen)}`, attention: statusLabel(trap),
}[trap.status]);

export default function TrapPage({ trap, staff, askStaff, onChange }) {
  const { data: state, error, load } = useLive(`/api/v1/state?device_id=${encodeURIComponent(trap.device_id)}`);
  if (!state) return error ? <Alert color="red">{error}</Alert> : <Center h={400}><Loader /></Center>;
  const onSent = () => Promise.all([load(), onChange()]);
  const { population: p, our_trap: ours } = state;
  const limit = ours?.days_to_safety_drain;
  const minutes = limit == null ? null : Math.round((limit * 24) / state.twin_hours_per_second / 60);
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Group gap="sm">
          <Button variant="default" leftSection={<IconArrowLeft size={16} />} component="a" href="#/">All traps</Button>
          <Title order={1} fz={26}>{trapName(trap)}, {trap.area}</Title>
          <Text size="sm" c="dimmed">{trap.street}</Text>
          <Badge variant="outline" color={trap.simulated ? 'gray' : 'indigo'}>{trap.saved ? 'Simulated trap, saved data' : trap.simulated ? 'Simulated trap' : 'Real trap'}</Badge>
        </Group>
        <Group gap="xs">
          {state.demo_mode && ['IDLE', 'ALERTED'].includes(ours?.phase) && <Skip state={state} staff={staff} askStaff={askStaff} onSent={onSent} />}
          <Button variant="default" leftSection={<IconListNumbers size={16} />} component="a" href={`#/trap/${trap.number}/how`}>How it works</Button>
        </Group>
      </Group>
      <Decision trap={trap} state={state} staff={staff} askStaff={askStaff} onSent={onSent} />
      <SimpleGrid cols={{ base: 2, md: 5 }}>
        <Big label="Adult mosquitoes" value={p ? <Trend value={p.adult_change_pct} /> : NONE} sub={p ? 'compared with 7 days ago' : 'past weather not loaded'} />
        <Big label="Trap status" value={STATUS[trap.status].label} color={STATUS[trap.status].color} sub={statusNote(trap)} />
        <Big label="Last service" value={ours?.days_since_service == null ? NONE : ours.days_since_service < 0.1 ? 'Just now' : `${ours.days_since_service.toFixed(1)} days ago`}
          sub={ours?.serviced_at ? `clean stick and water, ${clock(ours.serviced_at)}` : 'waiting for a clean stick and water'} />
        <Big label="Hatching" value={ours?.days_to_hatch == null ? NONE : ours.days_to_hatch > 0 ? `${ours.days_to_hatch.toFixed(1)} days` : 'Now'}
          sub={ours?.days_to_hatch == null ? (ours?.eggs && ['IDLE', 'ALERTED'].includes(ours.phase) ? 'needs a water temperature' : 'no eggs to time') : ours.days_to_hatch > 0 ? 'about, from water temperature' : 'may have happened'} />
        <Big label="Drains by itself in" value={limit == null ? NONE : `${limit.toFixed(1)} days`} sub={limit != null && state.demo_mode ? `before the first pupa, about ${minutes} min here` : 'safety limit, before the first pupa'} />
      </SimpleGrid>
      <Grid><Grid.Col span={{ base: 12, lg: 8 }}><Population state={state} /></Grid.Col><Grid.Col span={{ base: 12, lg: 4 }}><EggPhoto trap={trap} state={state} staff={staff} askStaff={askStaff} onSent={onSent} /></Grid.Col></Grid>
      <Climate state={state} />
    </Stack>
  );
}
