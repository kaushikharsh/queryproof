# QueryProof

An AI agent that fixes slow PostgreSQL queries and proves each fix on a copy of the database before a person approves it.

## Commands
- `docker compose up -d --wait`: start PostgreSQL (OrbStack), on 127.0.0.1:5433
- `.venv/bin/python -m queryproof.setup_db`: rebuild the sample database (deletes what is in it)
- `.venv/bin/python -m queryproof.load_docs`: load the PostgreSQL docs for search; needs a key, safe to rerun
- `.venv/bin/pytest`: tests; they need the database, not an AI key
- `.venv/bin/python -m queryproof "SELECT ..."`: fix one query and decide on it; needs the key too
- `.venv/bin/python -m evals.score --mode agent --split build --runs 3`: measure; needs a key in `.env`; costs money unless the model is on a free tier
- `.venv/bin/python -m evals.attacks --kind hijacked`: 11 scripted attacks, no key; `--kind tricked` tries 9 on the real model
- `QP_MODEL=demo .venv/bin/python -m queryproof.web`: the website with scripted suggestions, no key; leave out `QP_MODEL=demo` for the real model
- `npm --prefix web test`: tests for the online demo's playback
- `npm --prefix web run build:pages`: build the online demo for GitHub Pages, which publishes itself on every push to `main`
- `npm --prefix web run build`: rebuild the pages; `npm --prefix web run dev` for live editing with the server running

## Architecture
- `web.py` is the API and serves `web/dist`. It works on its own copy of the shop (`shop_web`), made fresh at each start and shared with the MCP server.
- `web/src/try` is the Try it page, `web/src/docs` the Documentation page. shadcn/ui parts are in `web/src/components/ui`.
- `web/src/recorded.ts` stands in for the API on GitHub Pages and plays back `recorded.json`, real runs of the samples. Record them again when the samples change.
- `mcp_server.py` lets AI tools look, search and test fixes (`Agent.submit`). It must never get a tool that approves, and must not print.
- `demo.py` holds the demo model and the sample queries. Samples come from the building cases only.
- `db.py` holds the database roles. The tester role can open copies only.
- `guard.py` decides which SQL may run. `prover.py` tests a fix on a copy and contains no AI.
- `inspector.py` holds the read-only tools the model may call. `agent.py` is the LangGraph flow.
- `library.py` searches the docs and past fixes (RAG). `python -m evals.search` measures the search.
- `model.py` picks the AI provider from `QP_MODEL=provider:model`. Nothing else may import a provider.
- `evals/cases.py` holds the test queries; `evals/score.py` measures.

## Rules
- `docs/guide.md` is for users. The Documentation page shows it and draws the three Mermaid diagrams itself (`Journey.tsx`, `Workflow.tsx`, `Architecture.tsx`). Update it in the same change as the behaviour or results it describes.
- The model suggests, code runs, a person approves. Never give the model a way to run or approve SQL.
- Row contents never reach the model, logs or saved results.
- Tune on the building cases only. Never look at final-case failures to improve prompts.
- Proofs take turns (a database lock), because overlapping ones fake speedups. Keep it that way.
- The website must show model text as plain text, never as links or HTML.
- Every new test query needs a reference answer that passes and, where one exists, a trap that fails. Measure, never assume.
- Publish only numbers from a saved results file.
- Test through the seams in `docs/superpowers/plans/`. Terms are in `GLOSSARY.md`.
