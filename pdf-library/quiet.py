"""Starts the PDF library without its background scanning, for the days this computer is busy training: the books already read
can be searched and opened, new ones wait, and its chat model leaves the graphics card two minutes after a question. The library's own files are not changed.      python quiet.py <the library's folder>"""
import os
import sys

folder = os.path.abspath(sys.argv[1])
os.chdir(folder)
sys.path.insert(0, folder)
sys.argv = ["web_ui.py"]
import rag_engine  # noqa: E402
import web_ui  # noqa: E402

rag_engine.KEEP_ALIVE = "2m"                                       # training waits for as long as a chat model lies on the graphics card
web_ui.background_continuous_scanner = lambda *a, **k: print("[quiet] scanning is off")
web_ui.start_server()
