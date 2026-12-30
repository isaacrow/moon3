/** A page photo that can be moved and zoomed, with its lines; the smart cursor walks over it. */
import React, { useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { Maximize, MousePointer2, ZoomIn, ZoomOut } from 'lucide-react';
import '../../../../manuscript-reader/app/guide.js';
import { imageUrl, reader, type GuideStep, type ReaderLine, type ReaderPage } from '../../utils/manuscriptReader';

export interface PhotoHandle { show: (lines: number[]) => void }
interface Guide { start: (s: GuideStep[]) => Guide; stop: () => void; line: (l: ReaderLine, box: number[]) => void }

const boxOf = (l: ReaderLine): [number, number, number, number] => {
  const x = l.poly.map((p) => p[0]), y = l.poly.map((p) => p[1]);
  return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)];
};

export const PhotoView = React.forwardRef<PhotoHandle, { page: ReaderPage; isAr: boolean; active: number[]; onLine: (n: number) => void; onOpen: (key: string) => void; autoGuide?: boolean }>(
  function PhotoView({ page, isAr, active, onLine, onOpen, autoGuide }, ref) {
    const view = useRef<HTMLDivElement>(null), stage = useRef<HTMLDivElement>(null);
    const cam = useRef({ x: 0, y: 0, k: 0.1 }), drag = useRef<{ x: number; y: number; ox: number; oy: number; far: number; n?: string } | null>(null);
    const guide = useRef<Guide | null>(null);
    const [guiding, setGuiding] = useState<'off' | 'wait' | 'on'>('off');
    const [error, setError] = useState('');
    const [w, h] = page.size;

    const move = useCallback((x: number, y: number, k: number) => {
      cam.current = { x, y, k };
      if (stage.current) stage.current.style.transform = `translate(${x}px,${y}px) scale(${k})`;
    }, []);
    const fit = useCallback(() => {
      const r = view.current?.getBoundingClientRect();
      if (!r?.width) return;
      const k = Math.min(r.width / w, r.height / h);
      move((r.width - w * k) / 2, (r.height - h * k) / 2, k);
    }, [w, h, move]);
    const zoom = useCallback((f: number, x?: number, y?: number) => {
      const r = view.current!.getBoundingClientRect(), c = cam.current;
      const px = x ?? r.width / 2, py = y ?? r.height / 2, k = Math.min(8, Math.max(0.03, c.k * f));
      move(px - ((px - c.x) * k) / c.k, py - ((py - c.y) * k) / c.k, k);
    }, [move]);

    useEffect(() => {
      fit();
      const el = view.current!;
      const see = new ResizeObserver(() => { if (!guide.current) fit(); });
      see.observe(el);
      // A listener of our own: React's wheel listeners cannot stop the page from scrolling.
      const wheel = (e: WheelEvent) => { e.preventDefault(); const r = el.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top); };
      el.addEventListener('wheel', wheel, { passive: false });
      return () => { see.disconnect(); el.removeEventListener('wheel', wheel); guide.current?.stop(); guide.current = null; };
    }, [fit, zoom]);

    const show = (lines: number[]) => {
      const L = page.lines.filter((l) => lines.includes(l.n));
      const r = view.current?.getBoundingClientRect();
      if (!L.length || !r) return;
      const B = L.map(boxOf), x0 = Math.min(...B.map((b) => b[0])), y0 = Math.min(...B.map((b) => b[1])), x1 = Math.max(...B.map((b) => b[2])), y1 = Math.max(...B.map((b) => b[3]));
      const k = Math.min(1.4, (r.width * 0.9) / (x1 - x0), (r.height * 0.5) / (y1 - y0));
      if (stage.current) { stage.current.style.transition = 'transform .6s cubic-bezier(.2,.8,.2,1)'; setTimeout(() => { if (stage.current) stage.current.style.transition = ''; }, 620); }
      move(r.width / 2 - ((x0 + x1) / 2) * k, r.height / 2 - ((y0 + y1) / 2) * k, k);
    };
    useImperativeHandle(ref, () => ({ show }));

    const toggleGuide = useCallback(async () => {
      if (guide.current) { guide.current.stop(); return; }
      setGuiding('wait');
      setError('');
      try {
        const steps = await reader.guide(page.key);
        if (!view.current || guide.current) return;
        guide.current = new (globalThis as any).MoonGuide({
          view: view.current, size: page.size, ar: isAr, camera: () => cam.current, move,
          ask: (q: string) => reader.ask(page.key, q, isAr ? 'ar' : 'en'),
          onNear: (key: string) => { guide.current?.stop(); onOpen(key); },
          onClose: () => { guide.current = null; setGuiding('off'); },
        }).start(steps);
        setGuiding('on');
      } catch (e) {
        setGuiding('off');
        setError((e as Error).message);
      }
    }, [page, isAr, move, onOpen]);
    useEffect(() => { if (autoGuide) toggleGuide(); /* once, for the page it was opened on */ }, []); // eslint-disable-line react-hooks/exhaustive-deps

    const tool = 'h-10 min-w-10 px-3 inline-flex items-center justify-center gap-1.5 rounded-xl text-sm font-bold cursor-pointer text-slate-900 hover:bg-white disabled:opacity-50';
    return (
      <div
        ref={view} dir="ltr" className="relative w-full h-full overflow-hidden rounded-2xl bg-slate-900 touch-none select-none cursor-grab active:cursor-grabbing"
        onPointerDown={(e) => {
          if ((e.target as Element).closest('button,input,.mg_ .tell_')) return;
          const c = cam.current;
          drag.current = { x: e.clientX, y: e.clientY, ox: c.x, oy: c.y, far: 0, n: (e.target as SVGElement).dataset?.n };
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) return;
          const a = e.clientX - d.x, b = e.clientY - d.y;
          d.far = Math.max(d.far, Math.hypot(a, b));
          move(d.ox + a, d.oy + b, cam.current.k);
        }}
        onPointerUp={() => {
          const d = drag.current;
          drag.current = null;
          if (!d || d.far >= 5 || d.n == null) return;
          const l = page.lines.find((x) => x.n === Number(d.n));
          if (!l) return;
          if (guide.current) guide.current.line(l, boxOf(l)); else onLine(l.n);
        }}
        onPointerCancel={() => { drag.current = null; }}
      >
        <div ref={stage} className="absolute top-0 left-0 origin-top-left" style={{ width: w, height: h }}>
          <img src={imageUrl(page.key)} alt={page.title || page.call} width={w} height={h} draggable={false} className="block max-w-none" style={{ width: w, height: h }} />
          <svg viewBox={`0 0 ${w} ${h}`} className="absolute inset-0 w-full h-full">
            {page.lines.map((l) => (
              <polygon key={l.n} data-n={l.n} points={l.poly.map((p) => p.join()).join(' ')} className="cursor-pointer hover:fill-sky-500/20"
                fill={active.includes(l.n) ? 'rgba(14,132,216,.28)' : 'transparent'} stroke={active.includes(l.n) ? '#0b84d8' : 'none'} strokeWidth={Math.max(3, w / 700)} />
            ))}
          </svg>
        </div>
        <div className="absolute bottom-3 inset-x-0 flex justify-center pointer-events-none z-[5]">
          <div className="pointer-events-auto flex items-center gap-1 p-1 rounded-2xl bg-white/85 shadow-lg" dir={isAr ? 'rtl' : 'ltr'}>
            <button type="button" className={tool} onClick={() => zoom(1.4)} aria-label={isAr ? 'تكبير' : 'Zoom in'}><ZoomIn className="h-4 w-4" /></button>
            <button type="button" className={tool} onClick={() => zoom(1 / 1.4)} aria-label={isAr ? 'تصغير' : 'Zoom out'}><ZoomOut className="h-4 w-4" /></button>
            <button type="button" className={tool} onClick={fit} aria-label={isAr ? 'الصفحة كاملة' : 'Whole page'}><Maximize className="h-4 w-4" /></button>
            <button type="button" className={`${tool} ${guiding === 'on' ? '!bg-slate-900 !text-white' : ''}`} onClick={toggleGuide} disabled={guiding === 'wait'} aria-pressed={guiding === 'on'}>
              <MousePointer2 className={`h-4 w-4 ${guiding === 'wait' ? 'animate-pulse' : ''}`} /> {isAr ? 'أرشدني' : 'Guide me'}
            </button>
          </div>
        </div>
        {error && <p role="alert" className="absolute top-3 inset-x-3 p-3 rounded-xl bg-white text-sm text-slate-900" dir="auto">{error}</p>}
      </div>
    );
  });
