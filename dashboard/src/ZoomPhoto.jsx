import { useEffect, useRef, useState } from 'react';
import { ActionIcon } from '@mantine/core';
import { IconMinus, IconPlus, IconZoomReset } from '@tabler/icons-react';

const MOST = 8; // times the size of the box. Enough to see one egg clearly
const START = { scale: 1, x: 0, y: 0 };

/** A photo with zoom: buttons, mouse wheel or double click. Drag to move it when it is zoomed in. */
export default function ZoomPhoto({ src, alt }) {
  const box = useRef(null);
  const from = useRef(null); // where a drag started
  const [view, setView] = useState(START);
  useEffect(() => setView(START), [src]);

  // Keep the point (px, py), measured from the middle of the box, in the same place.
  const zoom = (times, px = 0, py = 0) => setView((v) => {
    const scale = Math.min(Math.max(v.scale * times, 1), MOST);
    if (scale === 1) return START;
    const k = scale / v.scale;
    return keepInside({ scale, x: px - (px - v.x) * k, y: py - (py - v.y) * k });
  });
  const keepInside = (v) => {
    const { clientWidth: w, clientHeight: h } = box.current;
    const photo = box.current.firstChild; // its size before zooming
    const mx = Math.max((photo.offsetWidth * v.scale - w) / 2, 0), my = Math.max((photo.offsetHeight * v.scale - h) / 2, 0);
    return { ...v, x: Math.min(Math.max(v.x, -mx), mx), y: Math.min(Math.max(v.y, -my), my) };
  };
  const middle = (e) => { const r = box.current.getBoundingClientRect(); return [e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2]; };

  useEffect(() => {
    // React cannot stop the page from scrolling here, so the wheel is handled directly.
    const node = box.current;
    const wheel = (e) => { e.preventDefault(); zoom(e.deltaY < 0 ? 1.25 : 0.8, ...middle(e)); };
    node.addEventListener('wheel', wheel, { passive: false });
    return () => node.removeEventListener('wheel', wheel);
  }, []);

  const zoomed = view.scale > 1;
  const button = { variant: 'default', size: 'md' };
  return (
    <>
      <div ref={box} className="zoom-area" style={{ cursor: zoomed ? 'grab' : 'zoom-in', touchAction: zoomed ? 'none' : 'auto' }}
        onDoubleClick={(e) => (zoomed ? setView(START) : zoom(3, ...middle(e)))}
        onPointerDown={(e) => { if (!zoomed) return; e.currentTarget.setPointerCapture(e.pointerId); from.current = { x: e.clientX - view.x, y: e.clientY - view.y }; }}
        onPointerMove={(e) => { if (from.current) { const { x, y } = from.current; const to = { x: e.clientX - x, y: e.clientY - y }; setView((v) => keepInside({ ...v, ...to })); } }}
        onPointerUp={() => { from.current = null; }} onPointerCancel={() => { from.current = null; }}>
        <img src={src} alt={alt} draggable={false} style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }} />
      </div>
      <div className="zoom-buttons">
        <ActionIcon {...button} aria-label="Zoom in" disabled={view.scale >= MOST} onClick={() => zoom(1.5)}><IconPlus size={16} /></ActionIcon>
        <ActionIcon {...button} aria-label="Zoom out" disabled={!zoomed} onClick={() => zoom(1 / 1.5)}><IconMinus size={16} /></ActionIcon>
        <ActionIcon {...button} aria-label="Show the whole photo" disabled={!zoomed} onClick={() => setView(START)}><IconZoomReset size={16} /></ActionIcon>
      </div>
    </>
  );
}
