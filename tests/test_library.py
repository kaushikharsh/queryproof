import re
import uuid

import pytest
from psycopg import sql

from queryproof.db import ADMIN, connect
from queryproof.library import DIMENSIONS, Library
from queryproof.load_docs import MAX_CHARS, split_page
from queryproof.setup_db import prepare_app_database

DOCS = [
    ("u/opclass", "Operator Classes", "Use text_pattern_ops when a LIKE prefix search must use an index and the collation is not C."),
    ("u/partial", "Partial Indexes", "A partial index covers only the rows that satisfy a WHERE condition."),
    ("u/brin", "BRIN Indexes", "Block range indexes store a summary for each range of pages in very large tables."),
]
# Words the stand-in embedder treats as the same idea, so vector search can find what keywords miss.
MEANINGS = {"beginning": "prefix", "starts": "prefix", "huge": "large"}


class WordEmbedder:
    """Stands in for a real embedding model: texts that share words or meanings point the same way."""

    def __init__(self):
        self.broken = False

    def embed_query(self, text):
        if self.broken:
            raise ConnectionError("down")
        vector = [0.001] * DIMENSIONS
        for word in re.findall(r"[a-z_]+", text.lower()):
            vector[sum(map(ord, MEANINGS.get(word, word))) * 7 % DIMENSIONS] += 1.0
        return vector

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


@pytest.fixture(scope="module")
def database():
    name = f"qp_test_{uuid.uuid4().hex[:8]}"
    prepare_app_database(name)
    yield name
    with connect(ADMIN, "postgres") as admin:
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def make_library(database):
    origin = uuid.uuid4().hex

    def make(**options):
        library = Library(WordEmbedder(), "words", **{"origin": origin, "database": database, **options})
        library.add_docs(DOCS)
        while library.embed_docs():
            pass
        return library
    return make


def test_exact_terms_and_meanings_are_both_found(make_library):
    library = make_library()
    assert library.search_docs("text_pattern_ops", method="keyword")[0].title == "Operator Classes"
    assert library.search_docs("find beginning", method="keyword") == []
    assert library.search_docs("text_pattern_ops", method="both")[0].title == "Operator Classes"
    assert library.search_docs("find beginning")[0].title == "Operator Classes"


def test_adding_the_same_docs_again_changes_nothing(make_library):
    library = make_library()
    assert library.add_docs(DOCS) == 0
    assert len(library.search_docs("index indexes", limit=10)) == 3


def test_keyword_search_carries_on_when_embeddings_fail(make_library):
    library = make_library()
    library._embedder.broken = True
    assert library.search_docs("partial index")[0].title == "Partial Indexes"
    library.remember_fix("SELECT 1", "rewrite", "SELECT 2", "Because.", 3.0)
    assert len(library.similar_fixes("SELECT 1")) == 1
    assert library.keyword_only_searches == 3


def test_similar_past_fixes_come_first_and_are_saved_once(make_library):
    library = make_library()
    for _ in range(2):
        library.remember_fix("SELECT id FROM products WHERE sku LIKE 'A%'", "index", "CREATE INDEX x", "Prefix search.", 90.0)
    library.remember_fix("SELECT max(created_at) FROM events", "rewrite", "SELECT 1", "Other.", 5.0)
    found = library.similar_fixes("SELECT id FROM products WHERE name LIKE 'B%'")
    assert len(found) == 2
    assert "sku LIKE" in found[0].text and "90x" in found[0].title


def test_a_tested_query_cannot_see_its_own_answer(make_library):
    make_library().remember_fix("SELECT 1 FROM orders", "index", "CREATE INDEX answer", "Answer.", 9.0)
    assert make_library(hide_query="SELECT 1 FROM orders").similar_fixes("SELECT 1 FROM orders") == []


def test_fixes_from_another_origin_stay_separate(make_library):
    make_library(origin="someone-else").remember_fix("SELECT 5", "index", "CREATE INDEX y", "Why.", 9.0)
    assert make_library().similar_fixes("SELECT 5") == []


def test_pages_split_by_heading_without_losing_or_oversizing_text():
    long = " ".join(["word"] * 1000)
    html = f"""<div id="docContent"><div class="navheader">menu</div><h2>11.8. Partial Indexes #</h2><p>First.</p><h3>Note</h3><p>Aside.</p>
        <h3>11.8.1. Details</h3><p>{long}</p><pre>CREATE INDEX a;\n  ON b</pre></div>"""
    sections = split_page(html)
    assert sections[0] == ("Partial Indexes", "First.\nAside.")
    assert sections[1][0] == "Partial Indexes > Details" and sections[-1][1].endswith("CREATE INDEX a;\n  ON b")
    assert all(len(text) <= MAX_CHARS for _, text in sections)
    assert "".join(text for _, text in sections).count("word") == 1000 and "menu" not in str(sections)
