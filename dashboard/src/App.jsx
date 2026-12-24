import { useEffect, useState } from 'react';
import { Alert, Anchor, AppShell, Badge, Button, Center, Container, Group, Loader, Modal, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core';
import { useLive } from './lib.js';
import Overview from './Overview.jsx';
import CameraPage from './CameraPage.jsx';
import HowPage from './HowPage.jsx';
import TrapPage from './TrapPage.jsx';

function useHash() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const change = () => { setHash(window.location.hash); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  return hash;
}

/** Name and password are kept in memory only, so closing the page forgets them. */
function StaffForm({ opened, onClose, staff, onSave }) {
  const [name, setName] = useState(staff?.name ?? '');
  const [password, setPassword] = useState('');
  return (
    <Modal opened={opened} onClose={onClose} title="Staff details">
      <form onSubmit={(e) => { e.preventDefault(); onSave({ name, password }); setPassword(''); onClose(); }}>
        <Stack>
          <Text size="sm">Needed for Allow, Wait and egg photos. Your name is saved with each decision.</Text>
          <TextInput label="Name" maxLength={64} autoComplete="off" value={name} onChange={(e) => setName(e.currentTarget.value)} />
          <PasswordInput label="Staff password" required autoComplete="off" value={password} onChange={(e) => setPassword(e.currentTarget.value)} />
          <Button type="submit">Use these details</Button>
        </Stack>
      </form>
    </Modal>
  );
}

export default function App() {
  const hash = useHash();
  const { data, error, load } = useLive('/api/v1/traps');
  const [staff, setStaff] = useState(null);
  const [asking, setAsking] = useState(false);
  // #/trap/1, #/trap/1/how, #/trap/1/camera. The short #/camera is easy to type on the phone.
  const [, number, page] = (hash === '#/camera' ? '#/trap/1/camera' : hash).match(/^#\/trap\/(\d+)(?:\/(how|camera))?$/) ?? [];
  const trap = data?.traps.find((t) => String(t.number) === number);
  const simulated = data?.traps.filter((t) => t.simulated).length;
  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header style={{ background: '#16213e', borderBottom: 'none' }}>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Anchor href="#/" underline="never" c="white"><Title order={4}>Ovitrap Twin</Title></Anchor>
            <Text c="gray.4" size="sm" visibleFrom="xs">Gelugor, Penang{trap ? ` / Trap ${trap.number}` : ''}</Text>
          </Group>
          <Group gap="xs" wrap="nowrap">
            {data && <Badge color="yellow" variant="light" visibleFrom="xs">{simulated} of {data.traps.length} traps simulated</Badge>}
            {data?.demo_mode && <Badge color="yellow" variant="light" visibleFrom="md">Trap 1 time is sped up: 1 second = 1 minute</Badge>}
            <Button size="xs" variant="white" onClick={() => setAsking(true)}>{staff ? staff.name || 'Staff' : 'Staff'}</Button>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Container size={1500} px={0}>
          {error && <Alert color="red" mb="md" title="Cannot reach the server">{data ? 'The page shows old values.' : error}</Alert>}
          {!data ? !error && <Center h={400}><Loader /></Center>
            : trap && page === 'how' ? <HowPage key={trap.device_id} trap={trap} />
            : trap && page === 'camera' ? <CameraPage key={trap.device_id} trap={trap} staff={staff} askStaff={() => setAsking(true)} />
            : trap ? <TrapPage key={trap.device_id} trap={trap} staff={staff} askStaff={() => setAsking(true)} onChange={load} />
              : <Overview traps={data.traps} />}
        </Container>
      </AppShell.Main>
      <StaffForm opened={asking} onClose={() => setAsking(false)} staff={staff} onSave={setStaff} />
    </AppShell>
  );
}
