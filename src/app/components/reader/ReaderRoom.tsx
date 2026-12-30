/**
 * The manuscript reader as Moon's own screen: search the collection and the words on its pages, open a page with its
 * photo, its text and its analysis, walk its mind map, and turn it into a Moon record.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Download, FilePlus2, ImagePlus, Loader2, Network, Search, Sparkles } from 'lucide-react';
import { imageUrl, reader, READER_URL, readerPageUrl, thumbUrl, type About, type ReaderBook, type ReaderHit, type ReaderPage } from '../../utils/manuscriptReader';
import { readerDraft } from '../../../services/readerRecord';
import { dark, glass, input, light } from '../CirculationDesk';
import { PhotoView, type PhotoHandle } from './PhotoView';
import { ReaderMapView, TafsirBox } from './ReaderMapView';

type Say = (ar: string, en: string) => string;
const urlPage = () => new URLSearchParams(window.location.search).get('ms') || '';
/** The open page stays in the address, so a refresh, Back and a sent link open it again. */
function putPage(key: string) {
  const u = new URL(window.location.href);
  u.searchParams.set('tab', 'reader');
  if (key) u.searchParams.set('ms', key); else u.searchParams.delete('ms');
  window.history.pushState(null, '', u.pathname + u.search);
}

export function ReaderRoom({ isAr, cataloger, onDraft }: { isAr: boolean; cataloger?: string; onDraft: (record: any, title: string) => void }) {
  const t: Say = (ar, en) => (isAr ? ar : en);
  const [key, setKey] = useState(urlPage);
  const [map, setMap] = useState('');
  const [q, setQ] = useState(() => new URLSearchParams(window.location.search).get('words') || '');
  const [found, setFound] = useState<{ total: number; pages: number; books: ReaderBook[]; lines: ReaderHit[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [photo, setPhoto] = useState('');
  const file = useRef<HTMLInputElement>(null), alive = useRef(true);
  const n = (v: number) => v.toLocaleString(isAr ? 'ar-EG' : 'en-GB');

  const open = useCallback((k: string) => { setMap(''); setKey(k); putPage(k); window.scrollTo({ top: 0 }); }, []);
  useEffect(() => {
    alive.current = true;
    const f = () => setKey(urlPage());
    window.addEventListener('popstate', f);
    return () => { alive.current = false; window.removeEventListener('popstate', f); };
  }, []);
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      setBusy(true);
      setError('');
      reader.search(q.trim(), 48, stop.signal).then(setFound).catch((e) => { if (e.name !== 'AbortError') setError(e.message === 'away' ? t('توقف القارئ. شغّله ثم حاول ثانية.', 'The reader stopped. Start it and try again.') : e.message); })
        .finally(() => { if (!stop.signal.aborted) setBusy(false); });
    }, q ? 350 : 0);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  const readPhoto = async (f?: File) => {
    if (!f) return;
    setError('');
    setPhoto(t('جارٍ إرسال الصورة إلى القارئ…', 'Sending the photo to the reader…'));
    try {
      const id = await reader.photo(f);
      for (let i = 0; i < 400 && alive.current; i++) {
        const j = await reader.job(id);
        if (j.first) { setPhoto(''); open(j.first); return; }
        if (j.error || j.state === 'gone' || j.state === 'failed') throw new Error(j.error || t('لم تُقرأ الصورة.', 'The photo could not be read.'));
        setPhoto(t('القارئ يقرأ الصفحة…', 'The reader is reading the page…'));
        await new Promise((ok) => setTimeout(ok, 1200));
      }
    } catch (e) { setError((e as Error).message); }
    setPhoto('');
  };

  return (
    <>
      {map && <ReaderMapView start={map} isAr={isAr} onClose={() => setMap('')} onOpen={open} />}
      {key ? (
        <PageRoom key={key} id={key} isAr={isAr} t={t} cataloger={cataloger} onBack={() => open('')} onOpen={open} onMap={() => setMap(key)} onDraft={onDraft} />
      ) : (
        <>
          <section className="p-4 mb-4" style={glass}>
            <div className="flex flex-wrap gap-2">
              <div className="relative flex-1 min-w-56">
                <Search className="h-4 w-4 absolute top-1/2 -translate-y-1/2 start-3 text-slate-500" />
                <input className={`${input} ps-9 h-11`} dir="auto" type="search" value={q} onChange={(e) => setQ(e.target.value)}
                  aria-label={t('ابحث في المخطوطات المقروءة', 'Search the manuscripts read')} placeholder={t('العنوان أو المؤلف أو أي كلمة مكتوبة في الصفحات', 'Title, author, or any word written on the pages')} />
              </div>
              <button type="button" className={light} onClick={() => file.current?.click()} disabled={!!photo}><ImagePlus className="h-4 w-4" /> {t('اقرأ صورة', 'Read a photo')}</button>
              <input ref={file} type="file" hidden accept="image/*,application/pdf" onChange={(e) => { readPhoto(e.target.files?.[0]); e.target.value = ''; }} />
            </div>
            <p className="mt-2 text-xs text-slate-700" role="status">
              {photo || (found ? (q.trim()
                ? t(`${n(found.total)} مخطوط بهذا الاسم، والكلمات في ${n(found.pages)} صفحة`, `${n(found.total)} manuscripts by that name; the words are on ${n(found.pages)} pages`)
                : t(`${n(found.total)} مخطوط`, `${n(found.total)} manuscripts`)) : ' ')}
              {busy && <Loader2 className="inline h-3.5 w-3.5 animate-spin ms-2" />}
            </p>
            {error && <p role="alert" className="mt-1 text-sm text-red-700">{error}</p>}
          </section>
          {!!found?.lines.length && q.trim() && (
            <section className="p-3 mb-4" style={glass}>
              <h2 className="px-1 font-black text-slate-900 text-sm">{t('كلمات في الصفحات', 'Words on the pages')}</h2>
              <ul className="mt-2 grid gap-2 md:grid-cols-2">
                {found.lines.slice(0, 12).map((l, i) => <li key={i}><Hit hit={l} onOpen={open} /></li>)}
              </ul>
            </section>
          )}
          <ul className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
            {(found?.books || []).map((b) => (
              <li key={b.key}>
                <button type="button" onClick={() => open(b.key)} className="w-full h-full p-2 flex flex-col justify-start text-start cursor-pointer hover:-translate-y-0.5 transition-transform" style={glass}>
                  <img src={thumbUrl(b.key)} loading="lazy" alt="" className="w-full aspect-[4/3] object-cover rounded-xl bg-slate-200" />
                  <span dir="auto" className="mt-2 text-sm font-bold leading-snug text-slate-900 line-clamp-2">{b.title || b.call}</span>
                  <span dir="auto" className="text-xs text-slate-700 line-clamp-1">{[b.call, b.author].filter(Boolean).join(' · ')}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

export function Hit({ hit, onOpen }: { hit: ReaderHit; onOpen: (key: string) => void }) {
  return (
    <button type="button" onClick={() => onOpen(hit.key)} className="w-full p-2.5 rounded-xl bg-white/70 hover:bg-white text-start cursor-pointer">
      <span dir="rtl" lang="ar" className="text-sm leading-loose text-slate-900 line-clamp-2">{hit.text}</span>
      <span dir="auto" className="text-xs text-slate-700 line-clamp-1">{[hit.title, hit.call].filter(Boolean).join(' · ')}</span>
    </button>
  );
}



function PageRoom({ id, isAr, t, cataloger, onBack, onOpen, onMap, onDraft }: { id: string; isAr: boolean; t: Say; cataloger?: string; onBack: () => void; onOpen: (k: string) => void; onMap: () => void; onDraft: (record: any, title: string) => void }) {
  const [page, setPage] = useState<ReaderPage | null>(null);
  const [about, setAbout] = useState<About | null>(null);
  const [aboutState, setAboutState] = useState<'off' | 'wait' | 'done'>('off');
  const [tab, setTab] = useState<'text' | 'analysis' | 'data'>('text');
  const [active, setActive] = useState<number[]>([]);
  const [error, setError] = useState('');
  const [making, setMaking] = useState(false);
  const view = useRef<PhotoHandle>(null);
  const Back = isAr ? ArrowRight : ArrowLeft;

  useEffect(() => {
    const stop = new AbortController();
    reader.page(id, stop.signal).then(setPage).catch((e) => { if (e.name !== 'AbortError') setError(e.message === 'away' ? t('توقف القارئ. شغّله ثم حاول ثانية.', 'The reader stopped. Start it and try again.') : e.message); });
    return () => stop.abort();
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = (lines: number[]) => { setActive(lines); view.current?.show(lines); };
  const summarise = () => {
    setTab('analysis');
    if (aboutState !== 'off') return;
    setAboutState('wait');
    reader.about(id, isAr ? 'ar' : 'en').then((a) => { setAbout(a); setAboutState('done'); }).catch((e) => { setError(e.message); setAboutState('off'); });
  };
  const make = async () => {
    setMaking(true);
    setError('');
    try { onDraft(readerDraft(await reader.record(id), cataloger), page?.title || page?.call || id); }
    catch (e) { setError((e as Error).message); setMaking(false); }
  };

  const where = (lines: number[]) => (lines.length ? <button type="button" className="mt-1 text-xs font-bold text-sky-800 underline cursor-pointer" onClick={() => go(lines)}>{t('أره في الصفحة', 'Show it on the page')}</button> : null);
  const card = 'p-3 rounded-2xl bg-white/75 border border-white';
  const f = page?.facts;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <div className="h-[62vh] lg:h-[calc(100vh-170px)] min-h-[420px] lg:sticky lg:top-4">
        {page ? <PhotoView ref={view} page={page} isAr={isAr} active={active} onLine={(n) => { setActive([n]); setTab('text'); setTimeout(() => document.getElementById(`ms-line-${n}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 30); }} onOpen={onOpen} />
          : <div className="w-full h-full rounded-2xl bg-slate-900 grid place-items-center"><Loader2 className="h-8 w-8 animate-spin text-white" /></div>}
      </div>
      <section className="p-4 min-w-0 self-start" style={glass}>
        <button type="button" onClick={onBack} className={`${light} px-3 py-1.5 text-xs`}><Back className="h-3.5 w-3.5" /> {t('كل المخطوطات', 'All manuscripts')}</button>
        <h2 dir="auto" className="mt-3 text-xl font-black leading-snug text-slate-900">{page?.title || '…'}</h2>
        <p dir="auto" className="text-sm text-slate-700">{[page?.call, page?.author, page?.date].filter(Boolean).join(' · ')}</p>
        {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" className={dark} onClick={make} disabled={!page || making || id.startsWith('up_')}>{making ? <Loader2 className="h-4 w-4 animate-spin" /> : <FilePlus2 className="h-4 w-4" />} {t('افتحه تسجيلة في مون', 'Open as a Moon record')}</button>
          <button type="button" className={light} onClick={onMap} disabled={!page}><Network className="h-4 w-4" /> {t('خريطة ذهنية', 'Mind map')}</button>
        </div>
        <div role="tablist" className="mt-4 flex gap-1 p-1 rounded-full bg-white/60 w-fit">
          {([['text', t('النص', 'Text')], ['analysis', t('التحليل', 'Analysis')], ['data', t('البيانات المترابطة', 'Linked data')]] as const).map(([k, l]) => (
            <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => (k === 'analysis' ? summarise() : setTab(k))} className={`px-4 py-2 rounded-full text-sm font-bold cursor-pointer ${tab === k ? 'bg-slate-900 text-white' : 'text-slate-900'}`}>{l}</button>
          ))}
        </div>
        {tab === 'text' && page && (
          <ol className="mt-3 space-y-1" dir="rtl" lang="ar">
            {page.lines.filter((l) => l.fixed || l.text).map((l) => (
              <li key={l.n} id={`ms-line-${l.n}`}>
                <button type="button" onClick={() => go([l.n])} className={`w-full px-3 py-1.5 rounded-xl text-start text-lg leading-loose cursor-pointer ${active.includes(l.n) ? 'bg-sky-100' : 'hover:bg-white/70'} ${!l.fixed && l.conf < 0.75 ? 'text-slate-600' : 'text-slate-900'}`}>{l.fixed || l.text}</button>
              </li>
            ))}
          </ol>
        )}
        {tab === 'analysis' && (
          <div className="mt-3 space-y-3">
            {aboutState === 'wait' && <p className="flex items-center gap-2 text-sm text-slate-700"><Loader2 className="h-4 w-4 animate-spin" /> {t('الذكاء الاصطناعي يقرأ الصفحة…', 'The AI is reading the page…')}</p>}
            {about && (about.summary ? (
              <div className={card} dir="auto">
                <p className="flex items-center gap-1.5 text-xs text-slate-700"><Sparkles className="h-3.5 w-3.5" /> {t('كتبه الذكاء الاصطناعي من هذه الصفحة وقد يخطئ', 'Written by AI from this page; it can be wrong')}</p>
                <p className="mt-1 font-black text-slate-900">{about.topic}</p>
                <p className="mt-1 text-sm leading-relaxed text-slate-900">{about.summary}</p>
                <ul className="mt-2 space-y-1">{about.points.map((p, i) => <li key={i}><button type="button" onClick={() => go(p.lines)} className="w-full text-start text-sm text-slate-900 px-3 py-1.5 rounded-xl hover:bg-white cursor-pointer">{p.text}</button></li>)}</ul>
              </div>
            ) : <p className="text-sm text-slate-700">{t('قُرئ من الصفحة أقل مما يكفي لتلخيص صادق.', 'Too little of the page was read for an honest summary.')}</p>)}
            {!!f?.verses.length && <h3 className="font-black text-slate-900">{t('الآيات وتفسيرها', 'Verses and what they mean')}</h3>}
            {f?.verses.map((v, i) => (
              <div key={`v${i}`} className={card}><b className="text-sm text-emerald-800" dir="auto">{isAr ? v.name : v.en} {v.verse}{v.to > v.verse ? `–${v.to}` : ''}</b><p dir="rtl" lang="ar" className="leading-loose text-slate-900">{v.text}</p><TafsirBox list={v.tafsir} isAr={isAr} />{where(v.lines)}</div>
            ))}
            {!!f?.hadith.length && <h3 className="font-black text-slate-900">{t('الحديث: صحيح أم لا؟', 'Hadith: authentic or not?')}</h3>}
            {f?.hadith.map((h, i) => (
              <div key={`h${i}`} className={card}>
                <b className="text-sm text-amber-900" dir="auto">{isAr ? h.book.ar : h.book.en}{h.page ? (isAr ? `${h.volume ? `، ج ${h.volume}` : ''}، ص ${h.page}` : `${h.volume ? `, vol. ${h.volume}` : ''}, p. ${h.page}`) : ''}</b>
                <p dir="rtl" lang="ar" className="leading-loose text-slate-900 line-clamp-4">{h.text}</p>
                <p className="mt-1 text-sm text-slate-800" dir="auto">
                  {!h.ruling ? t('لا حكم لعالم على هذا الحديث في كتب القارئ. ولا يحكم القارئ بنفسه.', 'The reader’s books hold no scholar’s ruling on it, and the reader never rules itself.')
                    : h.ruling.kind === 'sahih' ? t(`في ${h.ruling.by.ar}`, `In ${h.ruling.by.en}`) : `${isAr ? 'قال الترمذي' : 'Al-Tirmidhi says'}: «${h.ruling.text}»`}
                </p>
                {where(h.lines)}
              </div>
            ))}
            {!!f?.people.length && <h3 className="font-black text-slate-900">{t('أشخاص في الصفحة', 'People on the page')}</h3>}
            {f?.people.filter((p) => p.who).map((p, i) => (
              <div key={`p${i}`} className={card}><b dir="rtl" className="block text-sm text-slate-900">{p.who!.name}{p.who!.died ? (isAr ? `، ت ${p.who!.died} هـ` : ` (d. ${p.who!.died} AH)`) : ''}</b>{p.who!.text && <p dir="rtl" lang="ar" className="text-sm leading-relaxed text-slate-800 line-clamp-3">{p.who!.text}</p>}{where(p.lines)}</div>
            ))}
          </div>
        )}
        {tab === 'data' && (
          <div className="mt-3 text-sm text-slate-900">
            <p>{t('السجل على هيئة عمل وتجسيد ونسخة بمفردات BIBFRAME. وما وجده القارئ في الصفحة مضاف على حدة ومعلَّم بأنه غير مراجع.', 'The record as Work, Instance and Item in BIBFRAME. What the reader found on the page is added apart and marked as unchecked.')}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {([['Turtle', 'ttl'], ['JSON-LD', 'jsonld'], ['RDF/XML', 'rdf'], ['N-Triples', 'nt']] as const).map(([l, k]) => <a key={k} className={light} href={`${READER_URL}/bibframe?key=${encodeURIComponent(id)}&kind=${k}`}><Download className="h-4 w-4" /> {l}</a>)}
              <a className={light} href={imageUrl(id)} target="_blank" rel="noopener noreferrer">{t('الصورة', 'The photo')}</a>
              <a className={light} href={readerPageUrl(id)} target="_blank" rel="noopener noreferrer">{t('كل أدوات القارئ', 'All the reader’s tools')}</a>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
