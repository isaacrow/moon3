// Persian and Urdu letters that look like Arabic ones are read as the Arabic ones, everywhere Moon compares text.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { arabicLetters } from '../supabase/functions/server/arabicLetters.tsx';
import { fold, matchWork } from '../supabase/functions/server/searchCore.tsx';
import { foldArabic } from '../supabase/functions/server/arabicNames.tsx';
import { nameWords } from '../supabase/functions/server/linkChecker.tsx';
import { nameTokens } from '../supabase/functions/server/nameTokens.tsx';
import { normalizeArabic } from '../supabase/functions/server/opacWork.tsx';
import { normalizeName } from '../supabase/functions/server/reconcile.tsx';
import { words } from '../supabase/functions/server/subjectFinder.tsx';
import { crossKey, crossKeys } from '../supabase/functions/server/crossScript.tsx';

test('look-alike letters become the Arabic ones; letters that differ stay', () => {
  assert.equal(arabicLetters('کتاب علی'), 'كتاب علي');
  assert.equal(arabicLetters('فقہ'), 'فقه');
  assert.equal(arabicLetters('پچگژ'), 'پچگژ');
});

test('every comparison in Moon agrees', () => {
  const persian = 'کتاب الوردی', arabic = 'كتاب الوردي';
  for (const [name, f] of Object.entries({ fold, foldArabic, nameWords, nameTokens, normalizeArabic, normalizeName, words, crossKeys: (s: string) => [...crossKeys(s)], crossKey } as Record<string, (s: string) => unknown>)) {
    assert.deepEqual(f(persian), f(arabic), name);
  }
});

test('small words and a joined "عبد ال" do not hide a book', () => {
  const book = { title: 'الشعر العربي', primaryCreator: { name: 'ابن خلدون، عبد الرحمن' }, subjects: [{ label: 'فلسطين' }] };
  assert.ok(matchWork(book, 'الشعر العربي في فلسطين'));
  assert.ok(matchWork(book, 'عبدالرحمن ابن خلدون'));
  assert.ok(matchWork(book, 'عبد الرحمن'));
  assert.equal(matchWork(book, 'في عن'), null, 'small words alone find nothing');
});
