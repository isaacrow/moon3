/**
 * mooon.site/man: the manuscript reader on its owner's rented machine, which is off most of the time. When it is on it fills
 * the screen in its own design; when it is off this page says so and the Super Admin turns it on with one press.
 */
import { useEffect, useRef, useState } from 'react';
import { ExternalLink, Loader2, Power, RotateCw } from 'lucide-react';
import { moonFetch } from '../utils/moonApi';
import { dark, glass, light } from './CirculationDesk';
import '../../styles/app-stage.css';

type State = 'looking' | 'on' | 'starting' | 'off' | 'unset' | 'denied' | 'busy' | 'failed';
type Answer = { state?: State; link?: string; canStart?: boolean; error?: string };
const LOGO = new URL('../../assets/black.png', import.meta.url).href;

const WORDS: Record<Exclude<State, 'on'>, [string, string]> = {
  looking: ['نرى إن كان القارئ يعمل…', 'Checking whether the reader is on…'],
  starting: ['القارئ يستيقظ. يستغرق ذلك دقيقة إلى ثلاث، ثم يفتح هنا وحده.', 'The reader is waking up. This takes one to three minutes, then it opens here by itself.'],
  off: ['القارئ مطفأ الآن. يطفئ نفسه بعد ساعة بلا استخدام.', 'The reader is off. It turns itself off after an hour without use.'],
  unset: ['لم يُربط القارئ بهذا الموقع بعد.', 'The reader is not connected to this site yet.'],
  denied: ['هذه الصفحة لمن أُذن له برؤية المخطوطات.', 'This page is for accounts that may see the manuscripts.'],
  busy: ['بطاقة الرسوم مشغولة عند Runpod الآن. حاول بعد قليل.', 'Runpod has no free graphics card for the reader right now. Try again in a little while.'],
  failed: ['لم يصل الجواب. حاول ثانية.', 'No answer came. Try again.'],
};

export function OnlineReader({ isAr, shown, onHome }: { isAr: boolean; shown: boolean; onHome: () => void }) {
  const [state, setState] = useState<State>('looking');
  const [link, setLink] = useState('');
  const [canStart, setCanStart] = useState(false);
  const [ready, setReady] = useState(false);
  const live = useRef(true);
  const t = (ar: string, en: string) => (isAr ? ar : en);

  const ask = async (start = false) => {
    setState(start ? 'starting' : 'looking');
    let r: { ok: boolean; status: number; data: Answer };
    try { r = await moonFetch<Answer>(`/online-reader${start ? '/start' : ''}`, start ? { method: 'POST', body: {} } : {}); } catch { r = { ok: false, status: 0, data: {} }; }
    if (!live.current) return;
    if (!r.ok) { setState(r.status === 403 ? 'denied' : r.data?.error === 'busy' ? 'busy' : 'failed'); return; }
    setCanStart(!!r.data.canStart); setLink(r.data.link || ''); setReady(false); setState(r.data.state || 'failed');
  };
  useEffect(() => { live.current = true; ask(); return () => { live.current = false; }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (state !== 'starting' || !shown) return;
    const again = setInterval(async () => {
      const r = await moonFetch<Answer>('/online-reader').catch(() => null);
      if (!live.current || !r?.ok || r.data.state === 'starting') return;
      setLink(r.data.link || ''); setState(r.data.state || 'failed');
    }, 6000);
    return () => clearInterval(again);
  }, [state, shown]);

  const waiting = state === 'looking' || state === 'starting';
  return (
    <section className={`moon-stage ${ready ? 'ready' : ''}`} hidden={!shown} aria-label={t('قارئ المخطوطات', 'Manuscript reader')} dir={isAr ? 'rtl' : 'ltr'} data-stage="man">
      {state === 'on' && link && <iframe src={link} title={t('قارئ المخطوطات', 'Manuscript reader')} onLoad={() => setReady(true)} allow="fullscreen; clipboard-write; microphone; autoplay" />}
      <div className="moon-stage-cover">
        {state === 'on' ? <img src={LOGO} alt={t('يفتح…', 'Opening…')} /> : (
          <div className="max-w-md mx-4 p-7 text-center" style={glass} role="status">
            <img src={LOGO} alt="Moon" className="h-20 mx-auto object-contain" />
            <h1 className="mt-3 text-lg font-black text-center text-slate-900">{t('قارئ المخطوطات', 'Manuscript reader')}</h1>
            <p className="mt-2 text-sm text-slate-700">{waiting && <Loader2 className="inline h-4 w-4 animate-spin me-1.5" />}{t(...WORDS[state])}</p>
            {!waiting && state !== 'denied' && state !== 'unset' && (
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                {canStart && state !== 'failed' && <button type="button" className={dark} onClick={() => ask(true)}><Power className="h-4 w-4" /> {t('شغّل القارئ', 'Turn the reader on')}</button>}
                <button type="button" className={canStart && state !== 'failed' ? light : dark} onClick={() => ask()}><RotateCw className="h-4 w-4" /> {t('انظر ثانية', 'Look again')}</button>
              </div>
            )}
          </div>
        )}
      </div>
      <div className="moon-stage-bar">
        <button type="button" className={`${light} px-3.5 py-2 text-xs shadow-lg backdrop-blur-xl`} onClick={onHome}><img src={LOGO} alt="" className="h-4 w-auto" data-glide /> {t('رجوع إلى مون', 'Back to Moon')}</button>
        {ready && <a className={`${light} px-3.5 py-2 text-xs shadow-lg backdrop-blur-xl`} href={link} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-3.5 w-3.5" /> {t('في صفحة وحده', 'In its own tab')}</a>}
      </div>
    </section>
  );
}
