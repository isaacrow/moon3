/** The reader's smaller places in Moon: words on pages under a search, and the pages of the record or manuscript that is open. */
import React, { useEffect, useRef, useState } from 'react';
import { BookOpenText, Check, Loader2, Plus, ScanText, Sparkles } from 'lucide-react';
import { reader, thumbUrl, useReader, type About, type ReaderBook, type ReaderHit, type ReaderPage } from '../../utils/manuscriptReader';
import { readerOffers, withOffer, type Offer } from '../../../services/readerRecord';
import { dark, light } from '../CirculationDesk';

/** Moon's own address of a reader page; other screens open it in a new tab, so nothing unsaved is lost. */
export function moonPageUrl(key: string): string {
  const u = new URL('../reader/', window.location.href);
  if (key) u.searchParams.set('ms', key);
  return u.href;
}
const openPage = (key: string) => window.open(moonPageUrl(key), '_blank', 'noopener');

function Hit({ hit, onOpen }: { hit: ReaderHit; onOpen: (key: string) => void }) {
  return (
    <button type="button" onClick={() => onOpen(hit.key)} className="w-full p-2.5 rounded-xl bg-white/70 hover:bg-white text-start cursor-pointer">
      <span dir="rtl" lang="ar" className="text-sm leading-loose text-slate-900 line-clamp-2">{hit.text}</span>
      <span dir="auto" className="text-xs text-slate-700 line-clamp-1">{[hit.title, hit.call].filter(Boolean).join(' · ')}</span>
    </button>
  );
}

/** Under Moon's own search: the same words on the manuscript pages. Nothing is shown where there is no reader. */
export function ReaderSearchHits({ query, isAr }: { query: string; isAr: boolean }) {
  const { here } = useReader();
  const [hits, setHits] = useState<{ pages: number; lines: ReaderHit[] } | null>(null);
  const q = query.trim();
  useEffect(() => {
    setHits(null);
    if (!here || q.length < 3) return;
    const stop = new AbortController();
    const wait = setTimeout(() => { reader.search(q, 1, stop.signal).then(setHits).catch(() => {}); }, 450);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [q, here]);
  if (!hits?.lines.length) return null;
  return (
    <section className="glass-card p-5" dir={isAr ? 'rtl' : 'ltr'}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="flex items-center gap-2 font-black text-slate-900"><ScanText className="h-5 w-5" /> {isAr ? 'في صفحات المخطوطات' : 'On the manuscript pages'}</h2>
        <span className="text-sm text-slate-700">{isAr ? `${hits.pages.toLocaleString('ar-EG')} صفحة` : `${hits.pages.toLocaleString('en-GB')} pages`}</span>
      </div>
      <ul className="mt-3 grid gap-2 md:grid-cols-2">{hits.lines.slice(0, 6).map((h, i) => <li key={i}><Hit hit={h} onOpen={openPage} /></li>)}</ul>
    </section>
  );
}

/** The pages the reader has of a manuscript in Moon's catalogue. */
export function ReaderPagesOf({ call, title, isAr }: { call?: string; title?: string; isAr: boolean }) {
  const { here } = useReader();
  const [got, setGot] = useState<{ how: string; total: number; pages: ReaderBook[] } | null>(null);
  useEffect(() => {
    setGot(null);
    if (!here || !(call || title)) return;
    const stop = new AbortController();
    reader.match({ call, title }, stop.signal).then(setGot).catch(() => {});
    return () => stop.abort();
  }, [here, call, title]);
  if (!got?.total) return null;
  return (
    <div className="mb-3 p-3 rounded-2xl bg-white/70 border border-slate-200">
      <p className="text-xs font-bold text-slate-800">{got.how === 'number' ? (isAr ? 'صور هذا المخطوط في القارئ' : 'Photos of this manuscript in the reader') : (isAr ? 'نسخ في القارئ بالعنوان نفسه' : 'Copies in the reader with the same title')} ({got.total})</p>
      <div className="mt-2 flex gap-2 overflow-x-auto">
        {got.pages.map((p) => (
          <button key={p.key} type="button" onClick={() => openPage(p.key)} className="shrink-0 w-24 text-start cursor-pointer" aria-label={`${p.title} ${p.call}`}>
            <img src={thumbUrl(p.key)} alt="" loading="lazy" className="w-24 h-20 object-cover rounded-lg bg-slate-200" />
            <span className="block text-xs text-slate-700 truncate" dir="auto">{p.call}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** In the editor: the photo of the open record, and what the reader found on it, added to the record one press at a time. */
export function RecordPagesPanel({ work, link, call, title, language, onChange, onLink }: {
  work: any; link: string; call: string; title: string; language: string; onChange: (work: any) => void; onLink: (key: string, call: string) => void;
}) {
  const ar = language === 'ar';
  const t = (a: string, e: string) => (ar ? a : e);
  const { here } = useReader();
  const [choices, setChoices] = useState<ReaderBook[]>([]);
  const [page, setPage] = useState<ReaderPage | null>(null);
  const [about, setAbout] = useState<About | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [added, setAdded] = useState(0);
  const workRef = useRef(work);
  workRef.current = work;

  useEffect(() => {
    if (!here || link || !(call || title)) { setChoices([]); return; }
    const stop = new AbortController();
    const wait = setTimeout(() => { reader.match({ call, title }, stop.signal).then((m) => setChoices(m.pages)).catch(() => {}); }, 700);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [here, link, call, title]);
  if (!here || (!link && !choices.length)) return null;

  const look = async (k: string) => {
    setBusy('page');
    setError('');
    try { setPage(await reader.page(k)); } catch (e) { setError((e as Error).message); }
    setBusy('');
  };
  const summary = async () => {
    setBusy('about');
    setError('');
    try { setAbout(await reader.about(page!.key, ar ? 'ar' : 'en')); } catch (e) { setError((e as Error).message); }
    setBusy('');
  };
  const add = (o: Offer) => { onChange(withOffer(workRef.current, o)); setAdded((n) => n + 1); };
  const offers = page ? readerOffers(work, page.lines, page.facts, about) : [];
  const KIND = { summary: t('خلاصة', 'Summary'), incipit: t('أول النص', 'Opening words'), person: t('شخص مذكور', 'Person named'), topic: t('موضوع', 'Topic') };
  const box: React.CSSProperties = { borderRadius: 16, background: 'rgba(255,255,255,0.08)', border: '1px solid rgba(255,255,255,0.25)' };
  return (
    <div className="p-3 space-y-3" style={box} dir={ar ? 'rtl' : 'ltr'}>
      <div className="flex items-center gap-2 text-sm font-bold text-white"><BookOpenText className="h-4 w-4" /> {t('من صور المخطوط', 'From the manuscript photos')}</div>
      {!link ? (
        <>
          <p className="text-xs text-white/80">{t('عند القارئ صور قد تكون لهذا المخطوط. اختر الصحيحة.', 'The reader has photos that may be of this manuscript. Choose the right one.')}</p>
          <div className="flex gap-2 overflow-x-auto">{choices.map((c) => (
            <button key={c.key} type="button" onClick={() => { onLink(c.key, c.call); look(c.key); }} className="shrink-0 w-24 text-start cursor-pointer"><img src={thumbUrl(c.key)} alt="" className="w-24 h-20 object-cover rounded-lg" /><span className="block text-xs text-white truncate" dir="auto">{c.call}</span></button>
          ))}</div>
        </>
      ) : (
        <div className="flex gap-3">
          <button type="button" onClick={() => openPage(link)} className="shrink-0 cursor-pointer" aria-label={t('افتح الصفحة', 'Open the page')}><img src={thumbUrl(link)} alt="" className="w-28 h-24 object-cover rounded-xl" /></button>
          <div className="min-w-0 flex flex-col items-start gap-2">
            {!page && <button type="button" className={`${light} px-3 py-1.5 text-xs`} disabled={!!busy} onClick={() => look(link)}>{busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ScanText className="h-3.5 w-3.5" />} {t('ماذا وجد القارئ؟', 'What did the reader find?')}</button>}
            {page && !about && <button type="button" className={`${light} px-3 py-1.5 text-xs`} disabled={!!busy} onClick={summary}>{busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />} {t('اقترح خلاصة', 'Suggest a summary')}</button>}
            <button type="button" className={`${dark} px-3 py-1.5 text-xs`} onClick={() => openPage(link)}>{t('افتح الصفحة والمؤشر الذكي', 'Open the page and its guide')}</button>
          </div>
        </div>
      )}
      {error && <p role="alert" className="text-xs text-white">{error}</p>}
      {page && !offers.length && <p className="flex items-center gap-1.5 text-xs text-white/80"><Check className="h-3.5 w-3.5" /> {added ? t('أُضيف كل ما وُجد.', 'Everything found has been added.') : t('لم يجد القارئ ما يضيفه.', 'The reader found nothing to add.')}</p>}
      {offers.map((o) => (
        <div key={o.id} className="flex items-start gap-2 p-2 rounded-xl bg-white/10">
          <div className="min-w-0 flex-1"><span className="block text-xs text-white/75">{KIND[o.kind]}</span><span dir="auto" className="block text-sm leading-relaxed text-white">{o.label}</span></div>
          <button type="button" className={`${light} px-3 py-1.5 text-xs shrink-0`} onClick={() => add(o)}><Plus className="h-3.5 w-3.5" /> {t('أضف', 'Add')}</button>
        </div>
      ))}
    </div>
  );
}
