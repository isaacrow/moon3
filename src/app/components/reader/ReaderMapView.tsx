/** The mind map of a manuscript: author, copyist, subject, work, people, verses and hadith on its pages, and its nearest neighbours. */
import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, BookOpenText, Loader2, X } from 'lucide-react';
import { reader, type MapItem, type ReaderBook, type ReaderMap, type Tafsir } from '../../utils/manuscriptReader';
import { dark, light } from '../CirculationDesk';

const BRANCH: Record<string, [string, string, string]> = {
  author: ['مؤلف', 'Author', '#7c4ddb'], copyist: ['الناسخ', 'Copyist', '#0a72bb'], about: ['أشخاص يتحدث عنهم', 'About', '#7c4ddb'], other: ['آخرون في السجل', 'Others in the record', '#566377'],
  date: ['التاريخ', 'Date', '#566377'], subject: ['الموضوع', 'Subject', '#0f7f5b'], work: ['مرتبط بهذا العمل', 'Belongs with this work', '#b45f04'], person: ['مذكورون في صفحاته', 'Named on its pages', '#0a72bb'],
  verse: ['آيات قرآنية', 'Quran verses', '#0f7f5b'], hadith: ['أحاديث وأقوال', 'Hadith and sayings', '#b45f04'], meaning: ['قريب في المعنى', 'Close in meaning', '#c8323b'],
};

export function TafsirBox({ list, isAr }: { list: Tafsir[]; isAr: boolean }) {
  return (
    <>
      {list.map((t, i) => (
        <details key={i} className="mt-2 rounded-xl bg-slate-900/5 px-3 py-2">
          <summary className="cursor-pointer text-xs font-bold text-slate-800">
            {isAr ? t.book.ar : t.book.en}{t.a < t.b ? (isAr ? ` (الآيات ${t.a}–${t.b})` : ` (verses ${t.a}–${t.b})`) : ''}
          </summary>
          <p dir="rtl" lang="ar" className="mt-2 text-sm leading-loose text-slate-900">{t.text}</p>
        </details>
      ))}
    </>
  );
}

export function ReaderMapView({ start, isAr, onClose, onOpen }: { start: string; isAr: boolean; onClose: () => void; onOpen: (key: string) => void }) {
  const [trail, setTrail] = useState([start]);
  const key = trail[trail.length - 1];
  const [map, setMap] = useState<ReaderMap | null>(null);
  const [error, setError] = useState('');
  const [side, setSide] = useState<{ kind: string; item: MapItem; data?: { all: number; items: ReaderBook[]; tafsir: Tafsir[] } } | null>(null);
  const [lines, setLines] = useState<{ d: string; c: string; w: number }[]>([]);
  const room = useRef<HTMLDivElement>(null), close = useRef<HTMLButtonElement>(null);
  const Back = isAr ? ArrowRight : ArrowLeft;

  useEffect(() => {
    let live = true;
    setSide(null);
    setError('');
    reader.map(key).then((m) => live && setMap(m)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [key]);
  useEffect(() => {
    close.current?.focus();
    const f = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', f);
    return () => window.removeEventListener('keydown', f);
  }, [onClose]);

  // The lines follow the cards, wherever the browser put them.
  useLayoutEffect(() => {
    const el = room.current;
    if (!el || !map) return;
    const draw = () => {
      const o = el.getBoundingClientRect();
      const box = (n: Element) => { const r = n.getBoundingClientRect(); return { l: r.left - o.left, r: r.right - o.left, y: r.top - o.top + r.height / 2, x: r.left - o.left + r.width / 2 }; };
      const mid = box(el.querySelector('[data-mid]')!), out: { d: string; c: string; w: number }[] = [];
      const path = (a: { l: number; r: number; y: number; x: number }, b: typeof a) => {
        const right = b.x > a.x, x1 = right ? a.r : a.l, x2 = right ? b.l : b.r, m = (x1 + x2) / 2;
        return `M${x1} ${a.y}C${m} ${a.y} ${m} ${b.y} ${x2} ${b.y}`;
      };
      el.querySelectorAll('[data-branch]').forEach((b) => {
        const c = (b as HTMLElement).dataset.color!, head = box(b.querySelector('[data-head]')!);
        out.push({ d: path(mid, head), c, w: 3 });
        b.querySelectorAll('[data-leaf]').forEach((k) => out.push({ d: path(head, box(k)), c, w: 1.6 }));
      });
      setLines(out);
    };
    draw();
    const see = new ResizeObserver(draw);
    see.observe(el);
    const v = el.parentElement!;
    v.scrollTop = (el.offsetHeight - v.clientHeight) / 2;
    el.querySelector('[data-mid]')!.scrollIntoView({ block: 'center', inline: 'center' });
    return () => see.disconnect();
  }, [map]);

  const pick = async (kind: string, item: MapItem) => {
    if (item.key) { setTrail((t) => [...t, item.key!]); return; }
    if (!item.share || !map) return;
    setSide({ kind, item });
    try {
      const data = await reader.share(item.share[0], item.share[1], map.key);
      setSide((s) => (s?.item === item ? { ...s, data } : s));
    } catch (e) { setError((e as Error).message); }
  };

  // Each branch goes to the side that is shorter.
  const sides: ReaderMap['branches'][] = [[], []];
  const tall = [0, 0];
  for (const b of map?.branches || []) { const i = tall[1] < tall[0] ? 1 : 0; sides[i].push(b); tall[i] += b.items.length + 0.6; }

  const column = (list: ReaderMap['branches'], flip: boolean) => (
    <div className="flex flex-col justify-center gap-8">
      {list.map((b) => {
        const [ar, en, c] = BRANCH[b.kind] || [b.kind, b.kind, '#566377'];
        return (
          <div key={b.kind} data-branch data-color={c} className={`flex items-center gap-12 ${flip ? 'flex-row-reverse' : ''}`}>
            <div data-head className="w-36 shrink-0 text-center px-3 py-2 rounded-2xl bg-white border text-sm font-bold" style={{ borderColor: c, color: c }}>{isAr ? ar : en}</div>
            <div className="flex flex-col gap-2.5">
              {b.items.map((x, i) => {
                const more = x.n ? (isAr ? `في ${x.n} غيره` : `in ${x.n} more`) : '';
                const body = (<><span dir="auto" className="line-clamp-2">{x.name}</span>{(x.sub || more) && <span dir="auto" className="text-xs text-slate-600 line-clamp-1">{[x.sub, more].filter(Boolean).join(' · ')}</span>}</>);
                const cls = 'w-60 px-3 py-2 rounded-2xl bg-white border border-slate-200 border-s-4 text-sm text-slate-900 text-center leading-snug';
                return x.key || x.share
                  ? <button key={i} type="button" data-leaf className={`${cls} cursor-pointer hover:shadow-md`} style={{ borderInlineStartColor: c }} onClick={() => pick(b.kind, x)}>{body}</button>
                  : <div key={i} data-leaf className={cls} style={{ borderInlineStartColor: c }}>{body}</div>;
              })}
            </div>
          </div>
        );
      })}
    </div>
  );

  return (
    <div role="dialog" aria-modal="true" aria-label={isAr ? 'خريطة ذهنية' : 'Mind map'} dir={isAr ? 'rtl' : 'ltr'} className="fixed inset-0 z-[100] flex flex-col bg-slate-100">
      <div className="flex flex-wrap items-center gap-2 p-3">
        {trail.length > 1 && <button type="button" className={light} onClick={() => setTrail((t) => t.slice(0, -1))}><Back className="h-4 w-4" /> {isAr ? 'رجوع' : 'Back'}</button>}
        <button type="button" className={dark} onClick={() => onOpen(key)}><BookOpenText className="h-4 w-4" /> {isAr ? 'افتح هذا المخطوط' : 'Open this manuscript'}</button>
        <span className="flex-1" />
        <button type="button" ref={close} className={light} onClick={onClose}><X className="h-4 w-4" /> {isAr ? 'إغلاق' : 'Close'}</button>
      </div>
      {error && <p role="alert" className="px-4 text-sm text-red-700">{error}</p>}
      <div className="flex-1 overflow-auto">
        {!map && !error && <Loader2 className="h-8 w-8 animate-spin mx-auto mt-24 text-slate-700" />}
        {map && (
          <div ref={room} className="relative w-max mx-auto min-h-full flex items-center gap-16 px-8 py-10">
            <svg className="absolute inset-0 w-full h-full pointer-events-none opacity-60" fill="none" aria-hidden="true">{lines.map((l, i) => <path key={i} d={l.d} stroke={l.c} strokeWidth={l.w} />)}</svg>
            {column(sides[0], true)}
            <div data-mid className="relative w-64 shrink-0 p-4 rounded-3xl bg-slate-900 text-white text-center">
              <b dir="auto" className="block leading-snug">{map.title}</b>
              <span dir="auto" className="block mt-1 text-xs text-slate-300">{map.sub}</span>
            </div>
            {column(sides[1], false)}
          </div>
        )}
      </div>
      {side && (
        <aside className="absolute top-16 bottom-4 end-4 w-[min(360px,calc(100vw-2rem))] overflow-auto p-4 rounded-3xl bg-white shadow-2xl">
          <button type="button" className={`${light} px-3 py-1 text-xs`} onClick={() => setSide(null)}><X className="h-3.5 w-3.5" /> {isAr ? 'إغلاق' : 'Close'}</button>
          <p className="mt-3 text-xs text-slate-600">{BRANCH[side.kind]?.[isAr ? 0 : 1]}</p>
          <h3 dir="auto" className="font-black text-slate-900">{side.item.name}</h3>
          {side.item.page && <button type="button" className={`${light} mt-2 px-3 py-1 text-xs`} onClick={() => onOpen(side.item.page!)}>{isAr ? 'أره في الصفحة' : 'See it on the page'}</button>}
          {!side.data ? <Loader2 className="h-5 w-5 animate-spin mt-4 text-slate-700" /> : (
            <>
              <TafsirBox list={side.data.tafsir} isAr={isAr} />
              <p className="mt-3 text-xs text-slate-600">{side.data.all
                ? (isAr ? `مخطوطات أخرى مرتبطة به: ${side.data.all}` : `Other manuscripts tied to it: ${side.data.all}`)
                : (isAr ? 'لا يرتبط به مخطوط آخر هنا.' : 'No other manuscript here is tied to it.')}</p>
              {side.data.items.map((i) => (
                <button key={i.key} type="button" onClick={() => setTrail((t) => [...t, i.key])} className="block w-full mt-1.5 p-2.5 rounded-xl border border-slate-200 text-start cursor-pointer hover:bg-slate-50">
                  <span dir="auto" className="block text-sm font-bold text-slate-900 leading-snug">{i.title}</span>
                  <span dir="auto" className="block text-xs text-slate-600">{[i.call, i.author].filter(Boolean).join(' · ')}</span>
                </button>
              ))}
            </>
          )}
        </aside>
      )}
    </div>
  );
}
