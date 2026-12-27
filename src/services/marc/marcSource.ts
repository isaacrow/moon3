/**
 * What Moon remembers about a record that came in as MARC: the MARC itself, as it arrived, and what Moon could not
 * carry. Kept in the record's metadata (`marcSource`) through every later save, and shown only to cataloguers: a
 * library's own MARC can hold prices, staff notes and other things that are not for the public.
 */
import type { MarcRecord } from './marcRecord';
import { isControl, toMrk } from './marcRecord';
import { MAPPED, marcToBibframe, type ImportedMarcRecord } from './marcToBibframe';
import { roundTrip } from './marcRoundTrip';

export interface MarcReport {
  /** What does not come back when the record is exported again, in short lines ("300 $e: 1 map"). */
  lost: string[];
  /** Fields Moon keeps and exports, but does not describe in BIBFRAME (tag numbers). */
  marcOnly: string[];
}
export interface MarcSource extends MarcReport {
  /** The record as it arrived, as MarcEdit text (.mrk). */
  mrk: string;
  file?: string;
  at: string;
}
export type ImportedWithSource = ImportedMarcRecord & { source: MarcRecord };

/** A MARC record read into Moon's shapes, with the record it came from. */
export const readImport = (r: MarcRecord): ImportedWithSource => ({ ...marcToBibframe(r), source: r });

export function marcReport(r: MarcRecord): MarcReport {
  const marcOnly = [...new Set(r.fields.filter((f) => !isControl(f) && !MAPPED.test(f.tag)).map((f) => f.tag))].sort();
  let lost: string[];
  try {
    lost = roundTrip(r).issues.map((i) => {
      const where = `${i.tag}${i.code === 'ind1' ? ' first indicator' : i.code ? ` $${i.code}` : ''}`;
      return i.kind === 'changed' ? `${where}: ${i.before} → ${i.after}` : `${where}${i.before ? `: ${i.before}` : ''}`;
    });
  } catch {
    lost = ['*'];
  }
  return { lost, marcOnly };
}

export function marcSourceOf(r: MarcRecord, file?: string, now = new Date()): MarcSource {
  return { mrk: toMrk(r), ...(file ? { file } : {}), at: now.toISOString(), ...marcReport(r) };
}
