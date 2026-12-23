import test from 'node:test';
import assert from 'node:assert/strict';
import { parseVisitDay, visitDay, visitFrom, isBot } from '../supabase/functions/server/opacVisits.tsx';
import { summarizeVisitDays, pickAxisTicks, VISIT_RANGES } from '../src/app/components/OpacVisitsCard.tsx';

test('parseVisitDay accepts real YYYY-MM-DD calendar dates and rejects invalid ones', () => {
  assert.equal(parseVisitDay('2026-12-09'), '2026-12-09');
  assert.equal(parseVisitDay('2024-02-29'), '2024-02-29');
  assert.equal(parseVisitDay('2026-02-29'), null);
  assert.equal(parseVisitDay('2026-13-01'), null);
  assert.equal(parseVisitDay('2026-12-9'), null);
  assert.equal(parseVisitDay(''), null);
  assert.equal(parseVisitDay(undefined), null);
});

test('visitFrom, visitDay, and isBot preserve existing visitor counting rules', () => {
  assert.equal(visitDay(new Date('2026-12-09T21:30:00Z')), '2026-12-10');
  assert.deepEqual(visitFrom({ kind: 'search', ref: '  Baghdad  History ' }), {
    kind: 'search',
    ref: 'baghdad history',
    path: 'search|baghdad history',
  });
  assert.equal(isBot('Googlebot/2.1'), true);
  assert.equal(isBot('Mozilla/5.0'), false);
});

test('VISIT_RANGES includes ranges beyond 30 days (90, 180, 365)', () => {
  assert.ok(VISIT_RANGES.includes(30));
  assert.ok(VISIT_RANGES.includes(90));
  assert.ok(VISIT_RANGES.includes(180));
  assert.ok(VISIT_RANGES.includes(365));
});

test('summarizeVisitDays computes last-30 subtotal, active days, peak day, and per-day metrics newest-first', () => {
  const days = Array.from({ length: 40 }, (_, i) => {
    const d = new Date(Date.UTC(2026, 9, 1 + i)).toISOString().slice(0, 10);
    if (i === 5) return { day: d, visitors: 20, views: 50 };
    if (i === 38) return { day: d, visitors: 4, views: 10 };
    if (i === 39) return { day: d, visitors: 10, views: 25 };
    return { day: d, visitors: 0, views: 0 };
  });
  const s = summarizeVisitDays(days);
  assert.deepEqual(s.last30, { visitors: 14, views: 35 });
  assert.equal(s.activeDays, 3);
  assert.equal(s.peakDay?.visitors, 20);
  assert.equal(s.rowsDesc[0].day, days[39].day);
  assert.equal(s.rowsDesc[0].pagesPerVisitor, 2.5);
  assert.equal(s.rowsDesc[0].deltaVisitors, 6);
  assert.equal(s.rowsDesc[39].deltaVisitors, null);
  assert.equal(s.rowsDesc[39].pagesPerVisitor, null);
});

test('pickAxisTicks returns first, intermediate, and last dates without duplicates', () => {
  const days = Array.from({ length: 90 }, (_, i) => ({
    day: new Date(Date.UTC(2026, 8, 1 + i)).toISOString().slice(0, 10),
    visitors: i,
    views: i * 2,
  }));
  const ticks = pickAxisTicks(days, 4);
  assert.equal(ticks.length, 4);
  assert.equal(ticks[0], days[0].day);
  assert.equal(ticks[ticks.length - 1], days[89].day);
  assert.deepEqual(pickAxisTicks([]), []);
  assert.deepEqual(pickAxisTicks([days[0]]), [days[0].day]);
});

import { stepInsightDay } from '../src/app/components/OpacInsightsCard.tsx';

test('stepInsightDay steps across active days or all days in chronological order', () => {
  const days = [
    { day: '2026-12-01', visitors: 0 },
    { day: '2026-12-02', visitors: 3 },
    { day: '2026-12-03', visitors: 0 },
    { day: '2026-12-04', visitors: 5 },
    { day: '2026-12-05', visitors: 0 },
  ];
  assert.equal(stepInsightDay(days, null, 'prev', true), '2026-12-04');
  assert.equal(stepInsightDay(days, '2026-12-04', 'prev', true), '2026-12-02');
  assert.equal(stepInsightDay(days, '2026-12-02', 'prev', true), null);
  assert.equal(stepInsightDay(days, '2026-12-02', 'next', true), '2026-12-04');
  assert.equal(stepInsightDay(days, '2026-12-04', 'next', true), null);
  // Stepping across all days includes empty days
  assert.equal(stepInsightDay(days, '2026-12-04', 'prev', false), '2026-12-03');
  assert.equal(stepInsightDay(days, '2026-12-04', 'next', false), '2026-12-05');
  // Stepping from an empty day while activeOnly is true jumps to the nearest active neighbour
  assert.equal(stepInsightDay(days, '2026-12-03', 'prev', true), '2026-12-02');
  assert.equal(stepInsightDay(days, '2026-12-03', 'next', true), '2026-12-04');
});
