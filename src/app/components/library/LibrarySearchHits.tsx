/** Under Moon's own search: the same words in the books of the PDF library, and the page they stand on. Nothing is shown where there is no library. */
import React, { useEffect, useRef, useState } from 'react';
import { BookOpen, FilePlus2, Loader2, X } from 'lucide-react';
import { library, useLibrary, type LibraryPageView, type Passage } from '../../utils/pdfLibrary';
import { libraryDraft } from '../../../services/libraryRecord';
import { dark, light } from '../CirculationDesk';

export function LibrarySearchHits({ query, isAr, onDraft }: { query: string; isAr: boolean; onDraft?: (record: any, title: string) => void }) {
  const { here } = useLibrary();
  const [hits, setHits] = useState<Passage[]>([]);
  const [open, setOpen] = useState<Passage | null>(null);
  const q = query.trim();
  useEffect(() => {
    setHits([]);
    if (!here || q.length < 3) return;
    const stop = new AbortController();
    const wait = setTimeout(() => { library.find(q, stop.signal).then((L) => setHits(L.filter((h) => h.exact))).catch(() => {}); }, 700);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [q, here]);
  if (!hits.length) return null;
  return (
    <section className="glass-card p-5" dir={isAr ? 'rtl' : 'ltr'}>
      <h2 className="flex items-center gap-2 font-black text-slate-900"><BookOpen className="h-5 w-5" /> {isAr ? 'في كتب المكتبة' : 'In the library’s books'}</h2>
      <ul className="mt-3 grid gap-2 md:grid-cols-2">{hits.slice(0, 6).map((h, i) => (
        <li key={i}><button type="button" onClick={() => setOpen(h)} className="w-full h-full p-2.5 rounded-xl bg-white/70 hover:bg-white text-start cursor-pointer">
          <span dir="auto" className="block text-sm leading-loose text-slate-900 line-clamp-2">{h.text}</span>
          <span className="mt-1 block text-xs text-slate-700"><bdi>{h.title}</bdi>{isAr ? `، صفحة ${h.page.toLocaleString('ar-EG')}` : `, page ${h.page}`}</span>
        </button></li>
      ))}</ul>
      {open && <PagePeek p={open} isAr={isAr} onClose={() => setOpen(null)} onDraft={onDraft} />}
    </section>
  );
}

/** One page of a book over the search, with the passage marked. */
function PagePeek({ p, isAr, onClose, onDraft }: { p: Passage; isAr: boolean; onClose: () => void; onDraft?: (record: any, title: string) => void }) {
  const box = useRef<HTMLDialogElement>(null);
  const [view, setView] = useState<LibraryPageView | null>(null);
  const [error, setError] = useState('');
  const t = (ar: string, en: string) => (isAr ? ar : en);
  useEffect(() => {
    box.current?.showModal();
    const stop = new AbortController();
    library.page(p, stop.signal).then(setView).catch((e) => { if (e.name !== 'AbortError') setError(e.message === 'away' ? t('توقفت المكتبة.', 'The library stopped.') : e.message); });
    return () => stop.abort();
  }, [p]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <dialog ref={box} onClose={onClose} onClick={(e) => { if (e.target === box.current) box.current?.close(); }} aria-label={p.title}
      className="m-auto w-[min(1100px,94vw)] max-h-[92vh] overflow-auto rounded-3xl p-5 bg-white text-slate-900 backdrop:bg-slate-900/50 backdrop:backdrop-blur-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h3 dir="auto" className="min-w-0 flex-1 basis-60 font-black leading-snug">{p.title} <span className="text-sm font-normal text-slate-700">{t(`صفحة ${p.page.toLocaleString('ar-EG')}`, `page ${p.page}`)}</span></h3>
        {onDraft && view && <button type="button" className={`${dark} px-3 py-1.5 text-xs`} onClick={() => onDraft(libraryDraft(view), view.title)}><FilePlus2 className="h-3.5 w-3.5" /> {t('فهرِس هذا الكتاب', 'Catalogue this book')}</button>}
        <button type="button" className={`${light} px-3 py-1.5 text-xs`} onClick={() => box.current?.close()} aria-label={t('إغلاق', 'Close')}><X className="h-4 w-4" /></button>
      </div>
      {error ? <p role="alert" className="p-8 text-center text-sm font-bold text-red-700">{error}</p> : !view ? <p className="p-16 grid place-items-center"><Loader2 className="h-6 w-6 animate-spin" aria-label={t('تُفتح الصفحة', 'Opening the page')} /></p> : (
        <div className="mt-4 grid gap-4 lg:grid-cols-[3fr_2fr]">
          <img src={view.image} alt={t('صورة الصفحة', 'Picture of the page')} className="w-full rounded-2xl border border-slate-200" />
          <div dir="auto" className="text-[15px] leading-loose">{view.lines.map((l, i) => <p key={i} dir="auto" className={p.start != null && p.end != null && l.n >= p.start && l.n <= p.end ? 'bg-amber-200/70 rounded px-1' : ''}>{l.text}</p>)}</div>
        </div>
      )}
    </dialog>
  );
}
