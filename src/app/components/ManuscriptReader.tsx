/**
 * The manuscript reader inside Moon: reads pages, searches them, answers from them and writes new ones. It runs on the
 * reader's own computer (manuscript-reader/ in this repository, started by Moon.bat), so nothing of the collection is
 * on this website. Moon looks for it on this computer only when asked: browsers ask permission for that.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Loader2, MonitorDown, Play } from 'lucide-react';
import { READER_URL, readerIsHere } from '../utils/manuscriptReader';
import { glass, dark, light } from './CirculationDesk';

const KEY = 'moon_reader_here';

export function ManuscriptReader({ isAr }: { isAr: boolean }) {
  const [state, setState] = useState<'ask' | 'looking' | 'here' | 'away'>('ask');
  const look = useCallback(async () => {
    setState('looking');
    const here = await readerIsHere(fetch, 20000); // the browser's permission question counts in this time
    try { if (here) localStorage.setItem(KEY, '1'); else localStorage.removeItem(KEY); } catch { /* private window */ }
    setState(here ? 'here' : 'away');
  }, []);
  useEffect(() => {
    try { if (localStorage.getItem(KEY) === '1') look(); } catch { /* private window */ }
  }, [look]);

  if (state === 'here') {
    return (
      <div className="relative w-full h-[calc(100vh-145px)] min-h-[680px] rounded-2xl overflow-hidden border border-white/60 shadow-xl bg-white">
        <iframe
          src={READER_URL}
          title={isAr ? 'قارئ المخطوطات' : 'Manuscript reader'}
          className="w-full h-full border-0"
          allow="fullscreen; clipboard-write; microphone; autoplay; local-network-access; loopback-network"
        />
      </div>
    );
  }
  return (
    <section className="max-w-2xl mx-auto p-6 sm:p-8 text-center" style={glass} aria-live="polite">
      <img src={new URL('../../assets/black.png', import.meta.url).href} alt="Moon" className="h-24 mx-auto object-contain" />
      <h2 className="text-xl font-black text-slate-900 mt-2">{isAr ? 'قارئ المخطوطات' : 'Manuscript reader'}</h2>
      <p className="text-sm text-slate-700 mt-2">
        {isAr
          ? 'يقرأ صور المخطوطات ويبحث في كلماتها ويجيب من نصوصها ويصنع صفحات جديدة بخط نسّاخها. يعمل على حاسوبك، فتبقى صورك عندك.'
          : 'Reads photos of manuscripts, searches the words in them, answers from them, and makes new pages in their scribes\' hands. It runs on your own computer, so your pictures stay with you.'}
      </p>
      {state === 'away' && (
        <p className="text-sm font-bold text-slate-900 mt-4" role="alert">
          {isAr
            ? 'لم نجد القارئ يعمل على هذا الحاسوب. افتح مجلده وانقر Moon.bat نقراً مزدوجاً، ثم حاول ثانية. وإن سألك المتصفح عن الوصول إلى الشبكة المحلية فاسمح به.'
            : 'The reader is not running on this computer. Open its folder and double-click Moon.bat, then try again. If the browser asks about the local network, allow it.'}
        </p>
      )}
      <div className="flex flex-wrap justify-center gap-2 mt-5">
        <button type="button" onClick={look} disabled={state === 'looking'} className={`${dark} px-4 py-2 text-sm`}>
          {state === 'looking' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
          {state === 'looking' ? (isAr ? 'نبحث عنه…' : 'Looking for it…') : state === 'away' ? (isAr ? 'حاول ثانية' : 'Try again') : (isAr ? 'افتح القارئ' : 'Open the reader')}
        </button>
        <a href={READER_URL} target="_blank" rel="noopener noreferrer" className={`${light} px-4 py-2 text-sm`}>
          <ExternalLink className="h-4 w-4" /> {isAr ? 'في صفحة وحده' : 'In its own tab'}
        </a>
        <a href="https://github.com/isaacrow/moon3/tree/main/manuscript-reader" target="_blank" rel="noopener noreferrer" className={`${light} px-4 py-2 text-sm`}>
          <MonitorDown className="h-4 w-4" /> {isAr ? 'كيف أثبّته' : 'How to install it'}
        </a>
      </div>
    </section>
  );
}
