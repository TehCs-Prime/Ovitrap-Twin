import { useState } from 'react';
import { Modal } from '@mantine/core';
import ZoomPhoto from './ZoomPhoto.jsx';

/** The pictures of each step of the egg count. Click one to see it large. */
export default function PhotoSteps({ photo }) {
  const [open, setOpen] = useState(null);
  const steps = Object.entries(photo.steps).map(([step, link], i) => {
    const words = step.replaceAll('_', ' ');
    return { link, name: `${i + 1}. ${words[0].toUpperCase()}${words.slice(1)}` };
  });
  return (
    <>
      <div className="steps">{steps.map((s, i) => (
        <figure key={s.name}><button type="button" onClick={() => setOpen(i)} aria-label={`Open ${s.name}`}><img src={s.link} alt="" /></button><figcaption>{s.name}</figcaption></figure>))}</div>
      <Modal opened={open !== null} onClose={() => setOpen(null)} title={open !== null && steps[open].name} size="xl" centered>
        {open !== null && <div className="photo-box large"><ZoomPhoto src={steps[open].link} alt={steps[open].name} /></div>}
      </Modal>
    </>
  );
}
