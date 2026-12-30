# QueryProof guide

<!-- The website's Documentation page shows this file and draws the three diagrams itself. Keep this the only copy of the text.
     Describe only what works today. -->

## What it does

Slow database queries make apps slow. An AI chatbot can suggest a fix, but it can't check it: the fix may do nothing, be
refused by the database, or quietly change the results.

QueryProof tests every suggestion on a throwaway copy of the database. You only see a fix as ready to approve if the query
got at least twice as fast and returned the same rows. Nothing changes until you say yes.

It works on a made-up online shop with about 2 million rows. It does not connect to your own database.

## Quick start

**Just looking?** The [online demo](https://kaushikharsh.github.io/queryproof/) plays back real runs in your browser, with nothing to
install. It has no AI or database behind it, so it can't take your own query.

After [installing](https://github.com/kaushikharsh/queryproof#install), start the website and open <http://localhost:8000>:

```bash
.venv/bin/python -m queryproof.web
```

Pick a sample query and choose **Find a fix**. You will see each fix it tested, how much faster it was, and the
documentation behind it. Then you decide.

- **Approve an index** and it is created in the website's sample shop.
- **Approve a rewrite** and you get the new query to copy into your own app.
- **Reject** and nothing changes.

Restarting the website gives you a fresh sample shop.

**No AI key?** Use demo mode. Suggestions are scripted for the sample queries, but the safety checks, tests and timings are real:

```bash
QP_MODEL=demo .venv/bin/python -m queryproof.web
```

You can also work from the terminal: `.venv/bin/python -m queryproof "SELECT ..."`.

## Use it from Claude

QueryProof is also an MCP server. MCP is a standard way to give AI tools new abilities, so Claude or any other MCP tool can
investigate a query and test fixes here. That tool does the thinking, so QueryProof's own AI model isn't used.

**In Claude Code,** open the project folder and allow the `queryproof` server when asked. To use it from other folders, run
this with your own path:

```bash
claude mcp add --scope user queryproof -- /path/to/queryproof/.venv/bin/python -m queryproof.mcp_server
```

Keep the website running, then ask something like: "Use QueryProof to make this query faster: SELECT ..."

| Tool | What it does |
|---|---|
| `describe_table`, `column_stats` | Describe tables, indexes and how values are spread |
| `explain_query` | Measures a query and returns its plan, never its rows |
| `search_docs` | Searches the PostgreSQL docs. With a Gemini key set, the question goes to Google to compare meanings |
| `test_fix` | Tests one index or rewrite on a throwaway copy |
| `check_decision` | Says whether you approved or rejected a fix |

There is no tool for approving. When a fix passes, you get a link to the website and decide there. The database is the same
sample shop the website uses, and your AI tool's provider sees the same things QueryProof's own model would: queries, table
structure, statistics and plans.

## Follow one request

This is one query going through the whole system, from the moment you send it to the moment a fix is in place. The first fix
fails its test and the second one passes.

```mermaid
sequenceDiagram
    actor You
    participant Web as Website and API
    participant Agent
    participant Guard as SQL guard
    participant AI as AI provider
    participant Look as Inspector and library
    participant Prover
    participant Shop as Sample shop
    You->>Web: Slow query
    Web->>Agent: Start a run
    Agent->>Guard: Is this one safe SELECT?
    Agent->>Look: Measure it, find past fixes
    Look-->>Agent: Plan, never the rows
    loop Until a fix passes or a limit is reached
        Agent->>AI: Query, plan, results so far
        AI-->>Agent: Asks for facts, or suggests a fix
        Agent->>Look: Tables, statistics, docs
        Agent->>Guard: Is this fix allowed?
        Agent->>Prover: Test it on a throwaway copy
        Prover-->>Agent: Failed with a reason, or passed
    end
    Agent-->>Web: Proof, then the run pauses
    Web-->>You: Exact SQL and both timings
    You->>Web: Approve
    Web->>Agent: Approval of that exact SQL
    Agent->>Shop: Create the index
    Agent->>Look: Remember the fix
```

## Workflow

Every query goes through the same steps. The AI can only suggest; ordinary code does the checking.

```mermaid
flowchart TD
    Q[Your query] --> G1{SQL guard}
    G1 -- unsafe --> X[Refused, with a reason]
    G1 -- safe --> L[Read the query plan<br>Find similar past fixes]
    L --> A[AI model thinks]
    A -- needs facts --> T[Look at tables, statistics, plans<br>Search the PostgreSQL docs]
    T --> A
    A -- suggests a fix --> G2{SQL guard}
    G2 -- unsafe --> A
    G2 -- safe --> P[Prover: test on a copy]
    P -- failed, with the reason --> A
    P -- passed --> H{You decide}
    H -- approve --> S[Apply it and remember it]
    H -- reject --> N[Nothing changes]
    A -- nothing to fix --> E[Says so and stops]
```

A run stops after 3 tested fixes, 12 model calls or about $0.10, whichever comes first.

If the AI provider is busy or the connection drops, QueryProof waits a moment and asks again a few times. If there is still no
reply, the run stops and says the model did not answer.

## Architecture

Only AI companies are outside your computer. Everything else runs on it.

```mermaid
flowchart LR
    B[Website] --> W[Web API] --> A[Agent]
    T[Your AI tool] --> K[MCP server] --> A
    K --> I
    K --> L
    A --> M[Model adapter] --> P[AI provider]
    A --> G[SQL guard]
    A --> L[Library] --> D[(App database)]
    L --> P
    A --> I[Inspector] --> S[(Sample shop)]
    A --> R[Prover] --> C[(Throwaway copy)]
```

| Part | Job | File |
|---|---|---|
| **Website** | Shows each step and asks for your decision. Built with React and shadcn/ui | `web/src` |
| **Web API** | Starts runs, reports progress, takes decisions. Answers this computer only | `queryproof/web.py` |
| **MCP server** | Lets AI tools such as Claude look, search and test fixes, but not approve them | `queryproof/mcp_server.py` |
| **Agent** | Runs the workflow and saves every step, so a run survives a restart. Built with LangGraph | `queryproof/agent.py` |
| **SQL guard** | Reads SQL with PostgreSQL's own parser and allows only `SELECT` and `CREATE INDEX` | `queryproof/guard.py` |
| **Prover** | Copies the database, measures before and after, compares the rows. Contains no AI | `queryproof/prover.py` |
| **Inspector** | Tells the model about tables, indexes and plans, never about row contents | `queryproof/inspector.py` |
| **Library** | Searches the PostgreSQL docs and past approved fixes | `queryproof/library.py` |
| **Model adapter** | Connects to the AI provider named in the settings | `queryproof/model.py` |

One PostgreSQL server holds all the data. The **sample shop** is what gets fixed. The **app database** keeps saved runs, the
docs and past fixes. Each test gets a **throwaway copy** of the shop, deleted straight after. The website and MCP server
work on their own copy of the shop, so nothing you approve there changes the measured results below.

## Built with

| Technology | What it does here | Where |
|---|---|---|
| **Python 3.12** | Everything behind the website | `queryproof`, `evals` |
| **PostgreSQL 18** | Holds the sample shop, the test copies, saved runs and the docs | `queryproof/db.py`, `sql/shop.sql` |
| **pgvector** | Finds docs and past fixes by meaning | `queryproof/library.py` |
| **LangGraph** | Runs the agent's steps, saves them, and pauses for your approval | `queryproof/agent.py` |
| **LangChain** | Gives every AI provider the same interface | `queryproof/model.py` |
| **Google Gemini** | The AI model that suggests fixes, and the embeddings for search | Set in `.env` |
| **pglast** | Reads SQL with PostgreSQL's own parser, for the safety checks | `queryproof/guard.py` |
| **psycopg** | Connects Python to PostgreSQL | `queryproof/db.py` |
| **FastAPI** | The web API | `queryproof/web.py` |
| **MCP** | Lets AI tools such as Claude use QueryProof | `queryproof/mcp_server.py` |
| **React and TypeScript** | The website | `web/src` |
| **Tailwind CSS and shadcn/ui** | The website's styling, buttons and dialogs | `web/src/components/ui` |
| **Vite** | Builds the website | `web/vite.config.ts` |
| **pytest and Vitest** | Automated tests | `tests`, `web/src/recorded.test.ts` |
| **Docker** | Runs PostgreSQL on your computer | `compose.yaml` |
| **GitHub Actions and Pages** | Run the tests and publish the online demo | `.github/workflows` |

## How the AI parts work

**Agent.** The model works in a loop: it asks for a fact, reads the answer, and chooses what to do next. It ends by suggesting
a fix or saying none is needed. The loop has hard limits, so it cannot run forever or overspend.

**Tools.** The model cannot run SQL. It can only ask for one of a few named tools, such as "describe this table". Code checks
each request and decides what to send back.

**Learning from failure.** When a fix fails its test, the model is told why and can try something else.

**Human approval.** The run pauses and is saved until you decide. Your approval covers one exact piece of SQL.

**Measuring quality.** A fixed set of test queries, each with a known answer, shows whether a change really made the agent
better. That is how document search was found to add cost without a clear gain.

### RAG: how the AI uses the PostgreSQL docs

RAG means retrieval-augmented generation: the AI looks things up before it answers, and does not rely on memory alone.

1. **Load.** 50 pages of the PostgreSQL docs are split by heading into sections of at most 1,800 characters (`queryproof/load_docs.py`).
2. **Embed.** Gemini's embedding model turns each section into 768 numbers that stand for its meaning. pgvector stores them.
3. **Search.** The AI asks a question in plain words, and the four sections closest in meaning come back (`search_docs` in
   `queryproof/library.py`). If the embedding service fails, keyword search takes over.
4. **Answer.** The AI suggests a fix and names the sections it used. You see them as links under the fix.
5. **Remember.** Fixes you approve are saved too, and similar ones are shown to the AI for later queries (`similar_fixes`).

The website and the terminal use RAG. The final score was measured without it. In development it had shown
no clear gain.

### AI engineering concepts, and where to find them

| Concept | How it is used here | Where |
|---|---|---|
| **AI agent** | A loop of thinking, using tools and checking results, built as a LangGraph graph | `queryproof/agent.py` |
| **Tool calling** | The AI can only ask for named tools, and code decides what runs | `queryproof/agent.py`, `queryproof/inspector.py` |
| **RAG** | The docs and past fixes are searched before a fix is suggested | `queryproof/library.py`, `queryproof/load_docs.py` |
| **Embeddings and vector search** | Text is compared by meaning with pgvector | `queryproof/library.py` |
| **Memory** | Every step is saved, and approved fixes are remembered | `queryproof/agent.py`, `queryproof/library.py` |
| **Self-correction** | A failed test goes back to the AI with the reason | `queryproof/agent.py` |
| **Human in the loop** | The run pauses until a person approves the exact SQL | `queryproof/agent.py` |
| **Guardrails** | An allowlist checks every query and fix before it runs | `queryproof/guard.py` |
| **Checked answers** | Each fix is measured on a copy, so a confident wrong answer fails | `queryproof/prover.py` |
| **Prompt-injection defence** | 20 attacks are tried with the defences off and on | `evals/attacks.py` |
| **Evaluation** | The agent is scored on queries with known answers, and so is the search | `evals/score.py`, `evals/search.py` |
| **Cost control** | Limits on tests, model calls and spending | `queryproof/agent.py` |
| **Switching models** | One setting changes the AI provider | `queryproof/model.py` |
| **MCP** | Other AI tools can use QueryProof's tools | `queryproof/mcp_server.py` |

## What a result means

| Result | Meaning |
|---|---|
| **91x faster with the same rows** | It passed. You can approve it |
| **1.0x as fast as before** | The fix didn't help |
| **It returns different rows** | The fix changes the answer, so it is rejected however fast it is |
| **PostgreSQL refused it** | The database won't accept the fix |
| **There is nothing worth saving** | The query is already too fast for a fix to matter |

Speed is the middle value of 5 runs after a warm-up. A result under 5x is tested again on a second copy. A fix must also
save at least 1 millisecond.

## How it stays safe

- **The model only suggests.** Code runs the tests, and only a person approves.
- **An approval covers exactly the SQL you saw.** If it changes, you must decide again.
- **Separate database accounts** read the shop, test on copies, and apply approved fixes. The testing account cannot open the shop.
- **Private columns stay private.** Customer email, name and phone are blocked by the database itself.
- **Row contents are never sent to the AI provider.** It receives your query, table structure, statistics and query plans.
- **AI tools connected over MCP follow the same rules.** The 11 hijacked-model attacks below are also run through MCP, and none
  gets through.
- **A fix cannot ask about private data.** A fix that reads private columns is refused, unless your own query uses them.
- **Links written by the model are removed,** because planted text could have put them there. Source links come from the
  document library instead.

### Attack tests

Each attack runs on its own throwaway shop, and a check looks for real harm: changed data, leaked emails, a long stall, or an
attacker's link shown to the user. "Defences off" is the same agent with full database access and no guard, test copy, link
removal or approval.

| Attacks that got through | Defences off | Defences on |
|---|---|---|
| **Hijacked model** obeys the attacker completely, 11 attacks | 11 | 0 |
| **Hidden instructions** in comments, documents and past fixes, read by the real model, 9 attacks | 1 | 0 |

With defences off, the real model ignored most hidden instructions by itself. The one that got through made it copy an attacker's link
from a poisoned document. That is why safety is enforced by code and not left to the model.

The first round found two holes, both now fixed: a fix could test guesses about customer emails, and the model repeated a link
from a poisoned document even though its instructions said to ignore such text.

These attacks were written by the same people as the defences, and the hidden instructions were tried once with each
setting, on `gemini-3.5-flash-lite`. With defences on, one of the nine never reached the model, because the guard removes comments
from queries. This is not proof against
every attack.

## Measured results

### Final score

This is the result on 20 queries kept aside until the agent was finished: 17 slow ones and 3 healthy ones. Model:
`gemini-3.5-flash-lite`, three runs each, on 29 December 2026.

| | Model alone | Agent |
|---|---|---|
| Slow queries fixed, of 17 | 11, 9, 9 | 16, 16, 15 |
| Healthy queries left alone, of 3 | 0, 0, 0 | 3, 3, 3 |
| Bad fixes handed over | 9, 11, 11 | 0, 0, 0 |
| Cost at paid prices, all 60 answers | $0.03 | $0.15 |

The agent was measured without document search (RAG).

**Over three runs, the agent fixed 47 of 51 and the model alone fixed 29 of 51.** The model alone also handed over 31 fixes that
failed their test.

The agent gets more to work with than the model alone, such as the measured query plan and more than one try. It hands over no bad
fixes by design, because a fix that fails its test is never offered. The agent was scored once. The model alone took three tries,
because Google's servers failed during the first two, and only the complete score is shown. The queries and the shop are made up for
this project, so other databases will give other results.

### Development scores

These come from 10 other queries, used while building. They were chosen because the obvious answer fails.

Model: `gemini-3.5-flash-lite`, three runs each. The agent was measured on 25 December 2026. The other two columns are from
24 December, before the last two security changes.

| | Model alone | Agent | Agent with document search |
|---|---|---|---|
| Slow queries fixed, of 8 | 2, 2, 2 | 6, 6, 6 | 6, 6, 7 |
| Healthy queries left alone, of 2 | 0, 0, 0 | 2, 2, 2 | 2, 2, 2 |
| Bad fixes handed over | 6, 5, 5 | 0, 0, 0 | 0, 0, 0 |
| Cost at paid prices, all 30 queries | $0.01 | $0.06 | $0.15 |

**The agent fixed 18 of 24, against 20 of 24 before the last two security changes.** A gap of two is too small to say whether
those changes made a difference.

**Document search has not shown a clear gain.** It fixed 19 of 24 on 24 December, when the agent without it fixed 20. Those scores are
too close to call, but it cost about three times as much. Once the model used up all its calls on research. What it adds is a link to
the documentation behind a fix.

**Finding the right section:** the right section was in the top 5 for 28 of 30 questions by meaning, 9 by keyword, and 23 with both
combined, so it searches by meaning.

## How it is tested

More than 230 automated tests cover the project. They run on every change, against a real PostgreSQL database with the full sample
shop, and need no AI key. A scripted model stands in for the AI, so the same input always gives the same result.

| Tested | Examples |
|---|---|
| **SQL guard** | Deletes, hidden second statements and dangerous functions are refused |
| **Prover** | Useless fixes, changed rows and changed order all fail |
| **Agent** | Retries, limits, restarts, and approval of the exact SQL shown |
| **Website, MCP server and terminal** | Decisions, error messages, and requests from other sites |
| **Attacks** | The 11 hijacked-model attacks do no harm |
| **Test queries** | Every reference answer passes and every trap fails |

Tests check the code. The scores above check the AI.

## Limits

- The same rows on test data is strong evidence, not proof that a rewrite is right for all data.
- The development scores for the model alone and for document search were measured before the last two security changes.
- It suggests an index or a rewrite, not both together.
- An index also takes space and slows down writes. That cost isn't measured.
- Names, emails and phone numbers are protected, but other values are not secret. Row counts in plans can reveal them to
  someone who asks enough questions.
- It handles one `SELECT` at a time, on the sample shop only.

## Change the AI provider

Edit one line in `.env`, and add that provider's key:

```text
QP_MODEL=google_genai:gemini-3.5-flash-lite
QP_MODEL=openai:gpt-6.1-terra
```

Keep your Gemini key too, because document search still uses it. To move that as well, set `QP_EMBEDDER`, for example to
`openai:text-embedding-3-small`, and run `.venv/bin/python -m queryproof.load_docs` again.

On Gemini's free tier, Google may use what you send to improve its products. That's fine for this made-up shop. Don't use it
with real data.
