"""Measure docs search on 30 questions whose answers are known. Uses the embedding model, not the chat model.

    python -m evals.search
"""

import json
from datetime import datetime

from evals.score import RESULTS
from queryproof.library import Library
from queryproof.model import load_embedder

TOP = 5
# (question, page that answers it, words that appear in the answering section)
QUESTIONS = [
    ("Why does my index not get used for a LIKE search that starts with fixed letters?", "indexes-opclass", "text_pattern_ops"),
    ("How do I index a search for text in the middle of a string?", "pgtrgm", "gin_trgm_ops"),
    ("Can an index be built on the result of lower(name)?", "indexes-expressional", "lower(col1)"),
    ("Why must a function in an index always return the same result?", "xfunc-volatility", "IMMUTABLE"),
    ("Which index type finds a key inside a JSON column?", "datatype-json", "GIN indexes can be used to efficiently search"),
    ("What is the smaller, faster GIN option for JSON containment?", "datatype-json", "jsonb_path_ops"),
    ("How do I build an index that only includes some of the rows?", "indexes-partial", "partial index"),
    ("When will the planner refuse to use a partial index?", "indexes-partial", "mathematically implies"),
    ("Can an index return sorted rows so no sort step is needed?", "indexes-ordering", "sort"),
    ("How do I put empty values at the end of a sort in an index?", "indexes-ordering", "NULLS LAST"),
    ("Can a query be answered from the index without reading the table?", "indexes-index-only-scans", "visibility map"),
    ("How do I add extra columns to an index just to avoid table reads?", "indexes-index-only-scans", "INCLUDE"),
    ("Does column order matter in an index on several columns?", "indexes-multicolumn", "leading"),
    ("Can an index help when the first column is not in the filter?", "indexes-multicolumn", "skip scan"),
    ("Can two separate indexes be used for one query with OR?", "indexes-bitmap-scans", "OR"),
    ("How do I see whether my indexes are being used?", "indexes-examine", "ANALYZE"),
    ("How do I force a subquery in WITH to be calculated separately?", "queries-with", "MATERIALIZED"),
    ("How do I write a query that refers to its own output?", "queries-with", "RECURSIVE"),
    ("How do I compare two values when either could be null?", "functions-comparison", "IS NOT DISTINCT FROM"),
    ("Why does NOT IN return nothing when the list has a null?", "functions-subquery", "NOT IN"),
    ("What does BUFFERS show in a query plan?", "using-explain", "BUFFERS"),
    ("Why is the estimated number of rows different from the actual number?", "planner-stats", "statistics"),
    ("How does the planner handle two columns whose values depend on each other?", "planner-stats", "functional dependenc"),
    ("How do I cut a timestamp down to the hour?", "functions-datetime", "date_trunc"),
    ("How do I turn seconds since 1970 into a date?", "functions-datetime", "to_timestamp"),
    ("Which index suits a huge table stored in date order?", "brin", "block range"),
    ("How do I keep only one row for each customer?", "queries-select-lists", "DISTINCT ON"),
    ("How do I number rows within each group?", "tutorial-window", "PARTITION BY"),
    ("What type is used when an integer is compared with a decimal number?", "typeconv-oper", "preferred type"),
    ("Can I create an index without blocking writes?", "sql-createindex", "CONCURRENTLY"),
]


def is_answer(source, page: str, words: str) -> bool:
    return source.url.endswith(f"/{page}.html") and words.lower() in source.text.lower()


def main() -> None:
    embedder, name = load_embedder()
    library = Library(embedder, name)
    found = {method: [any(is_answer(s, page, words) for s in library.search_docs(question, TOP, method))
                      for question, page, words in QUESTIONS] for method in ("keyword", "vector", "both")}
    if library.keyword_only_searches:
        raise SystemExit("The embedding provider refused some searches, so this comparison would be unfair. Try again later.")
    result = {"embedder": name, "top": TOP, "questions": len(QUESTIONS), "found": {m: sum(hits) for m, hits in found.items()},
              "missed": {m: [q[0] for q, hit in zip(QUESTIONS, hits) if not hit] for m, hits in found.items()}}
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{datetime.now():%Y-%m-%d-%H%M%S}-search.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), f"\nSaved to {path}")


if __name__ == "__main__":
    main()
