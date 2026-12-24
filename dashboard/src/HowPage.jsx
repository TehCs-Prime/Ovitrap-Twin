import { Alert, Badge, Button, Center, Group, Loader, Stack, Text, Title } from '@mantine/core';
import { IconArrowLeft, IconBell, IconCpu, IconDroplet, IconRefresh, IconSend, IconServer, IconTemperature } from '@tabler/icons-react';
import { clock, trapName, useLive } from './lib.js';
import PhotoSteps from './PhotoSteps.jsx';
import { Card, EggCount } from './TrapPage.jsx';
import DigitalTwin from './TwinParts.jsx';

const FLOW = [
  [IconTemperature, 'Trap measures', 'Water and air temperature, humidity and water level.'],
  [IconSend, 'Sends by Wi-Fi', 'Readings travel as short MQTT messages.'],
  [IconServer, 'Server checks', 'Bad samples are removed. Good values are saved.'],
  [IconCpu, 'Digital twin updates', 'It works out growth, hatching time and population.'],
  [IconBell, 'Staff decide', 'Before hatching, staff get an alert and press Allow or Wait.'],
  [IconDroplet, 'Trap drains', 'Allow goes back to the trap by MQTT, and it drains the water.'],
];

function Flow() {
  return (
    <Card title="1. How the system flows" sub="From the trap to the digital twin, and back to the trap.">
      <ol className="flow">{FLOW.map(([Icon, name, words]) => (
        <li key={name}><Icon size={26} stroke={1.7} aria-hidden="true" /><Text fw={700} size="sm">{name}</Text><Text size="xs" c="dimmed">{words}</Text></li>))}</ol>
      <Group gap={8} mt="sm" wrap="nowrap" align="flex-start"><IconRefresh size={18} style={{ flex: 'none' }} aria-hidden="true" />
        <Text size="sm">Staff put in a clean stick and water, and it starts again.</Text></Group>
      <Text size="sm" mt="xs"><b>Egg photo:</b> staff photograph the stick and the server counts the eggs. The hatching alert needs at least 1 egg.</Text>
      <Text size="sm" mt={4}><b>If nobody answers:</b> the trap drains by itself 1 day before the first pupa.</Text>
    </Card>);
}

function Eggs({ photo }) {
  return (
    <Card title="2. Egg count from the photo" right={photo && <EggCount count={photo.aedes_count} />}
      sub="The server finds dark spots on the stick, removes those with the wrong size or shape, and counts the rest.">
      {photo ? <>
        <PhotoSteps photo={photo} />
        <Text size="sm" mt="sm">It can be wrong, so compare the last picture with the first.</Text>
        <Text size="xs" c="dimmed">Ovitrap photo set from Córdoba, Argentina</Text></>
        : <Text size="sm">No photo of this stick yet. Add one on the trap page.</Text>}
    </Card>);
}

/** The Processing page: how one trap's readings become the results, with its real values. */
export default function HowPage({ trap }) {
  const { data: state, error } = useLive(`/api/v1/state?device_id=${encodeURIComponent(trap.device_id)}`);
  if (!state) return error ? <Alert color="red">{error}</Alert> : <Center h={400}><Loader /></Center>;
  return (
    <Stack gap="md">
      <Group gap="sm">
        <Button variant="default" leftSection={<IconArrowLeft size={16} />} component="a" href={`#/trap/${trap.number}`}>{trapName(trap)}</Button>
        <Title order={1} fz={26}>How it works</Title>
        <Badge variant="outline" color={trap.simulated ? 'gray' : 'indigo'}>{trap.simulated ? 'Simulated trap' : 'Real trap'}</Badge>
      </Group>
      <Group gap="sm" align="baseline">
        <Title order={2} fz={20}>{trapName(trap)}, {trap.area}</Title>
        <Text size="sm" c="dimmed">{trap.street}</Text>
        {state.trap && <Text size="sm" ml="auto">Values from <b>{clock(state.trap.last_seen)}</b></Text>}
      </Group>
      <Flow />
      {!state.trap ? <Alert color="gray">This trap has not sent a reading yet, so there is nothing to show.</Alert> : <>
        {!state.trap.online && <Alert color="gray">The trap is offline. These are its last values.</Alert>}
        <Eggs photo={state.our_trap?.photo} />
        <DigitalTwin state={state} /></>}
    </Stack>);
}
