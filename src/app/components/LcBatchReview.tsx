/**
 * Batch review of links to LC (/lc-works/, plan step A3; server: lcWorksRoutes.tsx, matching: lcWorks.tsx). The
 * browser asks the Library of Congress for every work not linked yet and the server scores what it finds; the
 * suggestions come best first, Moon's work beside LC's. A person checks, rejects or skips each one (keys: ↓ ↑ to
 * move, A to check, R to reject, S to skip, N for "not in LC", Space to check or uncheck), then sees exactly what
 * "Accept the checked" would write before anything is written; each batch can be undone. A rejected suggestion is
 * remembered and not offered again. Nothing is written without a person's click.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { Check, X, SkipForward, Ban, ExternalLink, Eye, Undo2, History, Loader2, Search, Square, CheckSquare, Keyboard } from 'lucide-react';
import { moonFetch } from '../utils/moonApi';
import { askLc, scoreOnServer } from '../utils/lcSuggest';
import { glass, dark, light } from './CirculationDesk';
import { HIGH, type Scored } from '../../../supabase/functions/server/lcWorks.tsx';
import { REASONS } from './lcReasons';

interface QueueRow {
  id: string; title: string; status: string; version: number | null;
  facts: { titles: string[]; contributors: string[]; language?: string; year?: number };
  searches: string[]; askedAt: string | null; candidates: Scored[]; rejected: number;
}
interface PreviewRow { id: string; title?: string; uri: string; kind?: 'work' | 'hub'; property?: string; label?: string; version?: number | null; state: string }
interface Job { id: string; by: string; at: string; total: number; applied: number; undoneAt?: string; restored?: number; kept?: number }

const ASK_AGAIN_DAYS = 30;
const WORKERS = 3;

export function LcBatchReview({ isAr, onOpenRecord, onLinked }: { isAr: boolean; onOpenRecord?: (id: string) => void; onLinked?: () => void }) {
  const L = (en: string, ar: string) => (isAr ? ar : en);
  const [rows, setRows] = useState<QueueRow[] | null>(null);
  const [asking, setAsking] = useState<{ done: number; total: number } | null>(null);
  const [chosen, setChosen] = useState<Map<string, string>>(new Map()); // record → the LC address checked
  const [pick, setPick] = useState<Map<string, string>>(new Map()); // record → the candidate shown (best unless another is picked)
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const [show, setShow] = useState<'high' | 'all' | 'none'>('high');
  const [focus, setFocus] = useState(0);
  const [preview, setPreview] = useState<{ rows: PreviewRow[]; writes: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const stopRef = useRef<AbortController | null>(null);
  const listRef = useRef<HTMLUListElement | null>(null);

  const load = useCallback(async () => {
    const [q, j] = await Promise.all([moonFetch<any>('/lc-works/queue'), moonFetch<any>('/lc-works/batches')]);
    if (q.ok) setRows(q.data.records || []); else { setRows([]); toast.error(q.data?.error || L('The works could not be read', 'تعذرت قراءة الأعمال')); }
    if (j.ok) setJobs(j.data.jobs || []);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); return () => stopRef.current?.abort(); }, [load]);

  const shownOf = (r: QueueRow): Scored | undefined => r.candidates.find((c) => c.uri === pick.get(r.id)) || r.candidates[0];
  const visible = useMemo(() => (rows || []).filter((r) => {
    const best = r.candidates[0];
    if (show === 'high') return !!best && best.score >= HIGH;
    if (show === 'none') return !best;
    return true;
  }).sort((a, b) => Number(skipped.has(a.id)) - Number(skipped.has(b.id))), [rows, show, skipped]);
  const counts = useMemo(() => {
    const rs = rows || [];
    return { total: rs.length, asked: rs.filter((r) => r.askedAt).length, high: rs.filter((r) => (r.candidates[0]?.score ?? 0) >= HIGH).length, any: rs.filter((r) => r.candidates.length).length };
  }, [rows]);

  /** Asks LC, from this browser, for every work not asked in the last month (or all of them, `again`). */
  const askAll = async (again: boolean) => {
    if (!rows) return;
    const cutoff = Date.now() - ASK_AGAIN_DAYS * 86_400_000;
    const todo = rows.filter((r) => again || !r.askedAt || Date.parse(r.askedAt) < cutoff);
    if (!todo.length) { toast.success(L('Every work was asked this month', 'سُئل عن كل الأعمال هذا الشهر')); return; }
    const ctl = new AbortController();
    stopRef.current = ctl;
    setAsking({ done: 0, total: todo.length });
    let next = 0, done = 0, down = 0;
    const pending: Array<{ id: string; candidates: any[] }> = [];
    const flush = async () => {
      const batch = pending.splice(0, pending.length);
      if (!batch.length) return;
      try {
        const scored = await scoreOnServer(batch);
        const at = new Date().toISOString();
        setRows((rs) => rs && rs.map((r) => (scored.has(r.id) ? { ...r, candidates: scored.get(r.id)!, askedAt: at } : r)));
      } catch (e: any) { toast.error(e?.message || L('Not kept', 'لم يُحفظ')); }
    };
    const worker = async () => {
      while (next < todo.length && !ctl.signal.aborted) {
        const r = todo[next++];
        const got = await askLc(r.searches, ctl.signal).catch(() => ({ candidates: [], down: true }));
        if (got.down) down++; else pending.push({ id: r.id, candidates: got.candidates });
        done++;
        setAsking({ done, total: todo.length });
        if (pending.length >= 10) await flush();
      }
    };
    await Promise.all(Array.from({ length: WORKERS }, worker));
    await flush();
    setAsking(null);
    stopRef.current = null;
    if (down) toast.warning(L(`LC did not answer for ${down} works; ask again later`, `لم تُجب مكتبة الكونغرس عن ${down} عملًا؛ أعد السؤال لاحقًا`));
    else if (!ctl.signal.aborted) toast.success(L('LC was asked for every work', 'سُئلت مكتبة الكونغرس عن كل الأعمال'));
    setRows((rs) => rs && [...rs].sort((a, b) => (b.candidates[0]?.score ?? -1) - (a.candidates[0]?.score ?? -1)));
  };

  const toggle = (r: QueueRow, on?: boolean) => {
    const c = shownOf(r);
    if (!c) return;
    setChosen((m) => {
      const n = new Map(m);
      if (on === false || (on === undefined && n.get(r.id) === c.uri)) n.delete(r.id); else n.set(r.id, c.uri);
      return n;
    });
  };
  const reject = async (r: QueueRow) => {
    const c = shownOf(r);
    if (!c) return;
    const res = await moonFetch<any>(`/lc-works/${encodeURIComponent(r.id)}`, { body: { reject: c.uri } });
    if (!res.ok) { toast.error(res.data?.error || L('Not saved', 'لم يُحفظ')); return; }
    setRows((rs) => rs && rs.map((x) => (x.id === r.id ? { ...x, candidates: x.candidates.filter((y) => y.uri !== c.uri), rejected: x.rejected + 1 } : x)));
    setChosen((m) => { if (m.get(r.id) !== c.uri) return m; const n = new Map(m); n.delete(r.id); return n; });
    setPick((m) => { const n = new Map(m); n.delete(r.id); return n; });
    toast.success(L('Not this one: it will not be suggested again', 'ليس هذا: لن يُقترح مرة أخرى'));
  };
  const noMatch = async (r: QueueRow) => {
    const res = await moonFetch<any>(`/lc-works/${encodeURIComponent(r.id)}`, { body: { noMatch: true } });
    if (!res.ok) { toast.error(res.data?.error || L('Not saved', 'لم يُحفظ')); return; }
    setRows((rs) => rs && rs.filter((x) => x.id !== r.id));
    setChosen((m) => { const n = new Map(m); n.delete(r.id); return n; });
    toast.success(L('Marked as not in LC', 'عُلّم: ليس في مكتبة الكونغرس'));
  };
  const skip = (r: QueueRow) => setSkipped((s) => new Set(s).add(r.id));

  const checkHigh = () => setChosen((m) => {
    const n = new Map(m);
    for (const r of rows || []) if (!skipped.has(r.id) && r.candidates[0] && r.candidates[0].score >= HIGH && !n.has(r.id)) n.set(r.id, (shownOf(r) || r.candidates[0]).uri);
    return n;
  });

  const look = async () => {
    if (!chosen.size) return;
    setBusy(true);
    const res = await moonFetch<any>('/lc-works/batch/preview', { body: { accept: [...chosen].map(([id, uri]) => ({ id, uri })) } });
    setBusy(false);
    if (!res.ok) { toast.error(res.data?.error || L('No preview', 'تعذرت المعاينة')); return; }
    setPreview(res.data);
  };
  const write = async () => {
    if (!preview) return;
    setBusy(true);
    const accept = preview.rows.filter((r) => r.state === 'ok').map((r) => ({ id: r.id, uri: r.uri, version: r.version ?? null }));
    const res = await moonFetch<any>('/lc-works/batch/apply', { body: { accept } });
    setBusy(false);
    if (!res.ok) { toast.error(res.data?.error || L('Not written', 'لم يُكتب')); return; }
    const job = res.data.job;
    const left = job.total - job.applied;
    toast.success(L(`${job.applied} links written${left ? `, ${left} left alone` : ''}`, `كُتب ${job.applied} رابطًا${left ? `، وتُرك ${left}` : ''}`), {
      action: { label: L('Undo', 'تراجع'), onClick: () => undo(job.id) },
    });
    setPreview(null);
    setChosen(new Map());
    onLinked?.();
    load();
  };
  const undo = async (jobId: string) => {
    const res = await moonFetch<any>(`/lc-works/batches/${encodeURIComponent(jobId)}/undo`, { body: {} });
    if (!res.ok) { toast.error(res.data?.error || L('Not undone', 'لم يُتراجع عنه')); return; }
    toast.success(L(`${res.data.restored} links taken off${res.data.kept ? `; ${res.data.kept} records saved again since were left alone` : ''}`,
      `أُزيل ${res.data.restored} رابطًا${res.data.kept ? `؛ وتُركت ${res.data.kept} تسجيلة حُفظت بعد الدفعة` : ''}`));
    onLinked?.();
    load();
  };

  // Keys, while no field has the cursor and no preview is open.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (preview || e.ctrlKey || e.metaKey || e.altKey || (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) || t?.isContentEditable) return;
      const r = visible[focus];
      const k = e.key.toLowerCase();
      const move = (d: number) => setFocus((f) => Math.max(0, Math.min(visible.length - 1, f + d)));
      if (k === 'arrowdown' || k === 'j') { e.preventDefault(); move(1); }
      else if (k === 'arrowup' || k === 'k') { e.preventDefault(); move(-1); }
      else if (!r) return;
      else if (k === 'a' || k === 'ش') { toggle(r, true); move(1); }
      else if (k === ' ') { e.preventDefault(); toggle(r); }
      else if (k === 'r' || k === 'ق') reject(r);
      else if (k === 's' || k === 'س') { skip(r); }
      else if (k === 'n' || k === 'ى') noMatch(r);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });
  useEffect(() => { listRef.current?.querySelector<HTMLElement>(`[data-i="${focus}"]`)?.scrollIntoView({ block: 'nearest' }); }, [focus]);
  useEffect(() => { setFocus((f) => Math.min(f, Math.max(0, visible.length - 1))); }, [visible.length]);

  const scoreColour = (s: number) => (s >= HIGH ? 'text-emerald-700' : s >= 0.6 ? 'text-amber-700' : 'text-slate-500');
  const propertyName = (kind?: string) => (kind === 'hub' ? L('expression of (bf:expressionOf)', 'تعبير عن (bf:expressionOf)') : L('same as (owl:sameAs)', 'هو نفسه (owl:sameAs)'));

  return (
    <div className="space-y-3" dir={isAr ? 'rtl' : 'ltr'}>
      <section className="p-4 moon-enter" style={glass}>
        <div className="flex flex-wrap items-center gap-2 justify-between">
          <p className="text-sm text-slate-800">
            {rows ? L(
              `${counts.total} works not linked · LC asked for ${counts.asked} · ${counts.any} with a suggestion · ${counts.high} close (${Math.round(HIGH * 100)} or more)`,
              `${counts.total} عملًا غير مربوط · سُئلت مكتبة الكونغرس عن ${counts.asked} · ${counts.any} لها اقتراح · ${counts.high} قريبة (${Math.round(HIGH * 100)} فأكثر)`) : '…'}
          </p>
          <div className="flex flex-wrap gap-2">
            {asking ? (
              <button className={light} onClick={() => stopRef.current?.abort()}><Loader2 className="h-4 w-4 animate-spin" />{L(`Asking LC ${asking.done}/${asking.total} · stop`, `جارٍ السؤال ${asking.done}/${asking.total} · أوقف`)}</button>
            ) : (
              <>
                <button className={dark} disabled={!rows} onClick={() => askAll(false)}><Search className="h-4 w-4" />{L('Ask LC for the works not asked yet', 'اسأل مكتبة الكونغرس عن الأعمال التي لم تُسأل')}</button>
                <button className={light} disabled={!rows} onClick={() => askAll(true)}>{L('Ask again for all', 'اسأل عن الكل من جديد')}</button>
              </>
            )}
          </div>
        </div>
        <p className="text-xs text-slate-600 mt-2 flex items-center gap-1.5"><Keyboard className="h-3.5 w-3.5" />{L(
          'Keys: ↓ ↑ move · A check · Space check or uncheck · R not this one · S skip · N not in LC. Nothing is written until you see the preview and press “Write”.',
          'المفاتيح: ↓ ↑ للتنقل · A للتأشير · المسافة للتأشير أو إلغائه · R ليس هذا · S تخطَّ · N ليس في مكتبة الكونغرس. لا يُكتب شيء حتى ترى المعاينة وتضغط «اكتب».')}</p>
      </section>

      <section className="p-3 moon-enter" style={glass}>
        <div className="flex flex-wrap items-center gap-2 justify-between mb-2">
          <div className="flex gap-1">
            {(['high', 'all', 'none'] as const).map((k) => (
              <button key={k} onClick={() => { setShow(k); setFocus(0); }} className={`px-2.5 py-1 rounded-full text-xs font-bold border cursor-pointer ${show === k ? 'bg-slate-900 text-white border-slate-900' : 'bg-white/70 text-slate-700 border-slate-300'}`}>
                {k === 'high' ? L('Close', 'قريبة') : k === 'all' ? L('All', 'الكل') : L('No suggestion', 'بلا اقتراح')}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className={light} onClick={checkHigh} disabled={!counts.high}><CheckSquare className="h-4 w-4" />{L(`Check all scoring ${Math.round(HIGH * 100)} or more`, `أشّر كل ما درجته ${Math.round(HIGH * 100)} فأكثر`)}</button>
            {chosen.size > 0 && <button className={light} onClick={() => setChosen(new Map())}>{L('Uncheck all', 'ألغِ التأشير')}</button>}
            <button className={dark} onClick={look} disabled={!chosen.size || busy}><Eye className="h-4 w-4" />{L(`Accept the ${chosen.size} checked…`, `اقبل المؤشَّرة (${chosen.size})…`)}</button>
          </div>
        </div>

        {!rows && <p className="text-sm text-slate-600 flex items-center gap-2 p-2"><Loader2 className="h-4 w-4 animate-spin" />{L('Reading the works…', 'جارٍ قراءة الأعمال…')}</p>}
        <ul ref={listRef} className="space-y-1.5 max-h-[70vh] overflow-y-auto">
          {visible.map((r, i) => {
            const c = shownOf(r);
            const isChecked = !!c && chosen.get(r.id) === c.uri;
            return (
              <li key={r.id} data-i={i} onClick={() => setFocus(i)}
                className={`rounded-xl p-2.5 border transition-colors ${i === focus ? 'border-slate-900 bg-white' : 'border-slate-200 bg-white/70'} ${skipped.has(r.id) ? 'opacity-60' : ''}`}>
                <div className="grid gap-2 md:grid-cols-[auto_1fr_1fr_auto] items-start">
                  <button aria-label={L('Check', 'أشّر')} disabled={!c} onClick={(e) => { e.stopPropagation(); toggle(r); }} className="mt-0.5 cursor-pointer disabled:opacity-30">
                    {isChecked ? <CheckSquare className="h-5 w-5 text-emerald-700" /> : <Square className="h-5 w-5 text-slate-400" />}
                  </button>
                  <div className="min-w-0">
                    <div className="text-[10px] uppercase tracking-wide text-slate-500">{L('In Moon', 'في مون')}</div>
                    <button className="font-bold text-slate-900 text-start hover:underline cursor-pointer" dir="auto" onClick={(e) => { e.stopPropagation(); onOpenRecord?.(r.id); }}>{r.title}</button>
                    <div className="text-xs text-slate-700" dir="auto">{r.facts.contributors.slice(0, 2).join(' · ') || L('no contributor', 'بلا مؤلف')}</div>
                    <div className="text-xs text-slate-500">{[r.facts.year, r.facts.language, r.status !== 'published' ? r.status : ''].filter(Boolean).join(' · ')}</div>
                  </div>
                  <div className="min-w-0">
                    <div className="text-[10px] uppercase tracking-wide text-slate-500">{c ? `${L('At LC', 'في مكتبة الكونغرس')} · ${c.kind === 'hub' ? L('Hub', 'مجمّع') : L('Work', 'عمل')}` : L('At LC', 'في مكتبة الكونغرس')}</div>
                    {c ? (
                      <>
                        <a href={c.uri} target="_blank" rel="noopener" onClick={(e) => e.stopPropagation()} className="font-bold text-slate-900 hover:underline inline-flex items-center gap-1" dir="auto">{c.label}<ExternalLink className="h-3 w-3 opacity-60" /></a>
                        <div className="text-xs text-slate-700" dir="auto">{c.contributors.slice(0, 2).join(' · ')}</div>
                        <div className="text-xs text-slate-500" dir="auto">{[c.dates.slice(0, 2).join(', '), c.languages.join(', ')].filter(Boolean).join(' · ')}</div>
                        <div className="flex flex-wrap gap-1 mt-1">
                          {c.reasons.map((x) => <span key={x} className={`text-[11px] px-2 rounded-full ${/other|selections|only/.test(x) ? 'bg-amber-100 text-amber-900' : 'bg-emerald-100 text-emerald-900'}`}>{REASONS[x]?.[isAr ? 1 : 0] || x}</span>)}
                        </div>
                        {r.candidates.length > 1 && (
                          <button className="text-xs underline mt-1 cursor-pointer" onClick={(e) => { e.stopPropagation(); setOpen(open === r.id ? null : r.id); }}>
                            {open === r.id ? L('Hide the others', 'أخفِ الباقي') : L(`${r.candidates.length - 1} more suggestions`, `${r.candidates.length - 1} اقتراحات أخرى`)}
                          </button>
                        )}
                        {open === r.id && (
                          <ul className="mt-1 space-y-1">
                            {r.candidates.filter((x) => x.uri !== c.uri).map((x) => (
                              <li key={x.uri} className="text-xs flex items-center gap-2">
                                <span className={`font-black w-7 ${scoreColour(x.score)}`}>{Math.round(x.score * 100)}</span>
                                <a href={x.uri} target="_blank" rel="noopener" className="hover:underline flex-1 min-w-0 truncate" dir="auto">{x.label}</a>
                                <button className="underline cursor-pointer" onClick={(e) => { e.stopPropagation(); setPick((m) => new Map(m).set(r.id, x.uri)); setChosen((m) => { if (!m.has(r.id)) return m; const n = new Map(m); n.set(r.id, x.uri); return n; }); }}>{L('Show this one', 'اعرض هذا')}</button>
                              </li>
                            ))}
                          </ul>
                        )}
                      </>
                    ) : (
                      <p className="text-xs text-slate-600">{r.askedAt ? L('LC has nothing close.', 'لا شيء قريب في مكتبة الكونغرس.') : L('Not asked yet.', 'لم تُسأل بعد.')}</p>
                    )}
                  </div>
                  <div className="flex md:flex-col items-center gap-1">
                    {c && <div className={`text-xl font-black ${scoreColour(c.score)}`}>{Math.round(c.score * 100)}</div>}
                    {c && <button title="A" className={`${isChecked ? dark : light} py-1 px-2.5 text-xs`} onClick={(e) => { e.stopPropagation(); toggle(r); }}><Check className="h-3.5 w-3.5" />{isChecked ? L('Checked', 'مؤشَّر') : L('Accept', 'اقبل')}</button>}
                    {c && <button title="R" className={`${light} py-1 px-2.5 text-xs`} onClick={(e) => { e.stopPropagation(); reject(r); }}><X className="h-3.5 w-3.5" />{L('Not this', 'ليس هذا')}</button>}
                    <button title="S" className={`${light} py-1 px-2.5 text-xs`} onClick={(e) => { e.stopPropagation(); skip(r); }}><SkipForward className="h-3.5 w-3.5" />{L('Skip', 'تخطَّ')}</button>
                    <button title="N" className={`${light} py-1 px-2.5 text-xs`} onClick={(e) => { e.stopPropagation(); noMatch(r); }}><Ban className="h-3.5 w-3.5" />{L('Not in LC', 'ليس فيها')}</button>
                  </div>
                </div>
              </li>
            );
          })}
          {rows && !visible.length && <li className="text-sm text-slate-600 p-2">{show === 'high' && !counts.asked ? L('Ask LC first: the button above.', 'اسأل مكتبة الكونغرس أولًا: الزر في الأعلى.') : L('Nothing here.', 'لا شيء هنا.')}</li>}
        </ul>
      </section>

      {preview && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-3" role="dialog" aria-modal="true" onKeyDown={(e) => { if (e.key === 'Escape') setPreview(null); }}>
          <section className="w-full max-w-4xl max-h-[85vh] overflow-y-auto p-4 bg-white rounded-2xl shadow-xl" dir={isAr ? 'rtl' : 'ltr'}>
            <h3 className="font-bold text-slate-900 text-lg">{L(`This will write ${preview.writes} links`, `سيُكتب ${preview.writes} رابطًا`)}</h3>
            <p className="text-xs text-slate-600 mt-1">{L(
              'Each record gets a new version with the link on its Work; a record saved by someone after this preview is left alone. The whole batch can be undone.',
              'تأخذ كل تسجيلة نسخة جديدة فيها الرابط على العمل؛ وتُترك التسجيلة التي يحفظها أحد بعد هذه المعاينة. ويمكن التراجع عن الدفعة كلها.')}</p>
            <table className="w-full text-sm mt-3">
              <thead><tr className="text-start text-xs text-slate-500">
                <th className="text-start p-1">{L('Record', 'التسجيلة')}</th><th className="text-start p-1">{L('Written as', 'يُكتب في')}</th><th className="text-start p-1">{L('LC', 'مكتبة الكونغرس')}</th>
              </tr></thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={`${r.id} ${r.uri}`} className={`border-t border-slate-200 ${r.state === 'ok' ? '' : 'opacity-60'}`}>
                    <td className="p-1 align-top"><span className="font-bold" dir="auto">{r.title || r.id}</span><div className="text-[11px] text-slate-500">{r.id}{r.version != null ? ` · v${r.version} → v${r.version + 1}` : ''}</div></td>
                    <td className="p-1 align-top text-xs">{r.state === 'ok' ? propertyName(r.kind) : r.state === 'linked' ? L('linked already: nothing written', 'مربوط من قبل: لا يُكتب شيء') : r.state === 'noWork' ? L('no Work in the record: nothing written', 'لا عمل في التسجيلة: لا يُكتب شيء') : L('not found: nothing written', 'غير موجودة: لا يُكتب شيء')}</td>
                    <td className="p-1 align-top text-xs"><span dir="auto">{r.label}</span><div className="text-[11px] text-slate-500" dir="ltr">{r.uri}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="flex gap-2 mt-4 justify-end">
              <button className={light} onClick={() => setPreview(null)}>{L('Back', 'رجوع')}</button>
              <button className={dark} onClick={write} disabled={busy || !preview.writes}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}{L(`Write ${preview.writes} links`, `اكتب ${preview.writes} رابطًا`)}</button>
            </div>
          </section>
        </div>
      )}

      {jobs.length > 0 && (
        <section className="p-3 moon-enter" style={glass}>
          <h3 className="font-bold text-slate-900 text-sm flex items-center gap-1.5"><History className="h-4 w-4" />{L('Recent batches', 'آخر الدفعات')}</h3>
          <ul className="mt-2 space-y-1">
            {jobs.map((j) => (
              <li key={j.id} className="flex flex-wrap items-center gap-2 text-xs">
                <span>{new Date(j.at).toLocaleString(isAr ? 'ar' : 'en')}</span>
                <span>· {j.by}</span>
                <span>· {L(`${j.applied} of ${j.total} written`, `كُتب ${j.applied} من ${j.total}`)}</span>
                {j.undoneAt ? <span className="text-slate-500">· {L(`undone (${j.restored ?? 0} taken off, ${j.kept ?? 0} left)`, `تُرُوجع عنها (أُزيل ${j.restored ?? 0}، وتُرك ${j.kept ?? 0})`)}</span>
                  : j.applied > 0 && <button className={`${light} py-0.5 px-2 text-xs`} onClick={() => undo(j.id)}><Undo2 className="h-3.5 w-3.5" />{L('Undo', 'تراجع')}</button>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
