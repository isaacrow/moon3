// The PDF library as a part of Moon: it opens whole, in its own design, its books become unsaved drafts, and it is a project
// apart from the manuscripts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DOOR_VERSION, stateOf, type LibraryHello } from '../src/app/utils/pdfLibrary';
import { libraryDraft } from '../src/services/libraryRecord';

const hello = (o: Partial<LibraryHello>): LibraryHello => ({ version: DOOR_VERSION, running: true, books: 1, read: 1, scanning: false, categories: [], ...o });

test('the door says whether the library behind it is running', () => {
  assert.equal(stateOf(null), 'away');
  assert.equal(stateOf(hello({})), 'here');
  assert.equal(stateOf(hello({ running: false })), 'asleep');
  assert.equal(stateOf(hello({ version: 0 })), 'old');
});

test('a book becomes an unsaved, linked draft of its own kind that remembers its file', () => {
  const d = libraryDraft({ file: '12 - الأم.pdf', title: 'الأم', category: 'books' }, 'zed', 'abc123');
  assert.equal(d.work['bf:hasInstance']['@id'], d.instance['@id']);
  assert.match(JSON.stringify(d.instance['bf:title'] ?? d.work['bf:title']), /الأم/);
  assert.equal(d.metadata.materialType, 'book');
  assert.equal(d.metadata.carrierKind, 'electronic');
  assert.deepEqual(d.metadata.pdfLibrary, { file: '12 - الأم.pdf' });
  assert.match(JSON.stringify(d.instance['bf:carrier']), /carriers\/cr/);
  assert.equal(libraryDraft({ file: 'm.pdf', title: 'm', category: 'maps' }).metadata.templateId, 'map');
  assert.equal(libraryDraft({ file: 'm.pdf', title: 'm', category: 'journals' }).metadata.materialType, 'journal');
});

test('the library is apart from the manuscripts, and its door cannot change it', () => {
  const door = readFileSync('pdf-library/door.py', 'utf8');
  for (const path of door.match(/"\/api\/[a-z_]+"/g)!) assert.ok(['"/api/documents_status"', '"/api/search_words"', '"/api/render_highlight"'].includes(path), path);
  for (const f of ['src/app/utils/pdfLibrary.ts', 'src/app/components/library/LibrarySearchHits.tsx', 'src/services/libraryRecord.ts'])
    assert.doesNotMatch(readFileSync(f, 'utf8'), /manuscriptReader|\/reader\//, f);
  assert.match(readFileSync('vite.config.ts', 'utf8'), /'pdf-library'/);
});
