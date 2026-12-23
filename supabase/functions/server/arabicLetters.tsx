/**
 * Persian and Urdu keyboards type letters that look like Arabic ones but are other characters: ک for ك, ی for ي,
 * ہ ھ ە for ه. "کتاب" and "كتاب" look the same and never matched. Every comparison in Moon passes its text through
 * this first (search, names, work grouping, duplicate checks); the stored text is never changed. The database's
 * moon_normalize does the same (20261224090000_persian_letters.sql). Letters that differ in Arabic too (پ چ گ ژ)
 * are left alone. No imports, so the page, the server and the tests share it.
 */
export function arabicLetters(s: string): string {
  return s.replace(/[\u06A9\u06AA]/g, 'ك').replace(/[\u06CC\u06CD\u06D0]/g, 'ي').replace(/[\u06BE\u06C0\u06C1\u06C2\u06D5]/g, 'ه').replace(/\u06C3/g, 'ة');
}
