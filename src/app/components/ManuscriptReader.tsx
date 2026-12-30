/**
 * The manuscript reader inside Moon: reads pages, searches them, answers from them and writes new ones. It runs on the
 * reader's own computer (manuscript-reader/ in this repository, started by Moon.bat), so nothing of the collection is
 * on this website. Moon looks for it on this computer only when asked: browsers ask permission for that.
 */
import React, { useState } from 'react';
import { ExternalLink, Loader2, MonitorDown, Play } from 'lucide-react';
import { READER_URL, useReader } from '../utils/manuscriptReader';
import { ReaderRoom } from './reader/ReaderRoom';
import { glass, dark, light } from './CirculationDesk';

export function ManuscriptReader({ isAr, cataloger, onDraft }: { isAr: boolean; cataloger?: string; onDraft: (record: any, title: string) => void }) {
  const { state, look } = useReader();
  // The reader's own page keeps the tools Moon has no screen for yet: teaching, books, seals, writing new pages, voices.
  const [whole, setWhole] = useState(false);

  if (state === 'here') {
    const tab = (on: boolean) => `${on ? dark : light} px-3 py-1.5 text-xs`;
    return (
      <>
        <div className="flex flex-wrap gap-1.5 mb-3">
          <button type="button" className={tab(!whole)} aria-pressed={!whole} onClick={() => setWhole(false)}>{isAr ? 'المخطوطات والتحليل' : 'Manuscripts and analysis'}</button>
          <button type="button" className={tab(whole)} aria-pressed={whole} onClick={() => setWhole(true)}>{isAr ? 'كل أدوات القارئ' : 'All the reader’s tools'}</button>
        </div>
        {whole ? (
          <div className="relative w-full h-[calc(100vh-190px)] min-h-[640px] rounded-2xl overflow-hidden border border-white/60 shadow-xl bg-white">
            <iframe src={READER_URL} title={isAr ? 'قارئ المخطوطات' : 'Manuscript reader'} className="w-full h-full border-0"
              allow="fullscreen; clipboard-write; microphone; autoplay; local-network-access; loopback-network" />
          </div>
        ) : <ReaderRoom isAr={isAr} cataloger={cataloger} onDraft={onDraft} />}
      </>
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
      {state === 'old' && (
        <p className="text-sm font-bold text-slate-900 mt-4" role="alert">
          {isAr
            ? 'القارئ يعمل على هذا الحاسوب، لكنه أقدم من مون. أغلقه وشغّل Moon.bat من جديد، وإن بقيت هذه الرسالة فحدّث مجلده. ويمكنك فتحه في صفحة وحده إلى ذلك الحين.'
            : 'The reader is running on this computer, but it is older than Moon. Close it and start Moon.bat again; if this message stays, update its folder. Until then you can open it in its own tab.'}
        </p>
      )}
      <div className="flex flex-wrap justify-center gap-2 mt-5">
        <button type="button" onClick={() => look()} disabled={state === 'looking'} className={`${dark} px-4 py-2 text-sm`}>
          {state === 'looking' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
          {state === 'looking' ? (isAr ? 'نبحث عنه…' : 'Looking for it…') : state === 'away' || state === 'old' ? (isAr ? 'حاول ثانية' : 'Try again') : (isAr ? 'افتح القارئ' : 'Open the reader')}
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
