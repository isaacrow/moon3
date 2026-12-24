/**
 * Moon's opening (the metallic logo over the topography, as on the sign-in page) for the manuscript reader, which is
 * a plain page without React. scripts/build-reader-opening.mjs turns it into manuscript-reader/app/opening.js.
 */
import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import MetallicPaint from '../app/components/MetallicPaint';
import Topography from '../app/components/Topography';

const Metal = MetallicPaint as any;
const Lines = Topography as any;
const LOGO = '/moonwhite.png';
const STAYS = 3400; // as long as on the sign-in page

function Opening({ done }: { done: () => void }) {
  const [going, setGoing] = useState(false);
  const ar = document.documentElement.lang === 'ar';
  const leave = () => setGoing(true);
  useEffect(() => {
    const t = setTimeout(leave, STAYS);
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape' || e.key === 'Enter') leave(); };
    window.addEventListener('keydown', key);
    return () => { clearTimeout(t); window.removeEventListener('keydown', key); };
  }, []);
  useEffect(() => {
    if (!going) return;
    const t = setTimeout(done, 650);
    return () => clearTimeout(t);
  }, [going]);
  return (
    <div className={`opening${going ? ' going' : ''}`} role="dialog" aria-label={ar ? 'مخطوطات Moon' : 'Moon Manuscripts'} dir={ar ? 'rtl' : 'ltr'}>
      <div className="opening-lines">
        <Lines color="#94a3b8" lineCount={26} lineWidth={0.85} elevation={1} tilt={26} speed={0.16} morph={0.2} glow={0.25}
          brightness={0.75} fog={0.42} mouseInteraction hoverEffect="lift" clickEffect="pulse" />
      </div>
      <div className="opening-card">
        <div className="opening-logo"><Metal imageSrc={LOGO} scale={1} /></div>
        <h2>{ar ? 'مخطوطات Moon' : 'Moon Manuscripts'}</h2>
        <p>{ar ? 'يقرأ المخطوطات ويفهمها ويتعلّم منها' : 'Reads manuscripts, understands them and learns from them'}</p>
        <button type="button" onClick={leave}>{ar ? 'ادخل' : 'Enter'}</button>
      </div>
    </div>
  );
}

let open = false;
function play() {
  if (open) return;
  open = true;
  const at = document.createElement('div');
  document.body.append(at);
  const root = createRoot(at);
  root.render(<Opening done={() => { root.unmount(); at.remove(); open = false; }} />); // taken down whole, so the graphics card is free again
}

/** The live metal logo in the header, only while the pointer is on it. */
function jewel(el: HTMLElement) {
  let root: ReturnType<typeof createRoot> | null = null;
  const at = document.createElement('span');
  at.className = 'jewel-live';
  el.addEventListener('pointerenter', () => {
    if (root) return;
    el.append(at);
    root = createRoot(at);
    root.render(<Metal imageSrc={LOGO} scale={1.1} />);
  });
  el.addEventListener('pointerleave', () => { root?.unmount(); root = null; at.remove(); });
}

const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const logo = document.getElementById('moon');
if (logo && !calm) {
  jewel(logo);
  logo.addEventListener('dblclick', play);
}
// Once a visit, on the front page only: a link to a page opens that page at once, and so does the reader inside Moon.
const front = !location.hash || location.hash === '#';
if (!calm && front && window.top === window && !sessionStorage.getItem('opened')) play();
sessionStorage.setItem('opened', '1');
