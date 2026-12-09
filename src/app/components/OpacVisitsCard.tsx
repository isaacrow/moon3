/**
 * The Super Admin dashboard's "OPAC visitors" card: how many readers opened the public catalogue today, in the last 7,
 * 30, 90, 180 or 365 days, an interactive daily bar chart, a day-by-day breakdown table, and what they read and
 * searched for most (for the whole period or for any clicked day). From the edge function's /opac/visits.
 * A visitor is counted once a day (the server keeps no address); robots and signed-in staff are not counted.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Eye, RefreshCw, Users, Search, BookOpen, CalendarDays, ChevronDown, ChevronUp, X } from 'lucide-react';
import { moonFetch } from '../utils/moonApi';

export interface VisitCount { visitors: number; views: number }
export interface VisitDayRow extends VisitCount { day: string }
export interface VisitStats {
  today: VisitCount;
  week: VisitCount;
  period: VisitCount & { days: number };
  days: VisitDayRow[];
  topRecords: Array<{ id: string; title: string } & VisitCount>;
  topSearches: Array<{ query: string } & VisitCount>;
  topEntities: Array<{ kind: string; key: string } & VisitCount>;
}

export const VISIT_RANGES = [30, 90, 180, 365] as const;
export type VisitRange = typeof VISIT_RANGES[number];

export interface DaySummaryRow extends VisitDayRow {
  pagesPerVisitor: number | null;
  deltaVisitors: number | null;
}

/** Derives the last-30-days subtotal, active day count, peak day, and per-day metrics (newest first) from daily rows. */
export function summarizeVisitDays(days: VisitDayRow[]): {
  last30: VisitCount;
  activeDays: number;
  peakDay: VisitDayRow | null;
  rowsDesc: DaySummaryRow[];
} {
  const recent30 = days.slice(-30);
  const last30 = recent30.reduce(
    (acc, d) => ({ visitors: acc.visitors + d.visitors, views: acc.views + d.views }),
    { visitors: 0, views: 0 },
  );
  let activeDays = 0;
  let peakDay: VisitDayRow | null = null;
  const enriched: DaySummaryRow[] = days.map((d, i) => {
    if (d.visitors > 0 || d.views > 0) activeDays += 1;
    if (!peakDay || d.visitors > peakDay.visitors || (d.visitors === peakDay.visitors && d.views > peakDay.views)) {
      peakDay = d;
    }
    const prev = i > 0 ? days[i - 1] : null;
    return {
      ...d,
      pagesPerVisitor: d.visitors > 0 ? Number((d.views / d.visitors).toFixed(1)) : null,
      deltaVisitors: prev ? d.visitors - prev.visitors : null,
    };
  });
  return { last30, activeDays, peakDay, rowsDesc: enriched.reverse() };
}

/** Picks evenly spaced YYYY-MM-DD labels across the chart axis (always including first and last). */
export function pickAxisTicks(days: VisitDayRow[], count = 4): string[] {
  if (days.length === 0) return [];
  if (days.length === 1) return [days[0].day];
  const n = Math.min(count, days.length);
  const indices = new Set<number>();
  for (let i = 0; i < n; i++) {
    indices.add(Math.round((i * (days.length - 1)) / (n - 1)));
  }
  return [...indices].sort((a, b) => a - b).map((i) => days[i].day);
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

const GLASS: React.CSSProperties = {
  background: 'rgba(255, 255, 255, 0.58)',
  borderRadius: '28px',
  boxShadow: '0 20px 50px -10px rgba(15, 23, 42, 0.08), inset 0 1px 1px 0 rgba(255, 255, 255, 0.9)',
  backdropFilter: 'blur(24px) saturate(160%)',
  WebkitBackdropFilter: 'blur(24px) saturate(160%)',
  border: '1px solid rgba(255, 255, 255, 0.78)',
};

const INNER: React.CSSProperties = {
  background: 'rgba(255, 255, 255, 0.48)',
  borderRadius: '18px',
  border: '1px solid rgba(255, 255, 255, 0.85)',
};

function Stat({ label, count, isAr, accent }: { label: string; count: VisitCount; isAr: boolean; accent?: boolean }) {
  return (
    <div className="flex-1 min-w-[130px]">
      <div className="text-xs font-semibold" style={{ color: '#334155' }}>{label}</div>
      <div className="text-3xl font-black tracking-tight tabular-nums" style={{ color: accent ? '#0c4a6e' : '#0369a1' }}>
        {count.visitors.toLocaleString()}
      </div>
      <div className="text-xs" style={{ color: '#475569' }}>
        {isAr ? `زائر · ${count.views.toLocaleString()} صفحة` : `visitors · ${count.views.toLocaleString()} pages`}
      </div>
    </div>
  );
}

export function OpacVisitsCard({ isAr }: { isAr: boolean }) {
  const [range, setRange] = useState<VisitRange>(90);
  const [stats, setStats] = useState<VisitStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // Day-by-day interaction: hover previews a day; clicking pins a day and fetches that day's top items.
  const [hoveredDay, setHoveredDay] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [dayDetail, setDayDetail] = useState<VisitStats | null>(null);
  const [dayLoading, setDayLoading] = useState(false);
  const [showTable, setShowTable] = useState(true);
  const [activeOnly, setActiveOnly] = useState(true);

  const rangeLabel = (d: VisitRange) => {
    if (d === 365) return isAr ? 'سنة' : '1y';
    return isAr ? `${d} يوماً` : `${d}d`;
  };

  const load = useCallback(async (days: VisitRange) => {
    setLoading(true);
    try {
      const res = await moonFetch<VisitStats & { error?: string }>(`/opac/visits?days=${days}`);
      if (res.ok) {
        setStats(res.data);
        setError(null);
      } else {
        setError(res.data?.error || `Error ${res.status}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setSelectedDay(null);
    setDayDetail(null);
    load(range);
  }, [range, load]);

  const summary = useMemo(() => summarizeVisitDays(stats?.days || []), [stats]);
  const dayMap = useMemo(() => new Map((stats?.days || []).map((d) => [d.day, d])), [stats]);
  const rowMap = useMemo(() => new Map(summary.rowsDesc.map((r) => [r.day, r])), [summary]);

  // Fetch single-day breakdown (top books, searches, entities) when the admin clicks a day with visits.
  useEffect(() => {
    if (!selectedDay) { setDayDetail(null); setDayLoading(false); return; }
    const row = dayMap.get(selectedDay);
    if (!row || (row.visitors === 0 && row.views === 0)) {
      setDayDetail({
        today: { visitors: 0, views: 0 },
        week: { visitors: 0, views: 0 },
        period: { days: 1, visitors: 0, views: 0 },
        days: [{ day: selectedDay, visitors: 0, views: 0 }],
        topRecords: [],
        topSearches: [],
        topEntities: [],
      });
      setDayLoading(false);
      return;
    }
    let alive = true;
    setDayLoading(true);
    moonFetch<VisitStats & { error?: string }>(`/opac/visits?day=${encodeURIComponent(selectedDay)}`)
      .then((res) => {
        if (!alive) return;
        if (res.ok) setDayDetail(res.data);
        else setDayDetail(null);
      })
      .catch(() => { if (alive) setDayDetail(null); })
      .finally(() => { if (alive) setDayLoading(false); });
    return () => { alive = false; };
  }, [selectedDay, dayMap]);

  const toggleDay = (day: string) => setSelectedDay((cur) => (cur === day ? null : day));

  const peak = Math.max(1, ...(stats?.days || []).map((d) => d.visitors));
  const ticks = useMemo(() => pickAxisTicks(stats?.days || [], 4), [stats]);
  const focusedKey = hoveredDay || selectedDay || summary.peakDay?.day || stats?.days[stats.days.length - 1]?.day || null;
  const focusedRow = focusedKey ? rowMap.get(focusedKey) || null : null;

  const visibleTableRows = useMemo(() => {
    if (!activeOnly) return summary.rowsDesc;
    const active = summary.rowsDesc.filter((r) => r.visitors > 0 || r.views > 0);
    return active.length > 0 ? active : summary.rowsDesc;
  }, [summary.rowsDesc, activeOnly]);

  const activeTopRecords = selectedDay && dayDetail ? dayDetail.topRecords : stats?.topRecords || [];
  const activeTopSearches = selectedDay && dayDetail ? dayDetail.topSearches : stats?.topSearches || [];
  const activeTopEntities = selectedDay && dayDetail ? dayDetail.topEntities : stats?.topEntities || [];

  const barGapClass = range > 180 ? 'gap-[1px]' : range > 60 ? 'gap-[2px]' : 'gap-[3px]';

  return (
    <div className="p-6" style={GLASS}>
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2 text-base font-bold" style={{ color: '#0f172a' }}>
          <Eye className="h-5 w-5" style={{ color: '#0369a1' }} />
          {isAr ? 'زوار الفهرس العام (OPAC)' : 'OPAC visitors'}
        </div>
        <div className="flex items-center gap-2">
          <div
            className="inline-flex items-center rounded-full p-0.5"
            style={{ background: 'rgba(15, 23, 42, 0.08)' }}
            role="group"
            aria-label={isAr ? 'الفترة الزمنية' : 'Time range'}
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
                  style={active
                    ? { background: '#0369a1', color: '#ffffff' }
                    : { color: '#334155', background: 'transparent' }}
                >
                  {rangeLabel(d)}
                </button>
              );
            })}
          </div>
          <button
            type="button"
            onClick={() => load(range)}
            disabled={loading}
            className="p-2 rounded-full hover:bg-white/60 transition-colors disabled:opacity-50"
            title={isAr ? 'تحديث' : 'Refresh'}
            aria-label={isAr ? 'تحديث' : 'Refresh'}
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} style={{ color: '#334155' }} />
          </button>
        </div>
      </div>

      {error && !stats && <div className="text-sm" style={{ color: '#be123c' }}>{isAr ? 'تعذرت قراءة الزيارات: ' : 'Could not read the visits: '}{error}</div>}
      {!error && !stats && <div className="text-sm" style={{ color: '#475569' }}>{isAr ? 'جارٍ القراءة…' : 'Reading…'}</div>}

      {stats && (
        <>
          <div className="flex flex-wrap gap-5 mb-4">
            <Stat label={isAr ? 'اليوم' : 'Today'} count={stats.today} isAr={isAr} />
            <Stat label={isAr ? 'آخر 7 أيام' : 'Last 7 days'} count={stats.week} isAr={isAr} />
            <Stat
              label={isAr ? 'آخر 30 يوماً' : 'Last 30 days'}
              count={stats.period.days > 30 ? summary.last30 : stats.period}
              isAr={isAr}
            />
            {stats.period.days > 30 && (
              <Stat
                label={stats.period.days >= 365
                  ? (isAr ? 'آخر سنة (365 يوماً)' : 'Last year (365 days)')
                  : (isAr ? `آخر ${stats.period.days} يوماً` : `Last ${stats.period.days} days`)}
                count={stats.period}
                isAr={isAr}
                accent
              />
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs mb-2" style={{ color: '#334155' }}>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              {focusedRow ? (
                <>
                  <span className="font-bold tabular-nums" style={{ color: '#0f172a' }}>
                    {focusedRow.day}
                    {formatWeekday(focusedRow.day, isAr) ? ` · ${formatWeekday(focusedRow.day, isAr)}` : ''}
                  </span>
                  <span className="font-bold tabular-nums" style={{ color: '#0369a1' }}>
                    {focusedRow.visitors.toLocaleString()} {isAr ? 'زائر' : 'visitors'}
                  </span>
                  <span className="tabular-nums" style={{ color: '#334155' }}>
                    {focusedRow.views.toLocaleString()} {isAr ? 'صفحة' : 'pages'}
                  </span>
                  {focusedRow.pagesPerVisitor !== null && (
                    <span className="tabular-nums" style={{ color: '#475569' }}>
                      {focusedRow.pagesPerVisitor} {isAr ? 'صفحة/زائر' : 'pages/vis.'}
                    </span>
                  )}
                </>
              ) : null}
            </div>
            <div className="flex items-center gap-3 text-[11px]" style={{ color: '#475569' }}>
              <span>
                {isAr
                  ? `${summary.activeDays} يوم نشط من ${stats.days.length}`
                  : `${summary.activeDays} active of ${stats.days.length} days`}
              </span>
              {summary.peakDay && summary.peakDay.visitors > 0 && (
                <span className="tabular-nums">
                  {isAr ? `الذروة: ${summary.peakDay.visitors}` : `Peak: ${summary.peakDay.visitors}`}
                </span>
              )}
            </div>
          </div>

          <div
            className={`flex items-end ${barGapClass} h-28 mb-1`}
            role="group"
            aria-label={isAr ? 'الزوار كل يوم' : 'Visitors each day'}
            dir="ltr"
            onMouseLeave={() => setHoveredDay(null)}
          >
            {stats.days.map((d) => {
              const isSelected = selectedDay === d.day;
              const isHovered = hoveredDay === d.day;
              const heightPct = Math.max(d.visitors ? 7 : 3, (100 * d.visitors) / peak);
              return (
                <button
                  key={d.day}
                  type="button"
                  onMouseEnter={() => setHoveredDay(d.day)}
                  onFocus={() => setHoveredDay(d.day)}
                  onClick={() => toggleDay(d.day)}
                  aria-pressed={isSelected}
                  aria-label={`${d.day}: ${d.visitors} ${isAr ? 'زائر' : 'visitors'}, ${d.views} ${isAr ? 'صفحة' : 'pages'}`}
                  title={`${d.day}: ${d.visitors} ${isAr ? 'زائر' : 'visitors'}, ${d.views} ${isAr ? 'صفحة' : 'pages'}`}
                  className="flex-1 min-w-0 h-full flex items-end p-0 border-0 bg-transparent cursor-pointer focus:outline-none"
                >
                  <span
                    className="w-full rounded-t transition-colors"
                    style={{
                      height: `${heightPct}%`,
                      background: isSelected
                        ? '#0c4a6e'
                        : isHovered
                          ? '#0284c7'
                          : d.visitors
                            ? '#0369a1'
                            : 'rgba(15, 23, 42, 0.14)',
                      boxShadow: isSelected ? '0 0 0 2px rgba(255,255,255,0.9)' : undefined,
                    }}
                  />
                </button>
              );
            })}
          </div>
          <div className="flex justify-between text-[11px] font-medium tabular-nums mb-4" style={{ color: '#475569' }} dir="ltr">
            {ticks.map((day) => <span key={day}>{day}</span>)}
          </div>

          {/* Day-by-day breakdown table */}
          <div className="mb-5 overflow-hidden" style={INNER}>
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-white/60">
              <button
                type="button"
                onClick={() => setShowTable((v) => !v)}
                className="flex items-center gap-2 text-xs font-bold"
                style={{ color: '#0f172a' }}
                aria-expanded={showTable}
              >
                <CalendarDays className="h-4 w-4" style={{ color: '#0369a1' }} />
                <span>{isAr ? 'التفاصيل يوماً بيوم' : 'Day-by-day info'}</span>
                <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold tabular-nums" style={{ background: 'rgba(3, 105, 161, 0.12)', color: '#0369a1' }}>
                  {visibleTableRows.length} / {stats.days.length}
                </span>
                {showTable ? <ChevronUp className="h-3.5 w-3.5" style={{ color: '#475569' }} /> : <ChevronDown className="h-3.5 w-3.5" style={{ color: '#475569' }} />}
              </button>
              {showTable && (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setActiveOnly((v) => !v)}
                    className="px-2.5 py-1 rounded-full text-[11px] font-semibold transition-colors"
                    style={activeOnly
                      ? { background: 'rgba(3, 105, 161, 0.14)', color: '#0c4a6e' }
                      : { background: 'rgba(15, 23, 42, 0.08)', color: '#334155' }}
                  >
                    {activeOnly
                      ? (isAr ? 'الأيام النشطة فقط · عرض الكل' : 'Active days only · Show all')
                      : (isAr ? 'كل الأيام · إخفاء الصفرية' : 'All days · Hide empty')}
                  </button>
                </div>
              )}
            </div>

            {showTable && (
              <div className="max-h-64 overflow-y-auto">
                <table className="w-full text-xs border-collapse">
                  <thead className="sticky top-0 z-10" style={{ background: 'rgba(241, 245, 249, 0.92)', backdropFilter: 'blur(8px)' }}>
                    <tr style={{ color: '#334155' }}>
                      <th className="py-2 px-3 text-start font-bold">{isAr ? 'اليوم' : 'Day'}</th>
                      <th className="py-2 px-3 text-start font-bold">{isAr ? 'الزوار' : 'Visitors'}</th>
                      <th className="py-2 px-3 text-end font-bold">{isAr ? 'الصفحات' : 'Pages'}</th>
                      <th className="py-2 px-3 text-end font-bold hidden sm:table-cell">{isAr ? 'صفحة/زائر' : 'Pages/vis.'}</th>
                      <th className="py-2 px-3 text-end font-bold hidden sm:table-cell">{isAr ? 'عن اليوم السابق' : 'vs prev.'}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleTableRows.map((row) => {
                      const isSelected = selectedDay === row.day;
                      const pct = Math.min(100, Math.round((100 * row.visitors) / peak));
                      const wd = formatWeekday(row.day, isAr);
                      return (
                        <tr
                          key={row.day}
                          onClick={() => toggleDay(row.day)}
                          onMouseEnter={() => setHoveredDay(row.day)}
                          onMouseLeave={() => setHoveredDay(null)}
                          className="cursor-pointer transition-colors border-t border-slate-900/5"
                          style={isSelected
                            ? { background: 'rgba(3, 105, 161, 0.16)' }
                            : undefined}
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
                                  <div className="h-full rounded-full" style={{ width: `${Math.max(4, pct)}%`, background: isSelected ? '#0c4a6e' : '#0369a1' }} />
                                )}
                              </div>
                            </div>
                          </td>
                          <td className="py-1.5 px-3 text-end tabular-nums font-medium" style={{ color: '#1e293b' }}>
                            {row.views.toLocaleString()}
                          </td>
                          <td className="py-1.5 px-3 text-end tabular-nums hidden sm:table-cell" style={{ color: '#475569' }}>
                            {row.pagesPerVisitor !== null ? row.pagesPerVisitor : '—'}
                          </td>
                          <td className="py-1.5 px-3 text-end tabular-nums font-semibold hidden sm:table-cell" style={{
                            color: row.deltaVisitors === null || row.deltaVisitors === 0
                              ? '#64748b'
                              : row.deltaVisitors > 0 ? '#047857' : '#be123c',
                          }} dir="ltr">
                            {row.deltaVisitors === null
                              ? '—'
                              : row.deltaVisitors > 0 ? `+${row.deltaVisitors}` : String(row.deltaVisitors)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {selectedDay && (
            <div
              className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 rounded-xl mb-4 text-xs"
              style={{ background: 'rgba(3, 105, 161, 0.14)', color: '#0c4a6e' }}
            >
              <div className="font-bold">
                {isAr
                  ? `عرض قوائم يوم ${selectedDay}${formatWeekday(selectedDay, true) ? ` (${formatWeekday(selectedDay, true)})` : ''}`
                  : `Showing lists for ${selectedDay}${formatWeekday(selectedDay, false) ? ` (${formatWeekday(selectedDay, false)})` : ''}`}
                {dayLoading && (isAr ? ' · جارٍ التحميل…' : ' · Loading…')}
              </div>
              <button
                type="button"
                onClick={() => setSelectedDay(null)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full font-bold transition-colors"
                style={{ background: 'rgba(255, 255, 255, 0.78)', color: '#0f172a' }}
              >
                <X className="h-3.5 w-3.5" />
                {isAr ? `عرض كل الفترة (${stats.period.days} يوماً)` : `Show all ${stats.period.days} days`}
              </button>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5 text-sm">
            <TopList icon={BookOpen} title={isAr ? 'أكثر الكتب قراءة' : 'Most-read records'} empty={isAr ? 'لا شيء بعد' : 'Nothing yet'}
              rows={activeTopRecords.map((r) => ({ key: r.id, label: r.title, n: r.visitors }))} />
            <TopList icon={Search} title={isAr ? 'أكثر عمليات البحث' : 'Top searches'} empty={isAr ? 'لا شيء بعد' : 'Nothing yet'}
              rows={activeTopSearches.map((r) => ({ key: r.query, label: r.query, n: r.visitors }))} />
            <TopList icon={Users} title={isAr ? 'أكثر المؤلفين والموضوعات زيارة' : 'Top authors, subjects, places'} empty={isAr ? 'لا شيء بعد' : 'Nothing yet'}
              rows={activeTopEntities.map((r) => ({ key: `${r.kind}|${r.key}`, label: r.key, n: r.visitors }))} />
          </div>
          <div className="mt-4 text-xs" style={{ color: '#475569' }}>
            {isAr
              ? 'يُعدّ الزائر مرة في اليوم، ولا يُحفظ عنوانه. لا تُعدّ زيارات محركات البحث ولا الموظفين المسجلين. اضغط على أي يوم في الرسم أو الجدول لعرض تفاصيله.'
              : 'A visitor counts once a day and no address is kept. Search-engine robots and signed-in staff are not counted. Click any day in the chart or table to inspect its details.'}
          </div>
        </>
      )}
    </div>
  );
}

function TopList({ icon: Icon, title, rows, empty }: { icon: any; title: string; rows: Array<{ key: string; label: string; n: number }>; empty: string }) {
  return (
    <div>
      <div className="flex items-center gap-1.5 text-xs font-bold mb-2" style={{ color: '#334155' }}><Icon className="h-3.5 w-3.5" /> {title}</div>
      {rows.length === 0 ? (
        <div className="text-xs" style={{ color: '#475569' }}>{empty}</div>
      ) : (
        <ol className="space-y-1">
          {rows.map((r) => (
            <li key={r.key} className="flex justify-between gap-2">
              <span className="truncate" dir="auto" style={{ color: '#1e293b' }}>{r.label}</span>
              <span className="font-semibold shrink-0 tabular-nums" style={{ color: '#0369a1' }}>{r.n}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
