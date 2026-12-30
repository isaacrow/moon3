/** From a book of the PDF library to a Moon record: an unsaved draft with the title its file carries, for a cataloguer to complete. */
import { readImport } from './marc/marcSource';
import { toMoonRecord } from './marc/marcBatch';
import { generateRecordId } from './uriMintingService';
import { materialById, materialMetadata, materialStart } from '../app/utils/materialTypes';

/** The kinds of the library beside Moon's own kinds of material. */
const KINDS: Record<string, string> = { manuscripts: 'manuscript', maps: 'map', newspapers: 'journal', journals: 'journal', stamps: 'stamp', artwork: 'picture' };

export function libraryDraft(b: { file: string; title: string; category: string }, cataloger = '', id = generateRecordId()) {
  const title = b.title.trim() || b.file;
  const record: any = toMoonRecord(readImport({ leader: '00000nam a2200000 i 4500', fields: [{ tag: '245', ind1: '0', ind2: '0', subfields: [['a', title]] }] } as any), id, cataloger, 'PDF library');
  const kind = materialById(KINDS[b.category]) || materialById('book')!;
  const start = materialStart(kind, 'electronic');
  record.work = { ...record.work, ...start.work };
  record.instance = { ...record.instance, ...start.instance };
  record.metadata = { ...record.metadata, templateId: kind.templateId, catalogingInterface: 'PDF library', resourceType: kind.en, ...materialMetadata(kind, 'electronic'), pdfLibrary: { file: b.file } };
  return record;
}
