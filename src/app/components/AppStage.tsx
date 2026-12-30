/**
 * The manuscript reader and the PDF library inside Moon: each fills the screen in its own design, as it was made, and Moon
 * adds only a way back. Both run on their owner's computer. Once opened, a program stays open behind Moon, so going back
 * and forth is immediate and nothing in it is lost.
 */
import { useEffect, useRef, useState } from 'react';
import { ExternalLink, FilePlus2, Loader2, RotateCw } from 'lucide-react';
import { keyFrom, reader, READER_URL } from '../utils/manuscriptReader';
import { LIBRARY_PAGE } from '../utils/pdfLibrary';
import { readerDraft } from '../../services/readerRecord';
import { dark, glass, light } from './CirculationDesk';
import '../../styles/app-stage.css';

export type StageApp = 'reader' | 'pdf-library';
type Draft = (record: any, title: string) => void;

const APPS: Record<StageApp, { url: string; probe: string; ar: string; en: string; awayAr: string; awayEn: string }> = {
  'reader': { url: READER_URL, probe: '/icon.png', ar: 'قارئ المخطوطات', en: 'Manuscript reader',
    awayAr: 'القارئ لا يعمل على هذا الحاسوب. افتح مجلده وانقر Moon.bat نقراً مزدوجاً.', awayEn: 'The reader is not running on this computer. Open its folder and double-click Moon.bat.' },
  'pdf-library': { url: LIBRARY_PAGE, probe: '/logo.png', ar: 'مكتبة الكتب', en: 'PDF library',
    awayAr: 'المكتبة لا تعمل على هذا الحاسوب. شغّلها ثم حاول ثانية.', awayEn: 'The library is not running on this computer. Start it and try again.' },
};

/** Does the program answer? Its answer cannot be read from another site, but it can be told from silence. */
async function answers(url: string, wait: number): Promise<boolean> {
  const stop = new AbortController();
  const t = setTimeout(() => stop.abort(), wait);
  try { await fetch(url, { mode: 'no-cors', cache: 'no-store', signal: stop.signal }); return true; } catch { return false; } finally { clearTimeout(t); }
}

/** Where Moon's logo stands on a program's screen: in the middle while it opens, then on the way back. */
export const stageLogo = (app: string) => document.querySelector<HTMLElement>(`[data-stage="${app}"].ready [data-glide], [data-stage="${app}"]:not(.ready) .moon-stage-cover img`);

export function AppStage({ app, shown, at, isAr, cataloger, url, onHome, onAt, onDraft }: {
  app: StageApp; shown: boolean; at?: string; isAr: boolean; cataloger?: string; url?: string; onHome: () => void; onAt?: (key: string) => void; onDraft?: Draft;
}) {
  const a = APPS[app], base = url || a.url;
  const [state, setState] = useState<'looking' | 'open' | 'ready' | 'away'>('looking');
  const [src, setSrc] = useState('');
  const [key, setKey] = useState(at || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const frame = useRef<HTMLIFrameElement>(null), keyRef = useRef(key), atRef = useRef(at);
  keyRef.current = key; atRef.current = at;
  const t = (ar: string, en: string) => (isAr ? ar : en);
  const home = new URL(base).origin;

  const look = async () => {
    setState('looking');
    // The first visit leaves time for the browser's question about the local network.
    if (!(await answers(base + a.probe, 20000))) { setState('away'); return; }
    setSrc(base + (atRef.current ? `/#${encodeURIComponent(atRef.current)}` : '/'));
    setState('open');
  };
  useEffect(() => { look(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // Another page asked for from Moon while the program is already open.
  useEffect(() => {
    if (shown && at && src && at !== keyRef.current) { setKey(at); setSrc(`${base}/#${encodeURIComponent(at)}`); }
  }, [shown, at]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const f = (e: MessageEvent) => {
      if (e.origin !== home || e.source !== frame.current?.contentWindow) return;
      const k = keyFrom(e.data);
      if (k === null || k === keyRef.current) return;
      keyRef.current = k;
      setKey(k); setError('');
      onAt?.(k);
    };
    window.addEventListener('message', f);
    return () => window.removeEventListener('message', f);
  }, [home, onAt]);

  const catalogue = async () => {
    setBusy(true); setError('');
    try { const r = await reader.record(key); onDraft!(readerDraft(r, cataloger), r.call || key); } catch (e) { setError((e as Error).message === 'away' ? t('توقف القارئ.', 'The reader stopped.') : (e as Error).message); }
    setBusy(false);
  };
  const pill = `${light} px-3.5 py-2 text-xs shadow-lg backdrop-blur-xl`;
  return (
    <section className={`moon-stage ${state === 'ready' ? 'ready' : ''}`} hidden={!shown} aria-label={t(a.ar, a.en)} dir={isAr ? 'rtl' : 'ltr'} data-stage={app}>
      {src && <iframe ref={frame} src={src} title={t(a.ar, a.en)} onLoad={() => setState('ready')} allow="fullscreen; clipboard-write; microphone; autoplay; local-network-access; loopback-network" />}
      <div className="moon-stage-cover" aria-live="polite">
        {state === 'away' ? (
          <div className="max-w-md mx-4 p-7 text-center" style={glass} role="alert">
            <img src={new URL('../../assets/black.png', import.meta.url).href} alt="Moon" className="h-20 mx-auto object-contain" />
            <h1 className="mt-3 text-lg font-black text-center text-slate-900">{t(a.ar, a.en)}</h1>
            <p className="mt-2 text-sm text-slate-700">{t(a.awayAr, a.awayEn)} {t('وإن سألك المتصفح عن الشبكة المحلية فاسمح له.', 'If the browser asks about the local network, allow it.')}</p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              <button type="button" className={dark} onClick={look}><RotateCw className="h-4 w-4" /> {t('حاول ثانية', 'Try again')}</button>
              <a className={light} href={base} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-4 w-4" /> {t('في صفحة وحده', 'In its own tab')}</a>
            </div>
          </div>
        ) : <img src={new URL('../../assets/black.png', import.meta.url).href} alt={t('يفتح…', 'Opening…')} />}
      </div>
      <div className="moon-stage-bar">
        <button type="button" className={pill} onClick={onHome}><img src={new URL('../../assets/black.png', import.meta.url).href} alt="" className="h-4 w-auto" data-glide /> {t('رجوع إلى مون', 'Back to Moon')}</button>
        {key && onDraft && state === 'ready' && <button type="button" className={pill} disabled={busy} onClick={catalogue}>{busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FilePlus2 className="h-3.5 w-3.5" />} {t('فهرِسها في مون', 'Catalogue it in Moon')}</button>}
        {/* Some browsers do not let a website show a program of this computer inside its page, and do not say so: this way always works. */}
        {state !== 'away' && src && <a className={pill} href={src} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-3.5 w-3.5" /> {t('في صفحة وحده', 'In its own tab')}</a>}
        {error && <span role="alert" className="self-center px-3 py-1.5 rounded-full bg-white text-xs font-bold text-red-700 shadow">{error}</span>}
      </div>
    </section>
  );
}
