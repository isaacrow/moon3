# PDF library

A project of its own, beside `manuscript-reader/`. The library reads PDF books on its owner's computer, searches their words and answers questions with the page each sentence came from. Moon opens it whole, in its own design, at `/pdf-library/`.

This folder holds the **door**: a small program that lets Moon's own search reach the library on the same computer. The library itself, its books and its settings are not in this repository.

## Start it

1. Start the library (it answers at `http://localhost:8086`).
2. Double-click `Library.bat`, or run `python door.py`. It needs Python 3.9 or later and nothing else.
3. Open Moon, then the library's card on the dashboard or **Technical services → PDF library**. If the browser asks about the local network, allow it.

## What the door lets through

| Address | What it does |
|---|---|
| `GET /moon/hello` | How many books there are, and of which kinds |
| `POST /moon/find` | Searches the words of all books |
| `POST /moon/page` | Shows one page of a book, with the passage marked |

Nothing else opens: it cannot scan, clear, upload or change anything. Only Moon, and pages on the same computer, get an answer. Folder names are never sent.

`LIBRARY_PORT` and `LIBRARY_DOOR_PORT` change the two ports.

Tests, against a stand-in library: `python test_door.py`
