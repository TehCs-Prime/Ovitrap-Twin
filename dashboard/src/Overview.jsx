import { useEffect, useMemo, useState } from 'react';
import L from 'leaflet';
import { MapContainer, Marker, Popup, TileLayer } from 'react-leaflet';
import { ActionIcon, Badge, Button, Grid, Group, Paper, ScrollArea, SimpleGrid, Slider, Stack, Table, Tabs, Text, ThemeIcon, Title } from '@mantine/core';
import { IconAlertTriangle, IconBell, IconCircleCheck, IconPlayerPauseFilled, IconPlayerPlayFilled, IconPlayerSkipBack, IconPlayerSkipForward, IconTargetArrow } from '@tabler/icons-react';
import { STATUS, clock, dayKey, dayLabel, statusLabel, trapName } from './lib.js';

const DAYS = 30;
const LAST = DAYS - 1;
const ALERTS_SHOWN = 30;
const HEADLINE_TRAPS = 3; // what fits on one line; the Traps list shows them all
const EVENT_COLOR = { near_hatching: 'attention', hatched: 'attention', empty: 'attention', attention: 'attention', offline: 'offline', drain: 'draining', decision: 'fine' };
const open = (number) => { window.location.hash = `#/trap/${number}`; };

export const StatusBadge = ({ trap }) => <Badge style={{ background: STATUS[trap.status].color }} color="dark">{statusLabel(trap)}</Badge>;
const Dot = ({ status }) => <span style={{ width: 10, height: 10, borderRadius: 5, flex: 'none', background: STATUS[status].color }} />;

function Stat({ label, value, sub, hot }) {
  return (
    <Paper withBorder p="sm" style={hot ? { borderColor: STATUS.attention.color, background: '#fff5f5' } : undefined}>
      <Text size="sm" c="dimmed" fw={600}>{label}</Text>
      <Text fz={28} fw={700} lh={1.2}>{value}</Text>
      <Text size="xs" c="dimmed">{sub}</Text>
    </Paper>
  );
}

function Headline({ traps }) {
  const waiting = traps.filter((t) => t.status === 'attention' && ['near_hatching', 'hatched'].includes(t.alert?.kind) && t.alert.decision !== 'wait');
  const others = traps.filter((t) => ['attention', 'offline'].includes(t.status) && !waiting.includes(t));
  // Saved example traps cannot be answered, so a trap that reports comes first.
  const list = [...(waiting.length ? waiting : others)].sort((a, b) => Boolean(a.saved) - Boolean(b.saved));
  const first = list[0];
  const more = list.length - HEADLINE_TRAPS;
  const none = traps.every((t) => t.status === 'no_data');
  const title = waiting.length ? `${waiting.length} ${waiting.length > 1 ? 'traps need' : 'trap needs'} a drain decision`
    : others.length ? `${others.length} ${others.length > 1 ? 'traps need' : 'trap needs'} a look` : none ? 'No trap has reported yet' : 'All reporting traps are fine';
  return (
    <Paper withBorder p="md" mb="md">
      <Group justify="space-between">
        <Group wrap="nowrap" style={{ flex: '1 1 300px' }}>
          <ThemeIcon size={44} radius="xl" style={{ background: STATUS[first ? 'attention' : none ? 'no_data' : 'fine'].color }}>
            {first ? <IconAlertTriangle size={26} /> : <IconCircleCheck size={26} />}
          </ThemeIcon>
          <div>
            <Title order={1} fz="h3">{title}</Title>
            {first ? (
              <Group gap="md" mt={6}>
                {list.slice(0, HEADLINE_TRAPS).map((t) => <Group key={t.number} gap={6}><Text size="sm" fw={600}>{trapName(t)}</Text><StatusBadge trap={t} /></Group>)}
                {more > 0 && <Text size="sm" c="dimmed">and {more} more</Text>}
              </Group>
            ) : <Text c="dimmed">Nothing to do now.</Text>}
            {waiting.length > 0 && others.length > 0 && <Text size="sm" c="dimmed" mt={6}>{others.length} other {others.length > 1 ? 'traps need' : 'trap needs'} a look, see the Traps list.</Text>}
          </div>
        </Group>
        {first && <Button color="red.8" onClick={() => open(first.number)}>Open {trapName(first)}</Button>}
      </Group>
    </Paper>
  );
}

function icon(trap, status) {
  const size = trap.number === 1 ? 32 : 26;
  const pulse = status === 'attention' && ['near_hatching', 'hatched'].includes(trap.alert?.kind);
  return L.divIcon({ className: '', iconSize: [size, size], iconAnchor: [size / 2, size / 2],
    html: `<div class="trap-marker ${trap.simulated ? 'round' : 'square'} ${pulse ? 'pulse' : ''}" style="width:${size}px;height:${size}px;background:${STATUS[status].color}">${trap.number}</div>` });
}

function TrapMap({ traps, at, replayDay, children }) {
  const bounds = useMemo(() => L.latLngBounds(traps.map((t) => [t.lat, t.lon])), []);
  return (
    <Paper withBorder style={{ overflow: 'hidden' }}>
      <div className="map-box">
      <MapContainer bounds={bounds} boundsOptions={{ padding: [40, 40] }} minZoom={13} maxZoom={18} style={{ height: 560 }}>
        <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" className="basemap-muted" attribution="&copy; OpenStreetMap contributors" />
        {traps.map((t) => {
          const { status, eggs, live } = at(t);
          return (
            <Marker key={t.number} position={[t.lat, t.lon]} zIndexOffset={t.number === 1 ? 1000 : 0} icon={icon(t, status)} title={`${trapName(t)}, ${t.area}`}>
              <Popup><Stack gap={4}>
                <Text fw={700} size="sm">{trapName(t)}, {t.area}</Text>
                <div>{live ? <StatusBadge trap={t} /> : <Badge color="dark" style={{ background: STATUS[status].color }}>{STATUS[status].label}</Badge>}</div>
                <Text size="xs">{t.street}. {t.simulated ? 'Simulated trap' : 'Real trap'}</Text>
                <Text size="xs">{eggs == null ? 'No egg count' : `${eggs} eggs on the stick`}</Text>
                <Button size="compact-xs" onClick={() => open(t.number)}>Open trap</Button>
              </Stack></Popup>
            </Marker>
          );
        })}
      </MapContainer>
      <Paper shadow="sm" p="xs" style={{ position: 'absolute', bottom: 24, left: 10, zIndex: 500 }}>
        <Group gap={10}>{['fine', 'attention', 'draining', 'offline', 'no_data'].map((s) => <Group key={s} gap={4}><Dot status={s} /><Text size="xs">{STATUS[s].label}</Text></Group>)}</Group>
        <Text size="xs" c="dimmed">Square = real trap. Circle = simulated.</Text>
      </Paper>
      {replayDay && <div className="replay-sign">Replay: {replayDay}</div>}
      </div>
      {children}
    </Paper>
  );
}

const SPEEDS = { 1: 650, 2: 325, 0.5: 1300 }; // milliseconds for each day

/** Works like the bar under a video. The map above it is the screen. */
function Player({ day, setDay, counts }) {
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  useEffect(() => {
    if (!playing) return undefined;
    const timer = setTimeout(() => { if (day + 1 >= LAST) setPlaying(false); setDay(Math.min(day + 1, LAST)); }, SPEEDS[speed]);
    return () => clearTimeout(timer);
  }, [playing, day, setDay, speed]);
  const live = day === LAST;
  const go = (to) => { setPlaying(false); setDay(Math.min(Math.max(to, 0), LAST)); };
  const toggle = () => { if (!playing && live) setDay(0); setPlaying(!playing); };
  const control = { variant: 'subtle', color: 'gray.0', size: 'lg', radius: 'xl' };
  return (
    <div className="player">
      <Slider min={0} max={LAST} value={day} onChange={go} label={(d) => dayLabel(LAST - d)} thumbLabel="Day" size={5} thumbSize={16} color="red.6"
        classNames={{ track: 'player-track', thumb: 'player-thumb' }} />
      <Group justify="space-between" gap="xs" mt={6}>
        <Group gap={2} wrap="nowrap">
          <ActionIcon {...control} aria-label="Previous day" disabled={day === 0} onClick={() => go(day - 1)}><IconPlayerSkipBack size={18} /></ActionIcon>
          <ActionIcon {...control} size={42} aria-label={playing ? 'Pause' : 'Play the last 30 days'} onClick={toggle}>{playing ? <IconPlayerPauseFilled size={24} /> : <IconPlayerPlayFilled size={24} />}</ActionIcon>
          <ActionIcon {...control} aria-label="Next day" disabled={live} onClick={() => go(day + 1)}><IconPlayerSkipForward size={18} /></ActionIcon>
          <Text size="sm" ml={6} style={{ whiteSpace: 'nowrap' }}><b>{dayLabel(LAST - day)}</b> <span className="player-dim">/ day {day + 1} of {DAYS}</span></Text>
        </Group>
        <Group gap="xs" wrap="nowrap">
          <Button size="compact-sm" variant="subtle" color="gray.0" aria-label={`Speed ${speed} times`} onClick={() => setSpeed({ 1: 2, 2: 0.5, 0.5: 1 }[speed])}>{speed}&times;</Button>
          <Button size="compact-sm" variant="subtle" color="gray.0" aria-label="Go to live" aria-pressed={live} onClick={() => go(LAST)}
            leftSection={<span className="live-dot" style={{ background: live ? '#fa5252' : '#868e96' }} />}>Live</Button>
        </Group>
      </Group>
      <Group justify="space-between" gap="xs" mt={4}>
        <Group gap="sm">{['fine', 'attention', 'draining', 'offline', 'no_data'].filter((s) => counts[s]).map((s) => (
          <Group key={s} gap={5} wrap="nowrap"><Dot status={s} /><Text size="xs">{counts[s]} {s === 'attention' && counts[s] > 1 ? 'need attention' : STATUS[s].label.toLowerCase()}</Text></Group>))}
        </Group>
        <Text size="xs" className="player-dim">Past days are example data</Text>
      </Group>
    </div>
  );
}

function TrapList({ traps }) {
  return (
    <Table highlightOnHover verticalSpacing={7} fz="sm">
      <Table.Thead><Table.Tr><Table.Th>Trap</Table.Th><Table.Th>Area deployed</Table.Th><Table.Th>Eggs</Table.Th><Table.Th>Status</Table.Th></Table.Tr></Table.Thead>
      <Table.Tbody>{traps.map((t) => (
        <Table.Tr key={t.number} className="clickable" onClick={() => open(t.number)}>
          <Table.Td>
            <Button variant="transparent" size="compact-sm" p={0} onClick={() => open(t.number)}>{trapName(t)}</Button>
            <Text size="xs" c={t.simulated ? 'dimmed' : 'indigo'} fw={t.simulated ? 400 : 700}>{t.simulated ? 'Simulated' : 'Real'}</Text>
          </Table.Td>
          <Table.Td><Text size="sm" fw={600}>{t.area}</Text><Text size="xs" c="dimmed">{t.street}</Text></Table.Td>
          <Table.Td>{t.eggs ?? '\u2013'}</Table.Td>
          <Table.Td><StatusBadge trap={t} /></Table.Td>
        </Table.Tr>))}
      </Table.Tbody>
    </Table>
  );
}

function AlertList({ alerts }) {
  if (!alerts.length) return <Text size="sm" c="dimmed">No alerts yet.</Text>;
  return (
    <Stack gap="xs">{alerts.map(({ trap, time, kind, text }, i) => (
      <Paper key={`${trap.number}-${time}-${i}`} withBorder p="xs" className="clickable" onClick={() => open(trap.number)}>
        <Group justify="space-between"><Text size="sm" fw={600}>{trapName(trap)}, {trap.area}</Text><Text size="xs" c="dimmed">{clock(time)}</Text></Group>
        <Group gap={6} wrap="nowrap" mt={2}><Dot status={EVENT_COLOR[kind]} /><Text size="sm">{text}</Text></Group>
      </Paper>))}
    </Stack>
  );
}

export default function Overview({ traps }) {
  const [day, setDay] = useState(LAST);
  const at = (t) => {
    if (day === LAST) return { status: t.status, eggs: t.eggs, live: true };
    const past = t.days.find((d) => d.day === dayKey(LAST - day));
    return { status: past?.status ?? 'no_data', eggs: past?.eggs ?? null, live: false };
  };
  const counts = traps.reduce((all, t) => { const { status } = at(t); return { ...all, [status]: (all[status] ?? 0) + 1 }; }, {});
  const sorted = [...traps].sort((a, b) => STATUS[a.status].rank - STATUS[b.status].rank || a.number - b.number);
  const count = (...names) => traps.filter((t) => names.includes(t.status)).length;
  const alerts = traps.flatMap((trap) => [
    ...trap.events.map((e) => ({ ...e, trap })),
    ...(trap.status === 'offline' ? [{ trap, kind: 'offline', time: trap.last_seen, text: 'The trap has stopped reporting' }] : []),
  ]).sort((a, b) => new Date(b.time) - new Date(a.time)).slice(0, ALERTS_SHOWN);
  const attention = count('attention', 'offline');
  return (
    <>
      <Headline traps={sorted} />
      <SimpleGrid cols={{ base: 2, md: 4 }} mb="md">
        <Stat label="Traps online" value={`${count('fine', 'attention', 'draining')} of ${traps.length}`} sub={`${traps.filter((t) => t.simulated).length} simulated`} />
        <Stat label="Need attention" value={attention} sub="eggs, water, sensor or offline" hot={attention > 0} />
        <Stat label="Draining now" value={count('draining')} sub="after staff press Allow, or by the trap itself" />
        <Stat label="Eggs on all sticks" value={traps.reduce((sum, t) => sum + (t.eggs ?? 0), 0)} sub="from example pictures" />
      </SimpleGrid>
      <Grid>
        <Grid.Col span={{ base: 12, lg: 7 }}><TrapMap traps={traps} at={at} replayDay={day === LAST ? null : dayLabel(LAST - day)}><Player day={day} setDay={setDay} counts={counts} /></TrapMap></Grid.Col>
        <Grid.Col span={{ base: 12, lg: 5 }}>
          <Paper withBorder p="sm">
            <Tabs defaultValue="traps" classNames={{ tab: 'side-tab', tabLabel: 'side-tab-label' }}>
              <Tabs.List grow>
                <Tabs.Tab value="traps" leftSection={<IconTargetArrow size={15} />}>Traps ({traps.length})</Tabs.Tab>
                <Tabs.Tab value="alerts" leftSection={<IconBell size={15} />}>Recent alerts</Tabs.Tab>
              </Tabs.List>
              <ScrollArea h={588} mt="sm" offsetScrollbars>
                <Tabs.Panel value="traps"><TrapList traps={sorted} /></Tabs.Panel>
                <Tabs.Panel value="alerts"><AlertList alerts={alerts} /></Tabs.Panel>
              </ScrollArea>
            </Tabs>
          </Paper>
        </Grid.Col>
      </Grid>
    </>
  );
}
