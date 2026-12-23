/**
 * The dashboard's "What readers do" card: the searches that found nothing (what to fix first), what is searched
 * most and whether readers open a result, and the devices, languages, countries and sources of the public
 * catalogue's visitors. From /opac/insights (whole period up to 365 days, or any single day via ?day=YYYY-MM-DD).
 * Everything is anonymous: a visitor is a hashed key that changes every day, and no address, browser name or
 * cookie is kept (see supabase/functions/server/opacInsights.tsx).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Compass, RefreshCw, SearchX, TrendingUp, CalendarDays, ChevronLeft, ChevronRight, ChevronDown, ChevronUp, X,
} from 'lucide-react';
import { moonFetch } from '../utils/moonApi';
import { VISIT_RANGES, pickAxisTicks, type VisitRange } from './OpacVisitsCard';

export interface InsightDailyPoint { day: string; visitors: number }

interface Insights {
  days: number;
  visitors: number;
  searches: { total: number; foundNothing: number; distinct: number; openedShare: number | null };
  nothingFound: Array<{ query: string; times: number; visitors: number; script: string }>;
  topSearches: Array<{ query: string; times: number; visitors: number; results: number; openedShare: number; bestRank: number | null }>;
  scripts: Record<string, number>;
  devices: Record<string, number>;
  languages: Record<string, number>;
  browserLanguages: Array<{ lang: string; visitors: number }>;
  countries: Array<{ country: string; visitors: number }>;
  sources: Array<{ source: string; visitors: number }>;
  entries: Record<string, number>;
  hours?: Record<string, number>;
  daily?: InsightDailyPoint[];
  actions?: Array<{ action: string; visitors: number; times: number }>;
  /** Every public search, robots too (searchLoad.tsx); the rest of the card counts readers only. */
  searchLoad?: Array<{ caller: 'browser' | 'robot' | 'unnamed'; door: string; searches: number; fast: number; long: number }>;
  depth?: { avgPages: number; onePageShare: number; avgSeconds: number };
}

const GLASS: React.CSSProperties = {
  background: 'rgba(255, 255, 255, 0.58)',
  borderRadius: '28px',
  boxShadow: '0 20px 50px -10px rgba(15, 23, 42, 0.08), inset 0 1px 1px 0 rgba(255, 255, 255, 0.9)',
  backdropFilter: 'blur(24px) saturate(160%)',
  WebkitBackdropFilter: 'blur(24px) saturate(160%)',
  border: '1px solid rgba(255, 255, 255, 0.78)',
};
const INNER: React.CSSProperties = { background: 'rgba(255, 255, 255, 0.5)', borderRadius: 18, border: '1px solid rgba(255, 255, 255, 0.9)' };

/** Share of the total as a whole percent, 0 when there is nothing. */
export const percent = (part: number, total: number) => (total > 0 ? Math.round((100 * part) / total) : 0);

/** Steps chronologically to the previous (older) or next (newer) day in `days`. */
export function stepInsightDay(
  days: InsightDailyPoint[],
  currentDay: string | null,
  direction: 'prev' | 'next',
  activeOnly: boolean,
): string | null {
  const candidates = activeOnly ? days.filter((d) => d.visitors > 0) : days;
  if (candidates.length === 0) return null;
  if (!currentDay) {
    return direction === 'prev' ? candidates[candidates.length - 1].day : candidates[0].day;
  }
  const idx = candidates.findIndex((d) => d.day === currentDay);
  if (idx >= 0) {
    const nextIdx = direction === 'prev' ? idx - 1 : idx + 1;
    return nextIdx >= 0 && nextIdx < candidates.length ? candidates[nextIdx].day : null;
  }
  if (direction === 'prev') {
    for (let i = candidates.length - 1; i >= 0; i--) {
      if (candidates[i].day < currentDay) return candidates[i].day;
    }
    return null;
  }
  for (let i = 0; i < candidates.length; i++) {
    if (candidates[i].day > currentDay) return candidates[i].day;
  }
  return null;
}

function formatWeekday(day: string, isAr: boolean): string {
  try {
    const dt = new Date(`${day}T12:00:00Z`);
    if (Number.isNaN(dt.getTime())) return '';
    return new Intl.DateTimeFormat(isAr ? 'ar-IQ' : 'en-GB', { weekday: 'short', timeZone: 'UTC' }).format(dt);
  } catch {
    return '';
  }
}

/** Columns for a series of counts (busiest hours, visitors per day); optionally clickable per bar. */
function Columns({
  title, note, values, labels, tip, selectedIndex, onSelect,
}: {
  title: string;
  note?: string;
  values: number[];
  labels: string[];
  tip: (i: number, n: number) => string;
  selectedIndex?: number | null;
  onSelect?: (i: number) => void;
}) {
  const [hovered, setHovered] = useState<number | null>(null);
  const max = Math.max(1, ...values);
  const gap = values.length > 180 ? 'gap-[1px]' : 'gap-[2px]';
  const activeIdx = hovered !== null ? hovered : (selectedIndex ?? null);
  return (
    <div className="p-4 min-w-0" style={INNER}>
      <div className="flex items-baseline justify-between gap-2">
        <div className="text-xs font-bold" style={{ color: '#1e293b' }}>{title}</div>
        {activeIdx !== null && activeIdx >= 0 && activeIdx < values.length && (
          <div className="text-[11px] font-semibold tabular-nums" style={{ color: '#0369a1' }}>
            {tip(activeIdx, values[activeIdx] ?? 0)}
          </div>
        )}
      </div>
      {note && <div className="text-[11px] mb-2" style={{ color: '#475569' }}>{note}</div>}
      <div className={`flex items-end ${gap} h-20 mt-1`} dir="ltr" onMouseLeave={() => setHovered(null)}>
        {values.map((n, i) => {
          const isSelected = selectedIndex === i;
          const isHovered = hovered === i;
          const heightPct = Math.max(n > 0 ? 7 : 3, (100 * n) / max);
          const bg = isSelected ? '#0c4a6e' : isHovered ? '#0284c7' : n > 0 ? '#0369a1' : 'rgba(15,23,42,0.14)';
          if (onSelect) {
            return (
              <button
                key={i}
                type="button"
                title={tip(i, n)}
                aria-label={tip(i, n)}
                aria-pressed={isSelected}
                onMouseEnter={() => setHovered(i)}
                onFocus={() => setHovered(i)}
                onClick={() => onSelect(i)}
                className="flex-1 min-w-0 h-full flex items-end p-0 border-0 bg-transparent cursor-pointer focus:outline-none"
              >
                <span
                  className="w-full rounded-sm transition-colors"
                  style={{
                    height: `${heightPct}%`,
                    background: bg,
                    boxShadow: isSelected ? '0 0 0 2px rgba(255,255,255,0.9)' : undefined,
                  }}
                />
              </button>
            );
          }
          return (
            <div
              key={i}
              title={tip(i, n)}
              onMouseEnter={() => setHovered(i)}
              className="flex-1 rounded-sm cursor-default"
              style={{ height: `${heightPct}%`, background: bg }}
            />
          );
        })}
      </div>
      <div className="flex justify-between text-[10px] mt-1 font-medium tabular-nums" style={{ color: '#475569' }} dir="ltr">
        {labels.map((l, idx) => <span key={`${l}-${idx}`}>{l}</span>)}
      </div>
    </div>
  );
}

function Bars({ title, rows, total, label }: { title: string; rows: Array<[string, number]>; total: number; label?: (k: string) => string }) {
  return (
    <div className="p-4 min-w-0" style={INNER}>
      <div className="text-xs font-bold mb-2" style={{ color: '#334155' }}>{title}</div>
      {rows.length === 0 ? <div className="text-xs" style={{ color: '#475569' }}>—</div> : (
        <ul className="space-y-1.5">
          {rows.map(([k, n]) => (
            <li key={k} className="text-xs">
              <div className="flex justify-between gap-2" style={{ color: '#1e293b' }}>
                <span className="truncate" dir="auto">{label ? label(k) : k}</span>
                <span className="tabular-nums font-semibold">{percent(n, total)}%</span>
              </div>
              <div className="h-1.5 rounded-full mt-0.5" style={{ background: 'rgba(15,23,42,0.08)' }}>
                <div className="h-full rounded-full" style={{ width: `${Math.max(3, percent(n, total))}%`, background: '#0369a1' }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function OpacInsightsCard({ isAr }: { isAr: boolean }) {
  const [range, setRange] = useState<VisitRange>(90);
  const [periodData, setPeriodData] = useState<Insights | null>(null);
  const [dayData, setDayData] = useState<Insights | null>(null);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [dayLoading, setDayLoading] = useState(false);
  const [activeOnly, setActiveOnly] = useState(true);
  const [showDayList, setShowDayList] = useState(true);
  const t = (a: string, e: string) => (isAr ? a : e);

  const rangeLabel = (d: VisitRange) => (d === 365 ? t('سنة', '1y') : t(`${d} يوماً`, `${d}d`));

  const loadPeriod = useCallback(async (days: VisitRange) => {
    setLoading(true);
    try {
      const res = await moonFetch<Insights & { error?: string }>(`/opac/insights?days=${days}`);
      if (res.ok) { setPeriodData(res.data); setError(null); }
      else setError(res.data?.error || `Error ${res.status}`);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => {
    setSelectedDay(null);
    setDayData(null);
    loadPeriod(range);
  }, [range, loadPeriod]);

  const daily = useMemo(() => periodData?.daily || [], [periodData]);
  const dailyMap = useMemo(() => new Map(daily.map((d) => [d.day, d.visitors])), [daily]);

  // Fetch complete insights for the chosen single day (?day=YYYY-MM-DD).
  useEffect(() => {
    if (!selectedDay) { setDayData(null); setDayLoading(false); return; }
    const count = dailyMap.get(selectedDay);
    if (count === 0) {
      setDayData({
        days: 1,
        visitors: 0,
        searches: { total: 0, foundNothing: 0, distinct: 0, openedShare: null },
        nothingFound: [],
        topSearches: [],
        scripts: {},
        devices: {},
        languages: {},
        browserLanguages: [],
        countries: [],
        sources: [],
        entries: {},
        hours: {},
        daily: [{ day: selectedDay, visitors: 0 }],
        actions: [],
        depth: { avgPages: 0, onePageShare: 0, avgSeconds: 0 },
      });
      setDayLoading(false);
      return;
    }
    let alive = true;
    setDayLoading(true);
    moonFetch<Insights & { error?: string }>(`/opac/insights?day=${encodeURIComponent(selectedDay)}`)
      .then((res) => {
        if (!alive) return;
        if (res.ok) setDayData(res.data);
        else setError(res.data?.error || `Error ${res.status}`);
      })
      .catch((e) => { if (alive) setError(e instanceof Error ? e.message : String(e)); })
      .finally(() => { if (alive) setDayLoading(false); });
    return () => { alive = false; };
  }, [selectedDay, dailyMap]);

  const handleRefresh = () => {
    loadPeriod(range);
    if (selectedDay) {
      const target = selectedDay;
      setDayLoading(true);
      moonFetch<Insights & { error?: string }>(`/opac/insights?day=${encodeURIComponent(target)}`)
        .then((res) => { if (res.ok) setDayData(res.data); })
        .catch(() => {})
        .finally(() => setDayLoading(false));
    }
  };

  const names = useMemo(() => {
    try { return new Intl.DisplayNames([isAr ? 'ar' : 'en'], { type: 'region' }); } catch { return null; }
  }, [isAr]);
  const langNames = useMemo(() => {
    try { return new Intl.DisplayNames([isAr ? 'ar' : 'en'], { type: 'language' }); } catch { return null; }
  }, [isAr]);
  const deviceLabel = (k: string) => ({ phone: t('هاتف', 'Phone'), tablet: t('لوحي', 'Tablet'), desktop: t('حاسوب', 'Computer') } as Record<string, string>)[k] || k;
  const scriptLabel = (k: string) => ({ arabic: t('عربي', 'Arabic'), latin: t('لاتيني', 'Latin letters'), mixed: t('مختلط', 'Mixed'), digits: t('أرقام', 'Numbers'), other: t('غير ذلك', 'Other') } as Record<string, string>)[k] || k;
  const entryLabel = (k: string) => ({ home: t('الرئيسية', 'Home'), search: t('بحث', 'A search'), work: t('كتاب', 'A book'), person: t('شخص', 'A person'), subject: t('موضوع', 'A subject'), hub: t('عمل', 'A work group'), place: t('مكان', 'A place'), publisher: t('ناشر', 'A publisher'), series: t('سلسلة', 'A series'), genre: t('نوع', 'A genre'), authors: t('المؤلفون', 'Authors'), subjects: t('المواضيع', 'Subjects') } as Record<string, string>)[k] || k;
  const sourceLabel = (k: string) => (k === 'direct' ? t('مباشر (رابط أو كتابة العنوان)', 'Direct (a link or typed address)') : k);
  const actionLabel = (k: string) => ({
    save: t('حفظ في القائمة', 'Saved to a list'), cite: t('استشهاد', 'Opened Cite'), copy_link: t('نسخ رابط', 'Copied a link'),
    marc: t('تنزيل MARC', 'Downloaded MARC'), export: t('تصدير BibTeX/RIS', 'Exported BibTeX/RIS'), switch_lang: t('تبديل اللغة', 'Switched language'),
    ask_moon: t('اسأل مون', 'Opened Ask Moon'), sign_in: t('ضغط دخول', 'Clicked sign in'), sign_up: t('ضغط إنشاء حساب', 'Clicked sign up'), filter: t('استخدم فلتراً', 'Used a filter'),
  } as Record<string, string>)[k] || k;
  const minutes = (s: number) => (s < 90 ? `${s} ${t('ثانية', 'sec')}` : `${Math.round(s / 60)} ${t('دقيقة', 'min')}`);
  const entries = (o: Record<string, number>): Array<[string, number]> => Object.entries(o).sort((a, b) => b[1] - a[1]);
  const sum = (o: Record<string, number>) => Object.values(o).reduce((a, b) => a + b, 0);

  const data = selectedDay && dayData ? dayData : periodData;
  const searches = data?.searches;
  const nothingShare = searches ? percent(searches.foundNothing, searches.total) : 0;

  const dailyRowsDesc = useMemo(() => {
    const peak = Math.max(1, ...daily.map((d) => d.visitors));
    const totalVisitors = Math.max(0, periodData?.visitors || 0);
    const enriched = daily.map((d, i) => ({
      ...d,
      pctOfPeak: Math.min(100, Math.round((100 * d.visitors) / peak)),
      share: percent(d.visitors, totalVisitors),
      delta: i > 0 ? d.visitors - daily[i - 1].visitors : null,
    }));
    const desc = enriched.reverse();
    if (!activeOnly) return desc;
    const onlyActive = desc.filter((d) => d.visitors > 0);
    return onlyActive.length > 0 ? onlyActive : desc;
  }, [daily, periodData, activeOnly]);

  const activeDaysCount = useMemo(() => daily.filter((d) => d.visitors > 0).length, [daily]);
  const selectedDayIndex = useMemo(() => (selectedDay ? daily.findIndex((d) => d.day === selectedDay) : -1), [daily, selectedDay]);
  const dailyTicks = useMemo(
    () => pickAxisTicks(daily.map((d) => ({ day: d.day, visitors: d.visitors, views: 0 })), 4),
    [daily],
  );

  const prevDay = useMemo(() => stepInsightDay(daily, selectedDay, 'prev', activeOnly), [daily, selectedDay, activeOnly]);
  const nextDay = useMemo(() => stepInsightDay(daily, selectedDay, 'next', activeOnly), [daily, selectedDay, activeOnly]);
  const toggleDay = (day: string) => setSelectedDay((cur) => (cur === day ? null : day));

  const PrevIcon = isAr ? ChevronRight : ChevronLeft;
  const NextIcon = isAr ? ChevronLeft : ChevronRight;

  return (
    <div className="p-6" style={GLASS}>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-1">
        <div className="flex items-center gap-2 text-base font-bold" style={{ color: '#0f172a' }}>
          <Compass className="h-5 w-5" style={{ color: '#0369a1' }} />
          {t('ماذا يفعل القرّاء في الفهرس العام', 'What readers do in the catalogue')}
        </div>
        <div className="flex items-center gap-2">
          <div
            className="inline-flex items-center rounded-full p-0.5"
            style={{ background: 'rgba(15, 23, 42, 0.08)' }}
            role="group"
            aria-label={t('الفترة الزمنية', 'Time range')}
          >
            {VISIT_RANGES.map((d) => {
              const active = range === d;
              return (
                <button
                  key={d}
                  type="button"
                  onClick={() => setRange(d)}
                  aria-pressed={active}
                  className="px-2.5 py-1 rounded-full text-xs font-bold transition-colors"
                  style={active ? { background: '#0369a1', color: '#ffffff' } : { color: '#334155', background: 'transparent' }}
                >
                  {rangeLabel(d)}
                </button>
              );
            })}
          </div>
          <button type="button" onClick={handleRefresh} disabled={loading || dayLoading} className="p-2 rounded-full hover:bg-white/60 transition-colors disabled:opacity-50"
            title={t('تحديث', 'Refresh')} aria-label={t('تحديث', 'Refresh')}>
            <RefreshCw className={`h-4 w-4 ${loading || dayLoading ? 'animate-spin' : ''}`} style={{ color: '#334155' }} />
          </button>
        </div>
      </div>
      <p className="text-xs mb-4" style={{ color: '#475569' }}>
        {selectedDay
          ? t(
              `عرض تفاصيل يوم ${selectedDay}${formatWeekday(selectedDay, true) ? ` (${formatWeekday(selectedDay, true)})` : ''} فقط. مجهول الهوية: لا أسماء ولا عناوين ولا ملفات تعريف.`,
              `Showing details for ${selectedDay}${formatWeekday(selectedDay, false) ? ` (${formatWeekday(selectedDay, false)})` : ''} only. Anonymous: no names, addresses or cookies.`,
            )
          : t(
              `آخر ${periodData?.days ?? range} يوماً. اختر أي يوم أدناه لمشاهدة إحصائياته يوماً بيوم.`,
              `Last ${periodData?.days ?? range} days. Pick any day below to inspect its stats day by day.`,
            )}
      </p>

      {error && <p className="text-xs mb-3" style={{ color: '#b91c1c' }}>{error}</p>}
      {!periodData && !error && <p className="text-xs" style={{ color: '#475569' }}>{t('جارٍ التحميل…', 'Loading…')}</p>}

      {periodData && periodData.visitors === 0 && (
        <p className="text-sm py-6 text-center" style={{ color: '#475569' }}>
          {t('لا بيانات بعد. تظهر هنا بعد أن يفتح القرّاء الفهرس العام.', 'No data yet. It appears here as readers open the public catalogue.')}
        </p>
      )}

      {periodData && periodData.visitors > 0 && (
        <div className="space-y-4">
          {/* Day-by-day navigator bar: step day-by-day, pick any day from dropdown, or return to the full period */}
          <div
            className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 rounded-2xl text-xs"
            style={selectedDay
              ? { background: 'rgba(3, 105, 161, 0.14)', border: '1px solid rgba(3, 105, 161, 0.28)' }
              : INNER}
          >
            <div className="flex flex-wrap items-center gap-2">
              <CalendarDays className="h-4 w-4 shrink-0" style={{ color: '#0369a1' }} />
              <span className="font-bold" style={{ color: '#0f172a' }}>
                {t('عرض يوم بيوم:', 'Day-by-day view:')}
              </span>
              <button
                type="button"
                onClick={() => prevDay && setSelectedDay(prevDay)}
                disabled={!prevDay}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full font-semibold transition-colors disabled:opacity-40"
                style={{ background: 'rgba(255, 255, 255, 0.8)', color: '#0f172a' }}
                title={t('اليوم السابق', 'Previous day')}
              >
                <PrevIcon className="h-3.5 w-3.5" />
                <span>{t('السابق', 'Prev')}</span>
              </button>
              <select
                aria-label={t('اختر يوماً', 'Select a day')}
                value={selectedDay || ''}
                onChange={(e) => setSelectedDay(e.target.value || null)}
                className="px-2.5 py-1 rounded-full font-bold text-xs cursor-pointer"
                style={{ background: 'rgba(255, 255, 255, 0.9)', color: '#0f172a', border: '1px solid rgba(15,23,42,0.12)' }}
              >
                <option value="">
                  {t(`كل الفترة (${periodData.days} يوماً · ${periodData.visitors} زائر)`, `All ${periodData.days} days (${periodData.visitors} visitors)`)}
                </option>
                {dailyRowsDesc.map((d) => {
                  const wd = formatWeekday(d.day, isAr);
                  return (
                    <option key={d.day} value={d.day}>
                      {`${d.day}${wd ? ` · ${wd}` : ''} — ${d.visitors} ${t('زائر', 'visitors')}`}
                    </option>
                  );
                })}
              </select>
              <button
                type="button"
                onClick={() => nextDay && setSelectedDay(nextDay)}
                disabled={!nextDay}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full font-semibold transition-colors disabled:opacity-40"
                style={{ background: 'rgba(255, 255, 255, 0.8)', color: '#0f172a' }}
                title={t('اليوم التالي', 'Next day')}
              >
                <span>{t('التالي', 'Next')}</span>
                <NextIcon className="h-3.5 w-3.5" />
              </button>
              {dayLoading && (
                <span className="font-semibold" style={{ color: '#0369a1' }}>{t('جارٍ التحميل…', 'Loading…')}</span>
              )}
            </div>
            <div className="flex items-center gap-2">
              {selectedDay && (
                <button
                  type="button"
                  onClick={() => setSelectedDay(null)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full font-bold transition-colors"
                  style={{ background: '#0369a1', color: '#ffffff' }}
                >
                  <X className="h-3.5 w-3.5" />
                  {t('كل الفترة', 'All days')}
                </button>
              )}
            </div>
          </div>

          {/* Interactive timeline + collapsible day-by-day list (always reflects full period so clicking any day works smoothly) */}
          <div className="grid md:grid-cols-2 gap-3">
            <Columns
              title={t('الزوار يوماً بيوم (اضغط على أي يوم)', 'Visitors, day by day (click any day)')}
              note={t(`${activeDaysCount} يوماً نشطاً من ${daily.length}`, `${activeDaysCount} active of ${daily.length} days`)}
              values={daily.map((d) => d.visitors)}
              labels={dailyTicks.length >= 2 ? dailyTicks : [daily[0]?.day || '', daily.slice(-1)[0]?.day || '']}
              tip={(i, n) => `${daily[i]?.day}: ${n} ${t('زائر', 'visitors')}`}
              selectedIndex={selectedDayIndex >= 0 ? selectedDayIndex : null}
              onSelect={(i) => { const d = daily[i]?.day; if (d) toggleDay(d); }}
            />
            <Columns
              title={selectedDay
                ? t(`أوقات الذروة ليوم ${selectedDay} (بتوقيت بغداد)`, `Busiest hours on ${selectedDay} (Baghdad time)`)
                : t('أوقات الذروة (بتوقيت بغداد)', 'Busiest hours (Baghdad time)')}
              note={t('الساعة التي بدأت فيها الزيارة', 'The hour a visit started')}
              values={Array.from({ length: 24 }, (_, h) => (data?.hours || {})[String(h)] || 0)}
              labels={['00:00', '06:00', '12:00', '18:00', '23:00']}
              tip={(h, n) => `${String(h).padStart(2, '0')}:00 — ${n}`}
            />
          </div>

          {/* Day-by-day clickable table */}
          <div className="overflow-hidden" style={INNER}>
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-white/60">
              <button
                type="button"
                onClick={() => setShowDayList((v) => !v)}
                className="flex items-center gap-2 text-xs font-bold"
                style={{ color: '#0f172a' }}
                aria-expanded={showDayList}
              >
                <CalendarDays className="h-4 w-4" style={{ color: '#0369a1' }} />
                <span>{t('جدول الأيام (اضغط على أي يوم لعرض نشاطه الكامل)', 'Day-by-day list (click any day for its full activity)')}</span>
                <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold tabular-nums" style={{ background: 'rgba(3, 105, 161, 0.12)', color: '#0369a1' }}>
                  {dailyRowsDesc.length} / {daily.length}
                </span>
                {showDayList ? <ChevronUp className="h-3.5 w-3.5" style={{ color: '#475569' }} /> : <ChevronDown className="h-3.5 w-3.5" style={{ color: '#475569' }} />}
              </button>
              {showDayList && (
                <button
                  type="button"
                  onClick={() => setActiveOnly((v) => !v)}
                  className="px-2.5 py-1 rounded-full text-[11px] font-semibold transition-colors"
                  style={activeOnly
                    ? { background: 'rgba(3, 105, 161, 0.14)', color: '#0c4a6e' }
                    : { background: 'rgba(15, 23, 42, 0.08)', color: '#334155' }}
                >
                  {activeOnly
                    ? t('الأيام النشطة فقط · عرض الكل', 'Active days only · Show all')
                    : t('كل الأيام · إخفاء الصفرية', 'All days · Hide empty')}
                </button>
              )}
            </div>
            {showDayList && (
              <div className="max-h-56 overflow-y-auto">
                <table className="w-full text-xs border-collapse">
                  <thead className="sticky top-0 z-10" style={{ background: 'rgba(241, 245, 249, 0.92)', backdropFilter: 'blur(8px)' }}>
                    <tr style={{ color: '#334155' }}>
                      <th className="py-2 px-3 text-start font-bold">{t('اليوم', 'Day')}</th>
                      <th className="py-2 px-3 text-start font-bold">{t('الزوار', 'Visitors')}</th>
                      <th className="py-2 px-3 text-end font-bold hidden sm:table-cell">{t('الحصة', 'Share')}</th>
                      <th className="py-2 px-3 text-end font-bold hidden sm:table-cell">{t('عن اليوم السابق', 'vs prev.')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dailyRowsDesc.map((row) => {
                      const isSelected = selectedDay === row.day;
                      const wd = formatWeekday(row.day, isAr);
                      return (
                        <tr
                          key={row.day}
                          onClick={() => toggleDay(row.day)}
                          className="cursor-pointer transition-colors border-t border-slate-900/5"
                          style={isSelected ? { background: 'rgba(3, 105, 161, 0.16)' } : undefined}
                        >
                          <td className="py-1.5 px-3 whitespace-nowrap">
                            <span className="font-semibold tabular-nums" style={{ color: '#0f172a' }} dir="ltr">{row.day}</span>
                            {wd && <span className="ms-2 text-[11px]" style={{ color: '#475569' }}>{wd}</span>}
                          </td>
                          <td className="py-1.5 px-3">
                            <div className="flex items-center gap-2">
                              <span className="font-bold tabular-nums w-9 shrink-0" style={{ color: row.visitors ? '#0369a1' : '#64748b' }}>
                                {row.visitors.toLocaleString()}
                              </span>
                              <div className="flex-1 h-1.5 rounded-full overflow-hidden min-w-[44px]" style={{ background: 'rgba(15, 23, 42, 0.08)' }}>
                                {row.visitors > 0 && (
                                  <div className="h-full rounded-full" style={{ width: `${Math.max(4, row.pctOfPeak)}%`, background: isSelected ? '#0c4a6e' : '#0369a1' }} />
                                )}
                              </div>
                            </div>
                          </td>
                          <td className="py-1.5 px-3 text-end tabular-nums hidden sm:table-cell" style={{ color: '#475569' }}>
                            {row.share}%
                          </td>
                          <td className="py-1.5 px-3 text-end tabular-nums font-semibold hidden sm:table-cell" style={{
                            color: row.delta === null || row.delta === 0 ? '#64748b' : row.delta > 0 ? '#047857' : '#be123c',
                          }} dir="ltr">
                            {row.delta === null ? '—' : row.delta > 0 ? `+${row.delta}` : String(row.delta)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {selectedDay && data && data.visitors === 0 && !dayLoading && (
            <div className="p-6 text-center text-sm" style={{ ...INNER, color: '#475569' }}>
              {t(`لا توجد زيارات مسجّلة في يوم ${selectedDay}.`, `No visits recorded on ${selectedDay}.`)}
            </div>
          )}

          {data && data.visitors > 0 && searches && (
            <div className={`space-y-4 transition-opacity ${dayLoading ? 'opacity-60' : ''}`}>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {[
                  [data.visitors.toLocaleString(), selectedDay ? t('زائر في هذا اليوم', 'visitors on this day') : t('زائر (بحسب الأيام)', 'visitors (counted per day)')],
                  [searches.total.toLocaleString(), t('عملية بحث', 'searches')],
                  [`${nothingShare}%`, t('لم تجد شيئاً', 'found nothing')],
                  [searches.openedShare === null ? '—' : `${searches.openedShare}%`, t('فُتحت منها نتيجة', 'opened a result')],
                ].map(([n, l]) => (
                  <div key={l} className="p-4" style={INNER}>
                    <div className="text-2xl font-black tracking-tight" style={{ color: '#0369a1' }}>{n}</div>
                    <div className="text-xs" style={{ color: '#475569' }}>{l}</div>
                  </div>
                ))}
              </div>

              <div className="grid md:grid-cols-2 gap-3">
                <div className="p-4" style={INNER}>
                  <div className="flex items-center gap-1.5 text-sm font-bold mb-1" style={{ color: '#1a202c' }}>
                    <SearchX className="h-4 w-4" style={{ color: '#b45309' }} />{t('بحث لم يجد شيئاً — ابدأ من هنا', 'Searches that found nothing — start here')}
                  </div>
                  <p className="text-[11px] mb-2" style={{ color: '#475569' }}>{t('كل بحث هنا يعني كتاباً أو اسماً أو كتابةً ينقص الفهرس أو لا يفهمها البحث.', 'Each one is a book, a name or a spelling the catalogue lacks or the search does not understand.')}</p>
                  {data.nothingFound.length === 0 ? <p className="text-xs" style={{ color: '#475569' }}>{t('لا شيء. كل بحث وجد نتائج.', 'None. Every search found something.')}</p> : (
                    <ul className="space-y-1">
                      {data.nothingFound.map((s) => (
                        <li key={s.query} className="flex justify-between gap-3 text-sm" style={{ color: '#1e293b' }}>
                          <span dir="auto" className="truncate">{s.query}</span>
                          <span className="text-xs tabular-nums shrink-0" style={{ color: '#475569' }}>{s.times}× · {scriptLabel(s.script)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <div className="p-4" style={INNER}>
                  <div className="flex items-center gap-1.5 text-sm font-bold mb-1" style={{ color: '#1a202c' }}>
                    <TrendingUp className="h-4 w-4" style={{ color: '#0369a1' }} />{t('الأكثر بحثاً', 'Searched most')}
                  </div>
                  <p className="text-[11px] mb-2" style={{ color: '#475569' }}>{t('وكم مرة فُتحت نتيجة، وأفضل ترتيب بلغه ما فُتح.', 'How often a result was opened, and the best place of one that was.')}</p>
                  {data.topSearches.length === 0 ? <p className="text-xs" style={{ color: '#475569' }}>—</p> : (
                    <ul className="space-y-1">
                      {data.topSearches.map((s) => (
                        <li key={s.query} className="flex justify-between gap-3 text-sm" style={{ color: '#1e293b' }}>
                          <span dir="auto" className="truncate">{s.query}</span>
                          <span className="text-xs tabular-nums shrink-0" style={{ color: '#475569' }}>
                            {s.times}× · {s.results} {t('نتيجة', 'results')} · {s.openedShare}%{s.bestRank ? ` · #${s.bestRank}` : ''}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {data.depth && (
                <div className="grid grid-cols-3 gap-3">
                  {[
                    [String(data.depth.avgPages), t('صفحة في الزيارة', 'pages per visit')],
                    [`${data.depth.onePageShare}%`, t('نظروا إلى صفحة واحدة فقط', 'looked at one page only')],
                    [data.depth.avgSeconds ? minutes(data.depth.avgSeconds) : '—', t('مدة الزيارة (المتوسط)', 'time on the site (average)')],
                  ].map(([n, l]) => (
                    <div key={l} className="p-4" style={INNER}>
                      <div className="text-xl font-black tracking-tight" style={{ color: '#0369a1' }}>{n}</div>
                      <div className="text-xs" style={{ color: '#475569' }}>{l}</div>
                    </div>
                  ))}
                </div>
              )}

              {(data.searchLoad || []).length > 0 && (
                <div className="p-4" style={INNER}>
                  <div className="text-sm font-bold" style={{ color: '#1a202c' }}>{t('من يستعمل البحث: قرّاء أم برامج؟', 'Who uses the search: readers or programs?')}</div>
                  <div className="text-xs mb-2" style={{ color: '#475569' }}>{t('عدّ فقط، لا يُمنع أحد.', 'Counting only; nobody is refused.')}</div>
                  <ul className="grid sm:grid-cols-2 gap-x-6 gap-y-1">
                    {(data.searchLoad || []).map((r) => (
                      <li key={`${r.caller}|${r.door}`} className="flex justify-between gap-3 text-sm" style={{ color: '#1e293b' }}>
                        <span>
                          {r.caller === 'browser' ? t('متصفح', 'Browser') : r.caller === 'robot' ? t('برنامج يعرّف نفسه', 'Program that says so') : t('بلا اسم', 'No name given')}
                          {' · '}{r.door === 'catalogue' ? t('الفهرس', 'catalogue') : r.door === 'search' ? t('واجهة البحث', 'search API') : r.door === 'authorities' ? t('الأسماء', 'names') : 'SPARQL'}
                        </span>
                        <span className="text-xs tabular-nums shrink-0" style={{ color: '#475569' }}>
                          {r.searches}×{r.fast ? ` · ${r.fast} ${t('أسرع من إنسان', 'faster than a person')}` : ''}{r.long ? ` · ${r.long} ${t('طويلة جداً', 'too long')}` : ''}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {(data.actions || []).length > 0 && (
                <div className="p-4" style={INNER}>
                  <div className="text-sm font-bold mb-2" style={{ color: '#1a202c' }}>{t('ماذا يفعلون في الكتب', 'What readers do')}</div>
                  <ul className="grid sm:grid-cols-2 gap-x-6 gap-y-1">
                    {(data.actions || []).map((a) => (
                      <li key={a.action} className="flex justify-between gap-3 text-sm" style={{ color: '#1e293b' }}>
                        <span>{actionLabel(a.action)}</span>
                        <span className="text-xs tabular-nums" style={{ color: '#475569' }}>{a.visitors} {t('زائر', 'visitors')} · {a.times}×</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <Bars title={t('الجهاز', 'Device')} rows={entries(data.devices)} total={sum(data.devices)} label={deviceLabel} />
                <Bars title={t('لغة الصفحة', 'Page language')} rows={entries(data.languages)} total={sum(data.languages)} label={(k) => langNames?.of(k) || k} />
                <Bars title={t('خط البحث', 'Script searched in')} rows={entries(data.scripts)} total={sum(data.scripts)} label={scriptLabel} />
                <Bars title={t('أول صفحة', 'First page opened')} rows={entries(data.entries)} total={sum(data.entries)} label={entryLabel} />
                <Bars title={t('البلد', 'Country')} rows={data.countries.map((c) => [c.country, c.visitors] as [string, number])} total={data.visitors}
                  label={(k) => (k === 'ZZ' ? t('غير معروف', 'Unknown') : names?.of(k) || k)} />
                <Bars title={t('لغة المتصفح', 'Browser language')} rows={data.browserLanguages.map((c) => [c.lang, c.visitors] as [string, number])} total={data.visitors} label={(k) => langNames?.of(k) || k} />
                <Bars title={t('من أين جاؤوا', 'Where they came from')} rows={data.sources.map((c) => [c.source, c.visitors] as [string, number])} total={data.visitors} label={sourceLabel} />
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default OpacInsightsCard;
