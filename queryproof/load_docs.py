"""Download chapters of the PostgreSQL 18 docs into the library. Safe to stop and run again."""

import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from bs4 import BeautifulSoup

from queryproof.library import Library
from queryproof.model import load_embedder

SITE = "https://www.postgresql.org/docs/18/"
# Whole chapters, by the start of their page names, plus single reference pages.
CHAPTERS = ("indexes", "performance-tips", "using-explain", "planner-stats", "explicit-joins", "queries", "typeconv", "gin", "btree")
PAGES = ("functions-matching", "functions-comparison", "functions-datetime", "functions-subquery", "functions-conditional",
         "functions-window", "datatype-json", "datatype-datetime", "collation", "xfunc-volatility", "pgtrgm", "btree-gin", "brin",
         "row-estimation-examples", "sql-createindex", "sql-select", "sql-explain", "tutorial-window")
MAX_CHARS = 1800
BOXES = {"Note", "Tip", "Caution", "Warning", "Important"}  # asides inside a section, not sections of their own


def split_page(html: str) -> list[tuple[str, str]]:
    """Split a docs page into (heading, text) sections of at most MAX_CHARS, cut between paragraphs."""
    content = BeautifulSoup(html, "html.parser").find(id="docContent")
    for extra in content.select(".navheader, .navfooter, .toc, #comments, #docComments"):
        extra.decompose()
    title, heading, blocks, sections = "", "", [], []

    def close() -> None:
        name = title if heading in ("", title) else f"{title} > {heading}"
        text = ""
        for block in blocks:
            if text and len(text) + len(block) > MAX_CHARS:
                sections.append((name, text))
                text = ""
            text = f"{text}\n{block}".strip()
            while len(text) > MAX_CHARS:
                sections.append((name, text[:MAX_CHARS]))
                text = text[MAX_CHARS:]
        if text:
            sections.append((name, text))
        blocks.clear()

    for node in content.find_all(["h1", "h2", "h3", "h4", "p", "pre", "dt", "tr"]):
        if node.name.startswith("h"):
            name = _clean(node.get_text())
            if name in BOXES:
                continue
            close()
            heading = name
            title = title or heading
        elif node.name == "pre":
            blocks.append(node.get_text().strip())
        elif not node.find_parent(["tr", "dt"]) and (text := _clean(node.get_text(" "))):
            blocks.append(text)
    close()
    return sections


def _clean(text: str) -> str:
    return re.sub(r"^([A-Z]\.)?[\d.]+\s+", "", re.sub(r"\s+", " ", text).replace("#", "").strip())


def _get(page: str) -> str:
    request = urllib.request.Request(SITE + page, headers={"User-Agent": "docs-reader"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode()


def main() -> None:
    embedder, name = load_embedder()
    library = Library(embedder, name)
    known = set(re.findall(r'href="([a-z0-9-]+)\.html', _get("bookindex.html")))
    pages = sorted(p for p in known if p in PAGES or any(p == c or p.startswith(c + "-") for c in CHAPTERS))
    with ThreadPoolExecutor(4) as pool:
        texts = pool.map(lambda page: split_page(_get(f"{page}.html")), pages)
        sections = [(f"{SITE}{page}.html", heading, text) for page, found in zip(pages, texts) for heading, text in found]
    left = library.add_docs(sections)
    print(f"{len(pages)} pages, {len(sections)} sections, {left} to embed", flush=True)

    waits = 0
    while left:
        try:
            left, waits = library.embed_docs(), 0
            print(f"{left} left", flush=True)
        except Exception as error:
            waits += 1
            if waits > 5:
                raise SystemExit(f"The embedding provider keeps refusing ({type(error).__name__}). Run this again later: "
                                 "finished sections are saved.") from None
            time.sleep(20 * waits)


if __name__ == "__main__":
    main()
