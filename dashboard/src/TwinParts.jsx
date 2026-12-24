import { Accordion, Anchor, Group, Text } from '@mantine/core';
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { signed } from './lib.js';
import { Card, NONE, STAGE_COLOR } from './TrapPage.jsx';

const YOUNG = ['egg', 'larva', 'pupa'];
const show = (value, unit, digits) => (value == null ? NONE : `${value.toFixed(digits)}${unit}`);

/** One question, answered in boxes from left to right. The last box is the answer. */
const Row = ({ question, boxes, note }) => (
  <section className="answer">
    <Text fw={700}>{question}</Text>
    <ol className="lane">{boxes.map(([name, value, words]) => (
      <li key={name}><Text size="xs" c="dimmed" fw={600}>{name}</Text><Text fz={22} fw={700} lh={1.3}>{value}</Text><Text size="xs">{words}</Text></li>))}</ol>
    {note && <Text size="sm" mt={8}>{note}</Text>}
  </section>);

function trapBoxes({ trap, our_trap: ours, working }) {
  const { egg_clock: eggs } = working;
  const water = trap.sensors.water_temp_c;
  const running = ['IDLE', 'ALERTED'].includes(ours?.phase);
  const first = ['Water now', water.status === 'ok' ? show(water.value, ' °C', 1) : NONE, water.status === 'ok' ? 'measured by the trap' : water.status];
  if (!running) return [first, ['Eggs', 'Stopped', 'starts again with a clean stick and water']];
  if (!eggs) return [first, ['Eggs', 'Waiting', 'for the first water temperature']];
  const speed = ['Eggs grow', `${eggs.per_day_pct}% a day`, `at ${eggs.water_temp_c.toFixed(1)} °C. Warmer is faster`];
  const grown = ['Grown so far', `${eggs.grown_pct}%`, eggs.grown_pct < 100 ? `${(100 - eggs.grown_pct).toFixed(1)}% left until they hatch` : 'enough to hatch'];
  if (!ours.eggs) return [first, speed, grown, ['Eggs in the photo', ours.eggs === 0 ? '0' : 'No photo', 'so there is no hatching alert']];
  const days = ours.days_to_hatch;
  return [first, speed, grown,
    ['Eggs hatch in', days > 0 ? `${days.toFixed(1)} days` : 'Now', days > 0 ? `${(100 - eggs.grown_pct).toFixed(1)} ÷ ${eggs.per_day_pct}` : 'may have happened'],
    ['So', days <= working.alert_days ? 'Alert staff' : 'No alert yet', `the alert comes ${working.alert_days} day before hatching`]];
}

function areaBoxes(p) {
  const [water, air, humidity] = p.climate.at(-1) ?? [];
  const change = p.adult_change_pct;
  return [
    ['Latest weather used', water == null ? NONE : `${air} °C`, water == null ? '' : `air. Water ${water} °C, humidity ${humidity}%`],
    ['Every hour', 'Born, Grow, Die', 'the weather decides how many'],
    ['Adults 7 days ago', '100', 'we call that week 100'],
    ['Adults now', (100 + change).toFixed(1), 'compared with that 100'],
    ['So', signed(change), `${p.words}. Up to ±${p.normal_change_pct}% in a week is normal`]];
}

const LINKS = {
  'Valdez et al. 2017': 'https://arxiv.org/abs/1711.07164',
  'Magori et al. 2009': 'https://doi.org/10.1371/journal.pntd.0000508',
  'Mordecai et al. 2017': 'https://doi.org/10.1371/journal.pntd.0005568',
  'Schmidt et al. 2018': 'https://doi.org/10.1186/s13071-018-2808-6',
  'Open-Meteo past weather (CC BY 4.0)': 'https://open-meteo.com/',
};
const Sources = ({ names }) => (
  <Group justify="flex-end" gap="sm" mt="sm"><Text size="sm" c="dimmed">{names.length > 1 ? 'Sources:' : 'Source:'}</Text>
    {names.map((name) => <Anchor key={name} size="sm" href={LINKS[name]} target="_blank" rel="noreferrer">{name}</Anchor>)}</Group>);

/** One step of a calculation. sum: operators as text, and [value, label] for each number. */
const Step = ({ title, sum, note, sources, own }) => (
  <div className="step">
    <Group justify="space-between" gap="xs"><Text size="sm" fw={700}>{title}</Text>
      <Group gap="sm">{sources?.map((name) => <Anchor key={name} size="xs" href={LINKS[name]} target="_blank" rel="noreferrer">{name}</Anchor>)}{own && <Text size="xs" c="dimmed">{own}</Text>}</Group></Group>
    <div className="sum">{sum.map((part, i) => (typeof part === 'string' ? <span key={i} className="sign">{part}</span>
      : <div key={i} className={`number ${i === sum.length - 1 ? 'last' : ''}`}><b>{part[0]}</b><small>{part[1]}</small></div>))}</div>
    {note && <Text size="xs" c="dimmed" mt={6}>{note}</Text>}
  </div>);

function Formulas({ trap, our_trap: ours, working }) {
  const { egg_clock: eggs } = working;
  const running = ['IDLE', 'ALERTED'].includes(ours?.phase);
  const growing = running && eggs && eggs.grown_pct < 100;
  const left = growing ? (100 - eggs.grown_pct).toFixed(1) : null;
  const drain = running ? ours.days_to_safety_drain : null;
  const usable = (sensor) => (sensor.status === 'ok' ? sensor.value.toFixed(1) : 'T');
  const missing = (sensor, words) => (sensor.status === 'ok' ? words : `waiting: ${sensor.status}`);
  const { water_temp_c: waterSensor, air_temp_c: airSensor } = trap.sensors;
  const inWater = usable(trap.sensors.water_temp_c), inAir = usable(trap.sensors.air_temp_c);
  const { growth, growth_curve: curve, growth_numbers: numbers } = working;
  const water = trap.sensors.water_temp_c.value;
  const [r, a, b, h] = numbers.egg;
  return (
    <Accordion variant="contained" mt="md">
      <Accordion.Item value="growth"><Accordion.Control>Formula: how fast they grow</Accordion.Control><Accordion.Panel>
        <Text size="sm" fw={600}>Growth per day at each water temperature</Text>
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={curve} margin={{ top: 18, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="#e9ecef" />
            <XAxis dataKey="water" type="number" domain={['dataMin', 'dataMax']} tickCount={9} unit="°" fontSize={12} />
            <YAxis unit="%" fontSize={12} width={44} />
            <Tooltip formatter={(v) => `${v.toFixed(1)}% a day`} labelFormatter={(t) => `Water ${t} °C`} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {growth && <ReferenceLine x={water} stroke="#212529" strokeDasharray="4 3" label={{ value: `now ${water.toFixed(1)} °C`, position: 'top', fontSize: 12 }} />}
            {YOUNG.map((s) => <Line key={s} dataKey={s} name={s[0].toUpperCase() + s.slice(1)} stroke={STAGE_COLOR[s]} strokeWidth={2} dot={false} isAnimationActive={false} />)}
          </LineChart>
        </ResponsiveContainer>
        <div className="equation" role="math" aria-label="growth = r × (K ÷ 298) × exp(A ÷ 1.987 × (1/298 − 1/K)) ÷ (1 + exp(B ÷ 1.987 × (1/H − 1/K)))">
          <span>growth per day =</span>
          <span className="fraction">
            <span><b>r</b> × (K ÷ 298) × e<sup><b>A</b> ÷ 1.987 × (1/298 − 1/K)</sup></span>
            <span>1 + e<sup><b>B</b> ÷ 1.987 × (1/<b>H</b> − 1/K)</sup></span></span></div>
        <div className="settings">{[
          ['r', r, 'Growth per day at 25 °C, so 24% a day'],
          ['A', a.toLocaleString(), 'How strongly warmth speeds up growth'],
          ['B', b.toLocaleString(), 'How strongly too much heat slows growth'],
          ['H', h.toLocaleString(), 'Where the slowing starts. Eggs never reach it'],
        ].map(([name, value, words]) => <div key={name}><Text size="sm" c="dimmed" fw={700}>{name}</Text><Text fz={20} fw={700}>{value}</Text><Text size="xs">{words}</Text></div>)}</div>
        <Text size="xs" c="dimmed" ta="center" mt={6}>These numbers are for eggs. Larva and pupa have their own.</Text>
        <Sources names={['Valdez et al. 2017']} />
      </Accordion.Panel></Accordion.Item>
      <Accordion.Item value="trap"><Accordion.Control>Formula: when the eggs hatch</Accordion.Control><Accordion.Panel>
        <Step title="1. Every hour, the eggs grow a little" sources={['Magori et al. 2009']}
          sum={growing ? [[`${eggs.grown_pct}%`, 'grown so far'], '+', [`${(eggs.per_day_pct / 24).toFixed(1)}%`, `one hour: ${eggs.per_day_pct}% a day ÷ 24`], '=', [`${Math.min(eggs.grown_pct + eggs.per_day_pct / 24, 100).toFixed(1)}%`, 'an hour from now']]
            : [['Grown so far', 'starts at 0%'], '+', ['Growth in an hour', 'growth per day ÷ 24'], '=', ['New total', 'hatches at 100%']]} />
        <Step title="2. What is left gives the hatching time" sources={['Valdez et al. 2017']}
          sum={growing ? [[`${left}%`, `left: 100 − ${eggs.grown_pct}`], '÷', [`${eggs.per_day_pct}%`, 'growth per day'], '=', [`${((100 - eggs.grown_pct) / eggs.per_day_pct).toFixed(1)} days`, 'until they hatch']]
            : [['Left to grow', '100% − grown so far'], '÷', ['Growth per day', 'from the water temperature'], '=', ['Days', 'until they hatch']]}
          note="The growth per day comes from this study. The division is our own step." />
        <Step title="3. Drain by itself before the first pupa" own="Our own safety rule"
          sum={drain != null ? [[`${(drain + working.pupa_margin_days).toFixed(1)} days`, 'until the first pupa: egg + larva time'], '−', [`${working.pupa_margin_days} day`, 'to be safe'], '=', [`${drain.toFixed(1)} days`, 'until the trap drains']]
            : [['Days to the first pupa', 'egg + larva time'], '−', [`${working.pupa_margin_days} day`, 'to be safe'], '=', ['Days', 'until the trap drains']]}
          note="A photo cannot show how old an egg is, so we count from the moment the clean stick was put in." />
      </Accordion.Panel></Accordion.Item>
      <Accordion.Item value="area"><Accordion.Control>Formula: Born, Grow, Die</Accordion.Control><Accordion.Panel>
        <Step title="Every hour, for eggs, larvae, pupae and adults" sources={['Valdez et al. 2017']}
          sum={[['Now', 'how many there are'], '+', ['Born', 'laid, or grown from the stage before'], '−', ['Grown', 'moved to the next stage'], '−', ['Died', ''], '=', ['Next hour', 'the new number']]} />
        <Step title="Born: eggs from one female" sources={['Mordecai et al. 2017']}
          sum={[[`0.00856 × ${inAir} × (${inAir} − 14.58) × √(34.61 − ${inAir})`, 'air temperature, °C'], '=', [show(working.eggs_per_female_per_day, '', 1), missing(airSensor, 'eggs a day')]]}
          note="We take half of the adults as female." />
        <Step title="Die: young that live to become adults" sources={['Mordecai et al. 2017']}
          sum={[[`0.00599 × (${inWater} − 13.56) × (38.29 − ${inWater})`, 'water temperature, °C'], '=', [show(working.egg_to_adult_pct, '%', 0), missing(waterSensor, 'survive')]]}
          note="Fewer survive when there are too many larvae. The idea is from Valdez et al. We set the strength so that normal Penang weather keeps the number steady." />
        <Step title="Die: how long adults live" sources={['Mordecai et al. 2017', 'Schmidt et al. 2018']}
          sum={[[`0.148 × (${inAir} − 9.16) × (37.73 − ${inAir})`, 'air temperature, °C'], '=', [show(working.adult_life_days, '', 1), missing(airSensor, 'days')]]}
          note="Shorter when the air is drier than normal (Schmidt et al.)." />
        <Sources names={['Open-Meteo past weather (CC BY 4.0)']} />
      </Accordion.Panel></Accordion.Item>
    </Accordion>);
}

export default function DigitalTwin({ state }) {
  const { our_trap: ours, population: p, working } = state;
  const drain = ['IDLE', 'ALERTED'].includes(ours?.phase) ? ours.days_to_safety_drain : null;
  return (
    <Card title="3. The digital twin" sub="A virtual copy of the mosquitoes. We cannot watch them grow, but we can measure the temperature and work it out.">
      <Row question="When will the eggs in this trap hatch?" boxes={trapBoxes(state)}
        note={drain != null && <><b>If nobody answers:</b> the trap drains by itself in about {Math.max(drain, 0).toFixed(1)} days, {working.pupa_margin_days} day before the first pupa.</>} />
      {p ? <Row question="Are mosquitoes around here going up or down?" boxes={areaBoxes(p)}
        note="Nobody knows the real number of mosquitoes, so this is an estimate in percent. It does not use the egg photo." />
        : <Text size="sm">Past weather is not loaded. Run load_past_weather.py.</Text>}
      <Formulas trap={state.trap} our_trap={ours} working={working} />
    </Card>);
}
