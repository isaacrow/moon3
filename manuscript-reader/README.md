# Moon Manuscripts: the manuscript reader

Reads photos of Arabic, Persian and Ottoman manuscripts, learns from corrections, searches the words inside the pages, answers questions from them, translates them, and makes new pages in the hands of real scribes. In Moon it opens under **Manuscripts → Manuscript reader** (`/manuscripts/?tab=reader`).

It runs on its owner's Windows PC, not on mooon.site. This folder holds the code only. The pictures, the readings and the trained models are not in the repository.

## Put it on another PC

1. On the PC that has it, plug in a disk with at least 75 GB free and double-click `Copy to another PC.bat`. It copies the pictures, books, trained reader, Python and language models into one folder. Running it again copies only what changed.
2. Copy that folder to the other PC, anywhere.
3. Double-click `Moon.bat`. Nothing needs installing.

The other PC needs 64-bit Windows 10 or 11 and 16 GB of memory. An NVIDIA card with 8 GB makes it fast; without one it works, but slowly. The Discord or Telegram link does not travel with the folder: connect it again with its `.bat` file.

## For developers

- `reader/` is the Python server (port 8790), `app/` the page, `tools/` the jobs, `tests/` the tests (they need the data).
- `app/opening.js` is Moon's sign-in opening, built from `src/reader-opening/` by `node scripts/build-reader-opening.mjs`.
- `sh scripts/sync-reader.sh <working folder>` brings the code here from the folder it is worked on in.
